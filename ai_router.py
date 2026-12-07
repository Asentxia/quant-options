from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path
from typing import Any, Dict, Literal, Optional

import requests
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv(Path(__file__).resolve().parent / ".env")

ALLOWED_STATES = Literal["Intact", "Pullback-normal", "Consolidating", "Warning", "Invalidated", "Unknown"]
VALID_STATE_SET = frozenset({"Intact", "Pullback-normal", "Consolidating", "Warning", "Invalidated", "Unknown"})
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class PlaybookVerdict(BaseModel):
    state: ALLOWED_STATES
    kill_price: float
    news_catalyst_summary: str
    why: str
    what_flips_it: str


def _sanitize_text(val: Any, fallback: str, max_len: int = 320) -> str:
    if not isinstance(val, str):
        return fallback
    cleaned = _CTRL_RE.sub(" ", val).strip()
    if not cleaned:
        return fallback
    return cleaned[:max_len]


def _finite_float_or_none(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _build_deterministic_verdict(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    det_raw = snapshot.get("verdict_deterministic")
    det = det_raw if isinstance(det_raw, dict) else {}
    det_state = det.get("state") if det.get("state") in VALID_STATE_SET else "Unknown"
    det_kill = _finite_float_or_none(det.get("kill_price"))
    if det_kill is None:
        det_state = "Unknown"

    news_raw = snapshot.get("news")
    news_summary = _sanitize_text(
        news_raw.get("summary") if isinstance(news_raw, dict) else "",
        "",
        max_len=280,
    )
    why = _sanitize_text(det.get("why"), "Deterministic verdict unavailable; verify inputs.", max_len=320)
    what_flips_it = _sanitize_text(det.get("what_flips_it"), "Requires valid market inputs.", max_len=320)

    out: Dict[str, Any] = {
        "state": det_state,
        "kill_price": det_kill,
        "news_catalyst_summary": news_summary,
        "why": why,
        "what_flips_it": what_flips_it,
        "authority": "deterministic_engine",
        "ai_disagreement": None,
        "_ai_tier": "Deterministic + Free RSS",
    }
    if det_kill is None:
        out["data_status"] = "DATA_UNAVAILABLE"
    return out


def validate_and_enforce_verdict(
    candidate: Any,
    snapshot: Dict[str, Any],
    ai_tier: str,
) -> Optional[Dict[str, Any]]:
    """Shared final validator for ALL LLM providers (Gemini, Ollama, or future models).

    Guarantees:
    - Deterministic `state` and `kill_price` are NEVER overridden by any LLM output.
    - Non-finite or malformed numeric fields are rejected/sanitized.
    - Any LLM disagreement with deterministic `state` or `kill_price` is surfaced
      separately in `ai_disagreement` for transparency without altering authority.
    """
    if not isinstance(candidate, dict):
        return None

    base = _build_deterministic_verdict(snapshot)
    det_state = base["state"]
    det_kill = base["kill_price"]

    cand_state = candidate.get("state")
    cand_kill = _finite_float_or_none(candidate.get("kill_price"))

    # Require structurally valid provider output for core text/state schema
    if cand_state is not None and cand_state not in VALID_STATE_SET:
        return None
    if candidate.get("kill_price") is not None and cand_kill is None:
        # Provider emitted NaN, Inf, or non-numeric kill_price -> reject provider payload
        return None

    disagreement: Dict[str, Any] = {}
    if cand_state is not None and cand_state != det_state:
        disagreement["proposed_state"] = cand_state
    if cand_kill is not None and det_kill is not None and abs(cand_kill - det_kill) > 1e-6:
        disagreement["proposed_kill_price"] = round(cand_kill, 4)

    result = dict(base)
    result["news_catalyst_summary"] = _sanitize_text(
        candidate.get("news_catalyst_summary"),
        base["news_catalyst_summary"],
        max_len=280,
    )
    result["why"] = _sanitize_text(candidate.get("why"), base["why"], max_len=320)
    result["what_flips_it"] = _sanitize_text(candidate.get("what_flips_it"), base["what_flips_it"], max_len=320)
    result["state"] = det_state
    result["kill_price"] = det_kill
    result["authority"] = "deterministic_engine"
    result["_ai_tier"] = ai_tier
    if disagreement:
        disagreement["note"] = "Advisory AI disagreement only; deterministic engine state and kill_price preserved."
        result["ai_disagreement"] = disagreement
    else:
        result["ai_disagreement"] = None
    return result


def _try_gemini(snapshot: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key.startswith("PASTE_"):
        return None
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        compact = {
            "ticker": snapshot["ticker"],
            "spot": snapshot["spot"],
            "health": snapshot["health_score"],
            "news": snapshot["news"].get("summary"),
            "det": snapshot["verdict_deterministic"],
            "tier1": snapshot["tier1"],
            "ind": snapshot["indicators"],
            "warnings": snapshot["guardrail_warnings"],
        }
        prompt = (
            f"Shortest ELI5 1-line options explanation for {snapshot['ticker']}. "
            f"Deterministic authority state={snapshot['verdict_deterministic']['state']} "
            f"and kill_price={snapshot['verdict_deterministic']['kill_price']} must be preserved. "
            f"Snapshot: {json.dumps(compact)}"
        )
        resp = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                tools=[types.Tool(google_search=types.GoogleSearch())],
                response_mime_type="application/json",
                response_schema=PlaybookVerdict,
                temperature=0.1,
            ),
        )
        out = json.loads(resp.text)
        return validate_and_enforce_verdict(out, snapshot, ai_tier="Gemini")
    except Exception:
        return None


def _try_local_ollama(snapshot: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    primary = os.getenv("OLLAMA_MODEL", "hermes3:8b").strip()
    secondary = os.getenv("OLLAMA_FIN_MODEL", "").strip()
    models = [m for m in (primary, secondary) if m]
    base = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").strip()
    if not models:
        return None
    prompt = (
        f"Return ONLY JSON with keys state, kill_price, news_catalyst_summary, why, what_flips_it. "
        f"Keep kill_price={snapshot['verdict_deterministic']['kill_price']} and state in "
        f"[Intact, Pullback-normal, Consolidating, Warning, Invalidated, Unknown]. "
        f"Keep why and what_flips_it under 18 words, plain ELI5 English. "
        f"Data: spot={snapshot['spot']}, vwap={snapshot['tier1']['session_vwap']}, "
        f"det={snapshot['verdict_deterministic']['state']}, news={snapshot['news'].get('summary')}, "
        f"warnings={snapshot['guardrail_warnings']}"
    )
    for model in models:
        try:
            r = requests.post(
                f"{base}/api/generate",
                json={"model": model, "prompt": prompt, "format": "json", "stream": False},
                timeout=20,
            )
            if r.status_code != 200:
                continue
            parsed = json.loads(r.json().get("response", "{}"))
            validated = validate_and_enforce_verdict(parsed, snapshot, ai_tier=f"Local GPU ({model})")
            if validated is not None:
                return validated
        except Exception:
            continue
    return None


def get_smart_verdict(snapshot: Dict[str, Any], allow_llm: bool = False) -> Dict[str, Any]:
    """Deterministic-first verdict router with optional bounded LLM explanation tier.

    When `allow_llm=False` (default), returns strictly deterministic output with zero
    external or local LLM network calls. When `allow_llm=True`, tries Gemini then
    local Ollama, enforcing deterministic `state` and `kill_price` via the shared
    final validator (`validate_and_enforce_verdict`).
    """
    if allow_llm:
        g = _try_gemini(snapshot)
        if g:
            return g
        o = _try_local_ollama(snapshot)
        if o:
            return o
    return _build_deterministic_verdict(snapshot)

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Literal, Optional

import requests
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv(Path(__file__).resolve().parent / ".env")

ALLOWED_STATES = Literal["Intact", "Pullback-normal", "Consolidating", "Warning", "Invalidated", "Unknown"]


class PlaybookVerdict(BaseModel):
    state: ALLOWED_STATES
    kill_price: float
    news_catalyst_summary: str
    why: str
    what_flips_it: str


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
            f"Shortest ELI5 1-line options verdict for {snapshot['ticker']}. "
            f"Keep exact kill_price={snapshot['verdict_deterministic']['kill_price']}. "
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
        out["_ai_tier"] = "Gemini"
        return out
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
            if parsed.get("state") in ("Intact", "Pullback-normal", "Consolidating", "Warning", "Invalidated", "Unknown"):
                parsed["state"] = snapshot["verdict_deterministic"]["state"]
                parsed["kill_price"] = snapshot["verdict_deterministic"]["kill_price"]
                parsed["_ai_tier"] = f"Local GPU ({model})"
                return parsed
        except Exception:
            continue
    return None


def get_smart_verdict(snapshot: Dict[str, Any], allow_llm: bool = True) -> Dict[str, Any]:
    """3-Tier Zero-Failure AI Router: Gemini -> Local GPU Ollama -> Deterministic Engine + Free Live RSS."""
    if allow_llm:
        g = _try_gemini(snapshot)
        if g:
            return g
        o = _try_local_ollama(snapshot)
        if o:
            return o
    v = dict(snapshot["verdict_deterministic"])
    v["news_catalyst_summary"] = snapshot["news"].get("summary", "")
    v["_ai_tier"] = "Deterministic + Free RSS"
    return v

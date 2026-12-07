from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
import uvicorn

from engine import analyze_ticker, run_moomoo
from ai_router import get_smart_verdict

load_dotenv(Path(__file__).resolve().parent / ".env")

logger = logging.getLogger("virtuoso.cockpit")

APP_DIR = Path(__file__).resolve().parent
_TICKER_RE = re.compile(r"^[A-Za-z0-9.\-]{1,12}$")

app = FastAPI(title="Options Situational-Awareness Cockpit", version="1.0.1")


def _accounts_endpoint_enabled() -> bool:
    return os.getenv("COCKPIT_ALLOW_ACCOUNTS_ENDPOINT", "").strip().lower() in ("1", "true", "yes")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(APP_DIR / "cockpit.html")


@app.get("/api/health")
def health() -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "mode": "read_only_research",
            "accounts_endpoint_enabled": _accounts_endpoint_enabled(),
        }
    )


@app.get("/api/analyze")
def api_analyze(
    ticker: str = Query("SPY"),
    contract: Optional[str] = Query(None),
    entry: Optional[float] = Query(None),
    use_gemini: bool = Query(False),
) -> JSONResponse:
    clean_ticker = ticker.strip().upper()
    if not _TICKER_RE.match(clean_ticker):
        raise HTTPException(status_code=400, detail="Invalid ticker format.")
    try:
        data = analyze_ticker(clean_ticker, contract_spec=contract, entry_price=entry, include_candles=True)
        smart_v = get_smart_verdict(data, allow_llm=bool(use_gemini))
        data["verdict_ai"] = smart_v
        if use_gemini and "_gemini_error" not in smart_v:
            data["verdict_gemini"] = smart_v
        return JSONResponse(data)
    except HTTPException:
        raise
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid analysis parameters or market input.")
    except Exception:
        logger.exception("Analysis failed for ticker=%s", clean_ticker)
        raise HTTPException(status_code=500, detail="Internal analysis error. Check local server logs.")


@app.get("/api/accounts")
def api_accounts() -> JSONResponse:
    if not _accounts_endpoint_enabled():
        raise HTTPException(
            status_code=403,
            detail="Accounts endpoint is disabled by default. Set COCKPIT_ALLOW_ACCOUNTS_ENDPOINT=1 for local read-only access.",
        )
    try:
        accs = run_moomoo(["get-acc-list"])
        return JSONResponse(accs)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Failed to read Moomoo account list")
        raise HTTPException(status_code=500, detail="Failed to retrieve account list. Check local server logs.")


if __name__ == "__main__":
    host = os.getenv("COCKPIT_HOST", "127.0.0.1")
    port = int(os.getenv("COCKPIT_PORT", "8787"))
    uvicorn.run(app, host=host, port=port, log_level="info")

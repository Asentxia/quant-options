from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
import uvicorn

from engine import analyze_ticker, run_moomoo
from ai_router import get_smart_verdict

load_dotenv(Path(__file__).resolve().parent / ".env")

APP_DIR = Path(__file__).resolve().parent
app = FastAPI(title="Options Situational-Awareness Cockpit", version="1.0.0")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(APP_DIR / "cockpit.html")


@app.get("/api/health")
def health() -> JSONResponse:
    return JSONResponse({"status": "ok", "openapi_host": os.getenv("OPENAPI_HOST_URL", "http://127.0.0.1:22222")})


@app.get("/api/analyze")
def api_analyze(
    ticker: str = Query("SPY"),
    contract: Optional[str] = Query(None),
    entry: Optional[float] = Query(None),
    use_gemini: bool = Query(False),
) -> JSONResponse:
    try:
        data = analyze_ticker(ticker, contract_spec=contract, entry_price=entry, include_candles=True)
        smart_v = get_smart_verdict(data, allow_llm=True)
        data["verdict_ai"] = smart_v
        if use_gemini and "_gemini_error" not in smart_v:
            data["verdict_gemini"] = smart_v
        return JSONResponse(data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/accounts")
def api_accounts() -> JSONResponse:
    try:
        accs = run_moomoo(["get-acc-list"])
        return JSONResponse(accs)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    host = os.getenv("COCKPIT_HOST", "127.0.0.1")
    port = int(os.getenv("COCKPIT_PORT", "8787"))
    uvicorn.run(app, host=host, port=port, log_level="info")

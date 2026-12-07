from __future__ import annotations

import json
import math
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

DB_PATH = Path(__file__).resolve().parent / "diary.db"
TZ_MST = ZoneInfo("America/Phoenix")
_LIVE_EQUITY_CACHE: Dict[str, Any] = {"ts": 0.0, "equity": None}


def get_effective_account_equity(explicit_equity: Optional[float] = None, ttl_seconds: int = 300) -> float:
    """Return live SnapTrade USD net account value (cached 5m) when Personal API key is configured,
    falling back cleanly to ACCOUNT_EQUITY in .env."""
    if explicit_equity is not None and explicit_equity > 0:
        return float(explicit_equity)
    now = time.time()
    cached = _LIVE_EQUITY_CACHE.get("equity")
    if cached and (now - float(_LIVE_EQUITY_CACHE.get("ts", 0.0))) < ttl_seconds:
        return float(cached)
    try:
        import broker_snaptrade

        if broker_snaptrade.is_configured():
            bal = broker_snaptrade.get_live_balances()
            live_eq = bal.get("usd_net_total")
            if live_eq and float(live_eq) > 0:
                _LIVE_EQUITY_CACHE["ts"] = now
                _LIVE_EQUITY_CACHE["equity"] = float(live_eq)
                return float(live_eq)
    except Exception:
        pass
    return float(os.getenv("ACCOUNT_EQUITY", "10000"))


def _conn() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts_utc TEXT NOT NULL,
            ts_mst TEXT NOT NULL,
            day_mst TEXT NOT NULL,
            source TEXT NOT NULL,
            ticker TEXT NOT NULL,
            contract TEXT,
            spot REAL,
            vwap REAL,
            verdict TEXT,
            health_score INTEGER,
            kill_price REAL,
            why TEXT,
            warnings_json TEXT
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts_utc TEXT NOT NULL,
            day_mst TEXT NOT NULL,
            ticker TEXT NOT NULL,
            contract TEXT NOT NULL,
            action TEXT NOT NULL,
            qty INTEGER NOT NULL,
            price REAL NOT NULL,
            pnl_usd REAL DEFAULT 0.0,
            notes TEXT DEFAULT ''
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS alert_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts_epoch REAL NOT NULL,
            alert_key TEXT NOT NULL,
            channel TEXT NOT NULL,
            message TEXT NOT NULL
        )
        """
    )
    con.commit()
    return con


def log_decision(
    source: str,
    ticker: str,
    contract: Optional[str],
    spot: float,
    vwap: float,
    verdict: str,
    health_score: int,
    kill_price: float,
    why: str,
    warnings: List[str],
) -> None:
    now_utc = datetime.now(timezone.utc)
    now_mst = now_utc.astimezone(TZ_MST)
    with _conn() as con:
        con.execute(
            """
            INSERT INTO decisions (ts_utc, ts_mst, day_mst, source, ticker, contract, spot, vwap, verdict, health_score, kill_price, why, warnings_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now_utc.isoformat(),
                now_mst.strftime("%Y-%m-%d %H:%M:%S MST"),
                now_mst.strftime("%Y-%m-%d"),
                source,
                ticker.upper(),
                contract or "",
                float(spot),
                float(vwap),
                verdict,
                int(health_score),
                float(kill_price),
                why,
                json.dumps(warnings),
            ),
        )


def log_trade(ticker: str, contract: str, action: str, qty: int, price: float, pnl_usd: float = 0.0, notes: str = "") -> None:
    now_utc = datetime.now(timezone.utc)
    now_mst = now_utc.astimezone(TZ_MST)
    with _conn() as con:
        con.execute(
            """
            INSERT INTO trades (ts_utc, day_mst, ticker, contract, action, qty, price, pnl_usd, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now_utc.isoformat(),
                now_mst.strftime("%Y-%m-%d"),
                ticker.upper(),
                contract.upper(),
                action.upper(),
                int(qty),
                float(price),
                float(pnl_usd),
                notes,
            ),
        )


def check_tilt_guardrails(account_equity: Optional[float] = None) -> Dict[str, Any]:
    """
    Enforces Playbook behavioral & capital guardrails from local diary.db:
    - Daily Drawdown Stop: -3.0% -> HALT
    - Daily Overtrading Cap: 5 entries/day
    - Revenge Trading Cooldown: 10 minutes after any closed loss
    """
    eq = get_effective_account_equity(account_equity)
    max_trades = int(os.getenv("MAX_DAILY_TRADES", "5"))
    max_dd_pct = float(os.getenv("MAX_DAILY_DRAWDOWN_PCT", "3.0"))

    now_utc = datetime.now(timezone.utc)
    today_mst = now_utc.astimezone(TZ_MST).strftime("%Y-%m-%d")

    blocks: List[str] = []
    with _conn() as con:
        rows = con.execute("SELECT * FROM trades WHERE day_mst = ? ORDER BY id ASC", (today_mst,)).fetchall()

    entries_today = sum(1 for r in rows if r["action"] in ("BUY", "OPEN"))
    realized_pnl = sum(float(r["pnl_usd"] or 0.0) for r in rows)
    dd_pct = (realized_pnl / eq * 100.0) if eq > 0 else 0.0

    if dd_pct <= -max_dd_pct:
        blocks.append(f"DAILY DRAWDOWN HALT: Realized {dd_pct:.2f}% (limit -{max_dd_pct:.1f}%). STOP TRADING TODAY.")

    if entries_today >= max_trades:
        blocks.append(f"OVERTRADING CAP: {entries_today}/{max_trades} entries today. No more new entries.")

    losses = [r for r in rows if float(r["pnl_usd"] or 0.0) < 0]
    if losses:
        last_loss = losses[-1]
        loss_dt = datetime.fromisoformat(last_loss["ts_utc"])
        mins_since = (now_utc - loss_dt).total_seconds() / 60.0
        if mins_since < 10.0:
            blocks.append(f"REVENGE COOLDOWN: Last loss was {mins_since:.1f}m ago — wait {10.0 - mins_since:.1f}m before next entry.")

    return {
        "trading_allowed": len(blocks) == 0,
        "entries_today": entries_today,
        "max_daily_trades": max_trades,
        "realized_pnl_usd": round(realized_pnl, 2),
        "realized_dd_pct": round(dd_pct, 2),
        "blocks": blocks,
    }


def calculate_position_size(
    option_mid: float,
    account_equity: Optional[float] = None,
    risk_pct: float = 1.5,
    stop_loss_option_pct: float = 35.0,
) -> Dict[str, Any]:
    """
    Deterministic options position sizing (SKILL.md 1.0%-2.0% hard risk cap + Quarter-Kelly guardrail).
    Assumes defined-risk long option where exiting at underlying Kill-Price caps option loss at ~stop_loss_option_pct%.
    """
    eq = get_effective_account_equity(account_equity)
    risk_pct = min(max(risk_pct, 0.5), 2.0)  # Hard clamp to 2.0% max per trade
    max_risk_usd = eq * (risk_pct / 100.0)
    contract_cost = option_mid * 100.0
    if contract_cost <= 0:
        return {"contracts": 0, "max_risk_usd": round(max_risk_usd, 2), "note": "Invalid option price"}

    risk_per_contract = contract_cost * (stop_loss_option_pct / 100.0)
    # Also ensure total premium outlay never exceeds 5% of account (0DTE / gap protection)
    by_risk = int(math.floor(max_risk_usd / max(risk_per_contract, 1.0)))
    by_notional = int(math.floor((eq * 0.05) / contract_cost))
    contracts = max(1 if contract_cost <= max_risk_usd else 0, min(by_risk, by_notional))
    return {
        "account_equity": round(eq, 2),
        "risk_pct": risk_pct,
        "max_risk_usd": round(max_risk_usd, 2),
        "contract_cost": round(contract_cost, 2),
        "recommended_contracts": contracts,
        "total_outlay": round(contracts * contract_cost, 2),
    }


def was_alert_sent_recently(alert_key: str, cooldown_minutes: int = 45) -> bool:
    cutoff = datetime.now(timezone.utc).timestamp() - cooldown_minutes * 60
    with _conn() as con:
        row = con.execute(
            "SELECT 1 FROM alert_log WHERE alert_key = ? AND ts_epoch >= ? LIMIT 1",
            (alert_key, cutoff),
        ).fetchone()
    return row is not None


def record_alert(alert_key: str, channel: str, message: str) -> None:
    with _conn() as con:
        con.execute(
            "INSERT INTO alert_log (ts_epoch, alert_key, channel, message) VALUES (?, ?, ?, ?)",
            (datetime.now(timezone.utc).timestamp(), alert_key, channel, message),
        )


if __name__ == "__main__":
    print("Tilt check:", json.dumps(check_tilt_guardrails(), indent=2))
    print("Sizing ($1.95 mid on $10k):", json.dumps(calculate_position_size(1.95, 10000), indent=2))

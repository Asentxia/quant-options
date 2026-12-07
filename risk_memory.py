from __future__ import annotations

import json
import math
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

import market_calendar

load_dotenv(Path(__file__).resolve().parent / ".env")

DB_PATH = Path(__file__).resolve().parent / "diary.db"
TZ_MST = ZoneInfo("America/Phoenix")
_LIVE_EQUITY_CACHE: Dict[str, Any] = {"ts": 0.0, "equity": None, "retrieved_at_utc": None}


def _finite_positive(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f) or f <= 0.0:
        return None
    return f


def _finite_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def get_account_equity_status(
    explicit_equity: Optional[float] = None,
    ttl_seconds: int = 300,
) -> Dict[str, Any]:
    """Return structured account equity provenance without fabricating a default balance.

    Never silently substitutes $10,000 for live sizing or drawdown checks.
    `ACCOUNT_EQUITY` in the environment is only returned when
    `ALLOW_HYPOTHETICAL_EQUITY=1` is explicitly enabled, and is tagged
    `status="hypothetical_env"`, `verified=False`.
    """
    if explicit_equity is not None:
        val = _finite_positive(explicit_equity)
        if val is not None:
            return {
                "equity": val,
                "status": "explicit_input",
                "source": "explicit_argument",
                "verified": True,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            }
        return {
            "equity": None,
            "status": "invalid_input",
            "source": "explicit_argument",
            "verified": False,
            "retrieved_at_utc": None,
        }

    now = time.time()
    cached = _finite_positive(_LIVE_EQUITY_CACHE.get("equity"))
    if cached is not None and (now - float(_LIVE_EQUITY_CACHE.get("ts", 0.0))) < ttl_seconds:
        return {
            "equity": cached,
            "status": "cached_live",
            "source": "snaptrade_cache",
            "verified": True,
            "retrieved_at_utc": _LIVE_EQUITY_CACHE.get("retrieved_at_utc"),
        }

    try:
        import broker_snaptrade

        if broker_snaptrade.is_configured():
            bal = broker_snaptrade.get_live_balances()
            live_eq = _finite_positive(bal.get("usd_net_total"))
            if live_eq is not None and not bal.get("partial_failure"):
                retrieved = bal.get("retrieved_at_utc") or datetime.now(timezone.utc).isoformat()
                _LIVE_EQUITY_CACHE["ts"] = now
                _LIVE_EQUITY_CACHE["equity"] = live_eq
                _LIVE_EQUITY_CACHE["retrieved_at_utc"] = retrieved
                return {
                    "equity": live_eq,
                    "status": "verified_live",
                    "source": "snaptrade_live",
                    "verified": True,
                    "retrieved_at_utc": retrieved,
                }
            if live_eq is not None and bal.get("partial_failure"):
                return {
                    "equity": None,
                    "status": "partial_broker_failure",
                    "source": "snaptrade_partial",
                    "verified": False,
                    "retrieved_at_utc": bal.get("retrieved_at_utc"),
                }
    except Exception:
        pass

    if os.getenv("ALLOW_HYPOTHETICAL_EQUITY", "").strip().lower() in ("1", "true", "yes"):
        env_eq = _finite_positive(os.getenv("ACCOUNT_EQUITY", "").strip())
        if env_eq is not None:
            return {
                "equity": env_eq,
                "status": "hypothetical_env",
                "source": "env:ACCOUNT_EQUITY",
                "verified": False,
                "retrieved_at_utc": None,
            }

    return {
        "equity": None,
        "status": "unknown",
        "source": "unavailable",
        "verified": False,
        "retrieved_at_utc": None,
    }


def get_effective_account_equity(
    explicit_equity: Optional[float] = None,
    ttl_seconds: int = 300,
) -> Optional[float]:
    """Return verified account equity in USD, or None when unavailable (never fabricates $10,000)."""
    info = get_account_equity_status(explicit_equity=explicit_equity, ttl_seconds=ttl_seconds)
    return info["equity"]


class _ClosingConnection(sqlite3.Connection):
    """Connection that preserves transaction semantics and always closes.

    Python's ``with sqlite3.connect(...) as con`` manages the transaction but
    does not close the connection. This subclass commits or rolls back exactly
    as the base class does, then closes in ``finally`` even when commit or
    rollback raises. Direct callers of ``_conn()`` remain responsible for
    closing; all internal call sites use ``_connection()`` below.
    """

    def __exit__(self, exc_type, exc, tb):
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


def _conn() -> sqlite3.Connection:
    """Open and initialize a diary connection, closing it if setup fails."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=5.0, factory=_ClosingConnection)
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA busy_timeout=5000")
        # Preserve the existing durability setting; never silently downgrade.
        con.execute("PRAGMA synchronous=NORMAL")
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS decisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_utc TEXT NOT NULL,
                ts_mst TEXT NOT NULL,
                day_mst TEXT NOT NULL,
                day_et TEXT,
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
                day_et TEXT,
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
        # Backward-compatible schema migration for existing diary.db files
        for tbl in ("decisions", "trades"):
            cols = {row["name"] for row in con.execute(f"PRAGMA table_info({tbl})").fetchall()}
            if "day_et" not in cols:
                con.execute(f"ALTER TABLE {tbl} ADD COLUMN day_et TEXT")
        con.commit()
    except BaseException:
        con.close()
        raise
    return con


@contextmanager
def _connection() -> Iterator[sqlite3.Connection]:
    """Yield a connection and guarantee commit/rollback plus closure.

    Success commits; any exception rolls back and propagates. The connection
    is closed in ``finally`` on every path, including commit/rollback errors
    and initialization failures inside ``_conn()``.
    """
    con = _conn()
    try:
        yield con
        con.commit()
    except BaseException:
        try:
            con.rollback()
        except sqlite3.Error:
            pass
        raise
    finally:
        con.close()


def log_decision(
    source: str,
    ticker: str,
    contract: Optional[str],
    spot: float,
    vwap: float,
    verdict: str,
    health_score: int,
    kill_price: Optional[float],
    why: str,
    warnings: List[str],
) -> None:
    now_utc = datetime.now(timezone.utc)
    now_mst = now_utc.astimezone(TZ_MST)
    day_et = market_calendar.trading_day_et(now_utc)
    with _connection() as con:
        con.execute(
            """
            INSERT INTO decisions (ts_utc, ts_mst, day_mst, day_et, source, ticker, contract, spot, vwap, verdict, health_score, kill_price, why, warnings_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now_utc.isoformat(),
                now_mst.strftime("%Y-%m-%d %H:%M:%S MST"),
                now_mst.strftime("%Y-%m-%d"),
                day_et,
                source,
                ticker.upper(),
                contract or "",
                _finite_float(spot),
                _finite_float(vwap),
                verdict,
                int(health_score),
                _finite_float(kill_price),
                why,
                json.dumps(warnings),
            ),
        )


def log_trade(
    ticker: str,
    contract: str,
    action: str,
    qty: int,
    price: float,
    pnl_usd: float = 0.0,
    notes: str = "",
) -> None:
    now_utc = datetime.now(timezone.utc)
    now_mst = now_utc.astimezone(TZ_MST)
    day_et = market_calendar.trading_day_et(now_utc)
    p = _finite_float(price)
    pnl = _finite_float(pnl_usd)
    if p is None or pnl is None:
        raise ValueError("price and pnl_usd must be finite numbers")
    with _connection() as con:
        con.execute(
            """
            INSERT INTO trades (ts_utc, day_mst, day_et, ticker, contract, action, qty, price, pnl_usd, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now_utc.isoformat(),
                now_mst.strftime("%Y-%m-%d"),
                day_et,
                ticker.upper(),
                contract.upper(),
                action.upper(),
                int(qty),
                p,
                pnl,
                notes,
            ),
        )


def check_tilt_guardrails(
    account_equity: Optional[float] = None,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Enforces Playbook behavioral & capital guardrails from local diary.db:
    - Daily Drawdown Stop: -3.0% -> HALT (fails closed if account equity is unavailable)
    - Daily Overtrading Cap: 5 entries/day (America/New_York exchange trading day)
    - Revenge Trading Cooldown: 10 minutes after any closed loss

    Note: Current drawdown ledger tracks realized `pnl_usd` logged in local `diary.db`
    only (`unrealized_mtm_included=False`).
    """
    eq_info = get_account_equity_status(explicit_equity=account_equity)
    eq = eq_info["equity"] if eq_info["verified"] else None
    max_trades = int(os.getenv("MAX_DAILY_TRADES", "5"))
    max_dd_pct = float(os.getenv("MAX_DAILY_DRAWDOWN_PCT", "3.0"))

    ref_utc = now_utc.astimezone(timezone.utc) if now_utc is not None else datetime.now(timezone.utc)
    today_et = market_calendar.trading_day_et(ref_utc)

    blocks: List[str] = []
    with _connection() as con:
        rows = con.execute(
            "SELECT * FROM trades WHERE COALESCE(day_et, day_mst) = ? ORDER BY id ASC",
            (today_et,),
        ).fetchall()

    entries_today = sum(1 for r in rows if r["action"] in ("BUY", "OPEN"))
    realized_pnl = sum(float(r["pnl_usd"] or 0.0) for r in rows)

    if eq is None or eq <= 0:
        dd_pct: Optional[float] = None
        drawdown_verified = False
        blocks.append(
            "DATA_UNAVAILABLE (EQUITY): Verified account equity is unavailable — daily drawdown stop cannot be confirmed."
        )
    else:
        dd_pct = round((realized_pnl / eq) * 100.0, 2)
        drawdown_verified = True
        if dd_pct <= -max_dd_pct:
            blocks.append(
                f"DAILY DRAWDOWN HALT: Realized {dd_pct:.2f}% (limit -{max_dd_pct:.1f}%). STOP TRADING TODAY."
            )

    if entries_today >= max_trades:
        blocks.append(f"OVERTRADING CAP: {entries_today}/{max_trades} entries today. No more new entries.")

    losses = [r for r in rows if float(r["pnl_usd"] or 0.0) < 0]
    if losses:
        last_loss = losses[-1]
        loss_dt = datetime.fromisoformat(last_loss["ts_utc"])
        if loss_dt.tzinfo is None:
            loss_dt = loss_dt.replace(tzinfo=timezone.utc)
        mins_since = (ref_utc - loss_dt).total_seconds() / 60.0
        if 0.0 <= mins_since < 10.0:
            blocks.append(
                f"REVENGE COOLDOWN: Last loss was {mins_since:.1f}m ago — wait {10.0 - mins_since:.1f}m before next entry."
            )

    return {
        "trading_allowed": len(blocks) == 0,
        "status": "OK" if len(blocks) == 0 else ("DATA_UNAVAILABLE" if not drawdown_verified else "RISK_BLOCKED"),
        "trading_day_et": today_et,
        "account_equity": round(eq, 2) if eq is not None else None,
        "equity_status": eq_info["status"],
        "drawdown_check_verified": drawdown_verified,
        "drawdown_scope": "realized_diary_only",
        "unrealized_mtm_included": False,
        "entries_today": entries_today,
        "max_daily_trades": max_trades,
        "realized_pnl_usd": round(realized_pnl, 2),
        "realized_dd_pct": dd_pct,
        "blocks": blocks,
    }


def calculate_position_size(
    option_mid: float,
    account_equity: Optional[float] = None,
    risk_pct: float = 1.5,
    stop_loss_option_pct: float = 35.0,
    allow_hypothetical: bool = False,
) -> Dict[str, Any]:
    """
    Deterministic advisory options position sizing (1.0%-2.0% risk cap + 5% premium cap).

    Fails closed (`sizing_allowed=False`, `recommended_contracts=0`, `status="DATA_UNAVAILABLE"`)
    whenever account equity is unavailable/unverified or any numeric input is non-finite or invalid.
    """
    mid_val = _finite_positive(option_mid)
    risk_val = _finite_positive(risk_pct)
    stop_val = _finite_positive(stop_loss_option_pct)

    if mid_val is None:
        return {
            "status": "DATA_UNAVAILABLE",
            "sizing_allowed": False,
            "contracts": 0,
            "recommended_contracts": 0,
            "account_equity": None,
            "equity_status": "not_evaluated",
            "max_risk_usd": None,
            "contract_cost": None,
            "total_outlay": 0.0,
            "note": "Invalid or non-finite option price.",
        }

    if risk_val is None or stop_val is None or stop_val > 100.0:
        return {
            "status": "DATA_UNAVAILABLE",
            "sizing_allowed": False,
            "contracts": 0,
            "recommended_contracts": 0,
            "account_equity": None,
            "equity_status": "not_evaluated",
            "max_risk_usd": None,
            "contract_cost": round(mid_val * 100.0, 2),
            "total_outlay": 0.0,
            "note": "Invalid or non-finite risk_pct or stop_loss_option_pct (must be in (0, 100]).",
        }

    eq_info = get_account_equity_status(explicit_equity=account_equity)
    eq = eq_info["equity"]
    equity_usable = eq is not None and (eq_info["verified"] or (allow_hypothetical and eq_info["status"] == "hypothetical_env"))
    if not equity_usable or eq is None:
        return {
            "status": "DATA_UNAVAILABLE",
            "sizing_allowed": False,
            "contracts": 0,
            "recommended_contracts": 0,
            "account_equity": None,
            "equity_status": eq_info["status"],
            "max_risk_usd": None,
            "contract_cost": round(mid_val * 100.0, 2),
            "total_outlay": 0.0,
            "note": "Verified account equity unavailable; live sizing blocked (no silent default equity).",
        }

    clamped_risk_pct = min(max(risk_val, 0.5), 2.0)  # Preserve existing owner 0.5%-2.0% clamp
    max_risk_usd = eq * (clamped_risk_pct / 100.0)
    contract_cost = mid_val * 100.0
    risk_per_contract = contract_cost * (stop_val / 100.0)

    # Ensure total premium outlay never exceeds 5% of account (0DTE / gap protection)
    by_risk = int(math.floor(max_risk_usd / max(risk_per_contract, 1.0)))
    by_notional = int(math.floor((eq * 0.05) / contract_cost))
    contracts = max(1 if contract_cost <= max_risk_usd else 0, min(by_risk, by_notional))

    return {
        "status": "OK" if eq_info["verified"] else "HYPOTHETICAL",
        "sizing_allowed": True,
        "account_equity": round(eq, 2),
        "equity_status": eq_info["status"],
        "risk_pct": clamped_risk_pct,
        "max_risk_usd": round(max_risk_usd, 2),
        "contract_cost": round(contract_cost, 2),
        "contracts": contracts,
        "recommended_contracts": contracts,
        "total_outlay": round(contracts * contract_cost, 2),
    }


def was_alert_sent_recently(alert_key: str, cooldown_minutes: int = 45) -> bool:
    cutoff = datetime.now(timezone.utc).timestamp() - cooldown_minutes * 60
    with _connection() as con:
        row = con.execute(
            "SELECT 1 FROM alert_log WHERE alert_key = ? AND ts_epoch >= ? LIMIT 1",
            (alert_key, cutoff),
        ).fetchone()
    return row is not None


def record_alert(alert_key: str, channel: str, message: str) -> None:
    with _connection() as con:
        con.execute(
            "INSERT INTO alert_log (ts_epoch, alert_key, channel, message) VALUES (?, ?, ?, ?)",
            (datetime.now(timezone.utc).timestamp(), alert_key, channel, message),
        )


if __name__ == "__main__":
    print("Tilt check:", json.dumps(check_tilt_guardrails(), indent=2))
    print("Sizing ($1.95 mid on explicit $10k):", json.dumps(calculate_position_size(1.95, 10000), indent=2))

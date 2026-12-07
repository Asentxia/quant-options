"""Read-only SnapTrade Personal API integration for Options Copilot.

Security & Design Rules (per SnapTrade build-with-ai & Playbook Rule #1):
- Strictly READ-ONLY: zero order-placement, modification, or cancellation endpoints.
- Personal API Key auth ONLY via SnapTradeAuth.personal_api_key(client_id, consumer_key).
- Never passes user_id / user_secret and never calls register_snap_trade_user.
- Never logs credentials or complete raw financial API responses.
- Isolates per-account failures (partial-data warnings instead of crashing or mocking).
- Respects Personal rate limits (10 req/min/account, 250 req/min global) with 429 backoff.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, TypeVar

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

POSITIONS_FILE = Path(os.getenv("VIRTUOSO_POSITIONS_FILE", str(BASE_DIR / "data" / "positions.json")))
DEFAULT_TIMEOUT = (4.0, 15.0)
MAX_RETRIES = 3

T = TypeVar("T")

_OCC_RE = re.compile(r"^\s*([A-Z0-9.\-]{1,6})\s*(\d{2})(\d{2})(\d{2})([CP])(\d{8})\s*$")

_ALLOWED_ACCOUNT_INFO_METHODS = frozenset({
    "list_all_user_accounts",
    "get_account_balances_v2",
    "get_all_account_positions",
    "get_all_account_recent_orders",
    "get_all_account_orders",
    "get_account_transactions",
})
_ALLOWED_CONNECTION_METHODS = frozenset({"list_brokerage_authorizations"})
_ALLOWED_API_STATUS_METHODS = frozenset({"check"})


class _ReadOnlyNamespaceProxy:
    """Allowlist proxy permitting only verified read-only SDK methods."""

    def __init__(self, target: Any, allowed_methods: frozenset[str], namespace: str) -> None:
        self._target = target
        self._allowed = allowed_methods
        self._namespace = namespace

    def __getattr__(self, name: str) -> Any:
        if name not in self._allowed:
            raise PermissionError(
                f"Blocked non-read-only SnapTrade call '{self._namespace}.{name}'. Virtuoso is strictly read-only."
            )
        return getattr(self._target, name)


class ReadOnlySnapTradeClient:
    """Defense-in-depth wrapper blocking `.trading` and all mutating SnapTrade endpoints."""

    def __init__(self, sdk_client: Any) -> None:
        self._sdk = sdk_client
        self.account_information = _ReadOnlyNamespaceProxy(
            sdk_client.account_information, _ALLOWED_ACCOUNT_INFO_METHODS, "account_information"
        )
        self.connections = _ReadOnlyNamespaceProxy(
            sdk_client.connections, _ALLOWED_CONNECTION_METHODS, "connections"
        )
        self.api_status = _ReadOnlyNamespaceProxy(
            sdk_client.api_status, _ALLOWED_API_STATUS_METHODS, "api_status"
        )

    def __getattr__(self, name: str) -> Any:
        raise PermissionError(
            f"Blocked SnapTrade namespace '{name}'. Virtuoso is strictly read-only and forbids trading/mutations."
        )


def get_positions_file_path() -> Path:
    """Resolve private local positions state path (prefers env var, then ignored data/positions.json)."""
    env_path = os.getenv("VIRTUOSO_POSITIONS_FILE", "").strip()
    if env_path:
        return Path(env_path)
    return BASE_DIR / "data" / "positions.json"


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(serialized)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


class SnapTradeConfigError(RuntimeError):
    """Raised when SNAPTRADE_CLIENT_ID or SNAPTRADE_CONSUMER_KEY is not configured."""


def _to_decimal(val: Any) -> Optional[Decimal]:
    if val is None or val == "":
        return None
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _to_float(val: Any) -> Optional[float]:
    d = _to_decimal(val)
    return float(d) if d is not None else None


def _as_dict(obj: Any) -> Any:
    """Safely convert SnapTrade SDK response objects to plain Python dicts/lists."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): _as_dict(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_as_dict(x) for x in obj]
    if hasattr(obj, "to_dict"):
        return _as_dict(obj.to_dict())
    if hasattr(obj, "__dict__"):
        return {k: _as_dict(v) for k, v in obj.__dict__.items() if not k.startswith("_")}
    return str(obj)


def parse_occ_symbol(occ: str) -> Optional[Dict[str, Any]]:
    """Parse canonical 21-char OCC option symbol (e.g. 'SPY   261211C00731000').

    Returns normalized fields matching Options Copilot, Moomoo, and Unusual Whales formats.
    """
    if not occ or not isinstance(occ, str):
        return None
    m = _OCC_RE.match(occ.upper())
    if not m:
        return None
    root, yy, mm, dd, cp, strike_raw = m.groups()
    expiry_date = date(2000 + int(yy), int(mm), int(dd))
    strike = int(strike_raw) / 1000.0
    strike_label = str(int(strike)) if strike.is_integer() else f"{strike:g}"
    dte = (expiry_date - date.today()).days
    compact_occ = f"{root}{yy}{mm}{dd}{cp}{strike_raw}"
    moomoo_strike = int(round(strike * 1000))
    return {
        "occ_raw": occ.strip(),
        "uw_symbol": compact_occ,
        "moomoo_code": f"US.{root}{yy}{mm}{dd}{cp}{moomoo_strike}",
        "ticker": root,
        "expiry": expiry_date.isoformat(),
        "expiry_short": f"{int(mm)}/{int(dd)}",
        "option_type": "CALL" if cp == "C" else "PUT",
        "cp": cp,
        "strike": strike,
        "dte": dte,
        "contract_label": f"{strike_label}{cp} {int(mm)}/{int(dd)}",
    }


def is_configured() -> bool:
    load_dotenv(BASE_DIR / ".env", override=False)
    return bool(os.getenv("SNAPTRADE_CLIENT_ID", "").strip() and os.getenv("SNAPTRADE_CONSUMER_KEY", "").strip())


def build_client() -> Any:
    """Create a read-only SnapTrade Personal API client from local environment variables."""
    load_dotenv(BASE_DIR / ".env", override=False)
    client_id = os.getenv("SNAPTRADE_CLIENT_ID", "").strip()
    consumer_key = os.getenv("SNAPTRADE_CONSUMER_KEY", "").strip()
    if not client_id or not consumer_key:
        raise SnapTradeConfigError(
            "SNAPTRADE_CLIENT_ID and SNAPTRADE_CONSUMER_KEY must be set in local .env or environment variables."
        )
    from snaptrade_client import SnapTrade, SnapTradeAuth

    sdk_client = SnapTrade(
        auth=SnapTradeAuth.personal_api_key(
            client_id=client_id,
            consumer_key=consumer_key,
        )
    )
    return ReadOnlySnapTradeClient(sdk_client)


def _call_with_backoff(fn: Callable[[], T], max_retries: int = MAX_RETRIES) -> T:
    """Execute a SnapTrade SDK call with HTTP 429 rate-limit header awareness."""
    for attempt in range(max_retries):
        try:
            return fn()
        except Exception as exc:
            status = getattr(exc, "status", None)
            headers = getattr(exc, "headers", None) or {}
            if status == 429 and attempt < max_retries - 1:
                # Honor account-level reset first, then customer-level reset, then Retry-After
                wait_s = None
                for hdr in ("X-RateLimit-Account-Reset", "X-RateLimit-Reset", "Retry-After"):
                    raw = headers.get(hdr) or headers.get(hdr.lower())
                    if raw is not None:
                        try:
                            wait_s = max(1.0, float(raw))
                            break
                        except ValueError:
                            pass
                if wait_s is None:
                    wait_s = (2 ** attempt) * 2.0
                time.sleep(min(wait_s, 35.0) + random.uniform(0.2, 0.9))
                continue
            raise
    raise RuntimeError("Unreachable retry loop exit")


def _safe_error_summary(exc: Exception) -> str:
    """Return a concise non-sensitive error string (never dumps credentials or raw payloads)."""
    status = getattr(exc, "status", None)
    reason = getattr(exc, "reason", None)
    if status:
        return f"HTTP {status} {reason or ''}".strip()
    return f"{type(exc).__name__}: {str(exc)[:180]}"


def check_connection_health(notify: bool = False, client: Any = None) -> Dict[str, Any]:
    """List connected brokerages and flag any disabled connections (e.g., Moomoo 30-day expiry)."""
    st = client or build_client()
    resp = _call_with_backoff(lambda: st.connections.list_brokerage_authorizations(timeout=DEFAULT_TIMEOUT))
    raw_list = _as_dict(getattr(resp, "body", resp)) or []

    connections: List[Dict[str, Any]] = []
    broken: List[Dict[str, Any]] = []
    for item in raw_list:
        broker_obj = item.get("brokerage") or {}
        broker_name = broker_obj.get("display_name") or broker_obj.get("name") or "Unknown"
        disabled = bool(item.get("disabled"))
        entry = {
            "id": item.get("id"),
            "broker": broker_name,
            "slug": broker_obj.get("slug"),
            "type": item.get("type"),
            "disabled": disabled,
            "disabled_date": item.get("disabled_date"),
            "updated_date": item.get("updated_date"),
        }
        connections.append(entry)
        if disabled:
            broken.append(entry)

    if broken and notify:
        try:
            from notifier import send_alert

            names = ", ".join(b["broker"] for b in broken)
            send_alert(
                "SnapTrade Reconnect Needed",
                f"Disabled broker connection(s): {names}. Fix in SnapTrade Dashboard (use Reconnect — do NOT create a duplicate link).",
                priority="high",
                tags="warning",
            )
        except Exception:
            pass

    return {
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_connections": len(connections),
        "broken_count": len(broken),
        "connections": connections,
        "broken": broken,
    }


def list_investment_accounts(client: Any = None) -> List[Dict[str, Any]]:
    """Return all connected accounts, clearly tagged with `kind` (investment vs deposit/etc.)."""
    st = client or build_client()
    resp = _call_with_backoff(lambda: st.account_information.list_all_user_accounts(timeout=DEFAULT_TIMEOUT))
    body = _as_dict(getattr(resp, "body", resp)) or {}
    results = (body.get("results") or body.get("accounts")) if isinstance(body, dict) else body
    broker_by_conn: Dict[str, str] = {}
    try:
        conn_resp = _call_with_backoff(lambda: st.connections.list_brokerage_authorizations(timeout=DEFAULT_TIMEOUT))
        for conn in _as_dict(getattr(conn_resp, "body", conn_resp)) or []:
            broker_obj = conn.get("brokerage") or {}
            broker_by_conn[str(conn.get("id"))] = broker_obj.get("display_name") or broker_obj.get("name") or "Broker"
    except Exception:
        pass
    out: List[Dict[str, Any]] = []
    for acct in results or []:
        raw_num = str(acct.get("number") or "")
        suffix = raw_num[-4:] if len(raw_num) >= 4 else raw_num
        inst_name = (
            acct.get("institution_name")
            or acct.get("institution")
            or broker_by_conn.get(str(acct.get("connection_id")))
            or "Broker"
        )
        out.append(
            {
                "id": acct.get("id"),
                "name": acct.get("display_name") or acct.get("name"),
                "institution": inst_name,
                "kind": acct.get("kind"),
                "raw_type": acct.get("raw_type"),
                "number_suffix": suffix,
                "status": acct.get("status"),
                "sync_status": acct.get("sync_status"),
            }
        )
    return out


def normalize_balance_v2(raw_balance: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize get_account_balances_v2 single-snapshot object without assuming USD-only."""
    net_obj = raw_balance.get("net_value") or {}
    bp_obj = raw_balance.get("buying_power")
    margin_obj = raw_balance.get("margin")
    cash_entries = []
    raw_cash = raw_balance.get("cash") or []
    if isinstance(raw_cash, dict):
        raw_cash = [raw_cash]
    for c in raw_cash:
        if not isinstance(c, dict):
            continue
        cur = c.get("currency")
        cur_code = cur.get("code") if isinstance(cur, dict) else cur
        cash_entries.append(
            {
                "currency": cur_code or "UNKNOWN",
                "amount": _to_float(c.get("amount")),
            }
        )

    def _money_view(obj: Any) -> Optional[Dict[str, Any]]:
        if obj is None:
            return None
        if isinstance(obj, list):
            if not obj:
                return None
            usd_first = next((x for x in obj if isinstance(x, dict) and (x.get("currency") == "USD" or (isinstance(x.get("currency"), dict) and x["currency"].get("code") == "USD"))), obj[0])
            return _money_view(usd_first)
        if isinstance(obj, dict):
            cur = obj.get("currency")
            cur_code = cur.get("code") if isinstance(cur, dict) else cur
            if "amount" not in obj:
                return None
            return {"amount": _to_float(obj.get("amount")), "currency": cur_code or "USD"}
        return {"amount": _to_float(obj), "currency": "USD"}

    return {
        "net_value": _money_view(net_obj) if net_obj else None,
        "cash": cash_entries,
        "buying_power": _money_view(bp_obj),
        "margin": _money_view(margin_obj),
        "data_freshness": raw_balance.get("data_freshness"),
    }


def get_live_balances(client: Any = None) -> Dict[str, Any]:
    """Fetch balances V2 across all accounts with partial-failure isolation."""
    st = client or build_client()
    accounts = list_investment_accounts(st)

    def _fetch_one(acct: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]], Optional[str]]:
        try:
            resp = _call_with_backoff(
                lambda: st.account_information.get_account_balances_v2(
                    account_id=acct["id"], timeout=DEFAULT_TIMEOUT
                )
            )
            body = _as_dict(getattr(resp, "body", resp)) or {}
            return acct, normalize_balance_v2(body), None
        except Exception as exc:
            return acct, None, _safe_error_summary(exc)

    rows: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    usd_net_total = 0.0
    usd_bp_total = 0.0
    has_usd_bp = False

    with ThreadPoolExecutor(max_workers=min(4, max(1, len(accounts)))) as pool:
        futures = [pool.submit(_fetch_one, a) for a in accounts]
        for fut in as_completed(futures):
            acct, bal, err = fut.result()
            if err:
                errors.append({"account_id": acct["id"], "institution": acct["institution"], "error": err})
                continue
            rows.append({"account": acct, "balance": bal})
            nv = (bal or {}).get("net_value") or {}
            if nv.get("currency") == "USD" and nv.get("amount") is not None:
                usd_net_total += nv["amount"]
            bp = (bal or {}).get("buying_power") or {}
            if bp.get("currency") == "USD" and bp.get("amount") is not None:
                usd_bp_total += bp["amount"]
                has_usd_bp = True

    return {
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "accounts": rows,
        "errors": errors,
        "partial_failure": len(errors) > 0,
        "usd_net_total": round(usd_net_total, 2),
        "usd_buying_power_total": round(usd_bp_total, 2) if has_usd_bp else None,
    }


def get_live_positions(client: Any = None) -> Dict[str, Any]:
    """Fetch unified positions across all investment accounts (stocks + options)."""
    st = client or build_client()
    accounts = [a for a in list_investment_accounts(st) if a.get("kind") == "investment"]

    def _fetch_one(acct: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[List[Dict[str, Any]]], Optional[str]]:
        try:
            resp = _call_with_backoff(
                lambda: st.account_information.get_all_account_positions(
                    account_id=acct["id"], timeout=DEFAULT_TIMEOUT
                )
            )
            body = _as_dict(getattr(resp, "body", resp))
            if isinstance(body, dict) and ("positions" in body or "results" in body):
                items = body.get("positions") or body.get("results") or []
            elif isinstance(body, list):
                items = body
            else:
                items = []
            return acct, items, None
        except Exception as exc:
            return acct, None, _safe_error_summary(exc)

    all_positions: List[Dict[str, Any]] = []
    option_positions: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=min(4, max(1, len(accounts)))) as pool:
        futures = [pool.submit(_fetch_one, a) for a in accounts]
        for fut in as_completed(futures):
            acct, items, err = fut.result()
            if err:
                errors.append({"account_id": acct["id"], "institution": acct["institution"], "error": err})
                continue
            for p in items or []:
                inst = p.get("instrument") or p.get("symbol") or {}
                kind = str(inst.get("kind") or inst.get("type") or "").lower()
                sym = str(inst.get("symbol") or inst.get("ticker") or "")
                occ_parsed = parse_occ_symbol(sym) if (kind == "option" or _OCC_RE.match(sym.upper())) else None
                units = _to_float(p.get("units")) or 0.0
                avg_price = _to_float(p.get("cost_basis") if p.get("cost_basis") is not None else p.get("average_purchase_price"))
                cur_price = _to_float(p.get("price"))
                open_pnl = _to_float(p.get("open_pnl"))
                norm = {
                    "account_id": acct["id"],
                    "institution": acct["institution"],
                    "account_name": acct["name"],
                    "kind": "option" if occ_parsed else (kind or "unknown"),
                    "symbol": sym,
                    "description": inst.get("description"),
                    "units": units,
                    "average_purchase_price": avg_price,
                    "price": cur_price,
                    "open_pnl": open_pnl,
                    "currency": (inst.get("currency") or {}).get("code")
                    if isinstance(inst.get("currency"), dict)
                    else (inst.get("currency") or "USD"),
                    "option": occ_parsed,
                }
                all_positions.append(norm)
                if occ_parsed and units != 0:
                    option_positions.append(norm)

    return {
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_positions": len(all_positions),
        "option_count": len(option_positions),
        "positions": all_positions,
        "options": option_positions,
        "errors": errors,
        "partial_failure": len(errors) > 0,
    }


def merge_positions_preserving_rules(
    existing: List[Dict[str, Any]],
    live_options: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Merge live SnapTrade option holdings into positions.json while preserving manual risk fields."""
    preserved_keys = ("kill_price", "trim_zones", "thesis", "notes", "alert_mode", "watch_stop")

    # Index existing rows by (ticker, strike+cp) or (ticker, contract)
    existing_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for row in existing:
        t = str(row.get("ticker", "")).upper()
        c = str(row.get("contract", "")).upper()
        key_token = c.split()[0] if c else ""
        if t and key_token:
            existing_map[(t, key_token)] = row

    merged: List[Dict[str, Any]] = []
    for opt_pos in live_options:
        opt = opt_pos.get("option") or {}
        ticker = opt.get("ticker", "")
        contract_label = opt.get("contract_label", "")
        strike_cp = contract_label.split()[0].upper() if contract_label else ""
        prior = existing_map.get((ticker, strike_cp)) or {}

        entry: Dict[str, Any] = {
            "ticker": ticker,
            "contract": contract_label,
            "qty": int(round(abs(opt_pos.get("units") or 0))),
            "side": "SHORT" if (opt_pos.get("units") or 0) < 0 else "LONG",
            "occ_symbol": opt.get("occ_raw"),
            "moomoo_code": opt.get("moomoo_code"),
            "expiry": opt.get("expiry"),
            "strike": opt.get("strike"),
            "option_type": opt.get("option_type"),
            "avg_cost": opt_pos.get("average_purchase_price"),
            "mark_price": opt_pos.get("price"),
            "open_pnl": opt_pos.get("open_pnl"),
            "broker": opt_pos.get("institution"),
            "synced_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        for k in preserved_keys:
            if k in prior:
                entry[k] = prior[k]
        merged.append(entry)

    return merged


def sync_positions_file(
    path: Optional[Path] = None,
    dry_run: bool = False,
    client: Any = None,
) -> Dict[str, Any]:
    """Pull live option positions and update positions.json safely (preserving kill_price/targets)."""
    target_path = Path(path) if path is not None else get_positions_file_path()
    live = get_live_positions(client=client)
    if live["partial_failure"] and live["option_count"] == 0:
        return {
            "updated": False,
            "reason": "Skipped writing positions.json because account fetch had errors and returned 0 options.",
            "errors": live["errors"],
        }

    existing: List[Dict[str, Any]] = []
    if target_path.exists():
        try:
            raw_existing = json.loads(target_path.read_text(encoding="utf-8"))
            if isinstance(raw_existing, list):
                existing = raw_existing
        except Exception:
            existing = []

    merged = merge_positions_preserving_rules(existing, live["options"])

    # Preserve prior positions belonging to brokers that failed during partial sync
    preserved_stale_count = 0
    if live["partial_failure"] and live.get("errors"):
        failed_brokers: Dict[str, str] = {}
        for err in live["errors"]:
            inst = str(err.get("institution") or "").strip().lower()
            if inst:
                failed_brokers[inst] = str(err.get("error") or "partial_sync_failure")
        merged_keys = {
            (str(r.get("broker") or "").strip().lower(), str(r.get("ticker") or "").upper(), str(r.get("contract") or "").upper())
            for r in merged
        }
        for prior in existing:
            prior_broker = str(prior.get("broker") or "").strip().lower()
            if prior_broker and prior_broker in failed_brokers:
                key = (prior_broker, str(prior.get("ticker") or "").upper(), str(prior.get("contract") or "").upper())
                if key not in merged_keys:
                    stale_copy = dict(prior)
                    stale_copy["sync_status"] = "stale_partial_failure"
                    stale_copy["sync_error"] = failed_brokers[prior_broker]
                    merged.append(stale_copy)
                    merged_keys.add(key)
                    preserved_stale_count += 1

    if not dry_run:
        _atomic_write_json(target_path, merged)

    return {
        "updated": not dry_run,
        "dry_run": dry_run,
        "path": str(target_path),
        "option_count": len(merged),
        "preserved_stale_count": preserved_stale_count,
        "positions": merged,
        "errors": live["errors"],
    }


def get_eod_fills(
    days: int = 2,
    include_transactions: bool = True,
    client: Any = None,
) -> Dict[str, Any]:
    """Fetch same-day intraday fills (Orders) + T+1 settled ledger (Transactions) for EOD Audit.

    Important SnapTrade distinction:
    - Orders (`get_all_account_recent_orders` / `get_all_account_orders`) update INTRADAY with timestamps.
    - Transactions (`get_account_transactions`) update ONCE DAILY (T+1 delayed) with fees/expirations/assignments.
    """
    st = client or build_client()
    accounts = [a for a in list_investment_accounts(st) if a.get("kind") == "investment"]
    start_dt = date.today() - timedelta(days=max(days, 3))
    end_dt = date.today()

    recent_fills: List[Dict[str, Any]] = []
    transactions: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    for acct in accounts:
        aid = acct["id"]
        inst_name = acct["institution"]
        try:
            r_orders = _call_with_backoff(
                lambda: st.account_information.get_all_account_recent_orders(
                    account_id=aid, only_executed=False, timeout=DEFAULT_TIMEOUT
                )
            )
            body = _as_dict(getattr(r_orders, "body", r_orders)) or {}
            orders = body.get("orders") if isinstance(body, dict) else body
            for o in orders or []:
                legs = []
                for leg in o.get("legs") or []:
                    inst = leg.get("instrument") or {}
                    sym = str(inst.get("symbol") or "")
                    legs.append(
                        {
                            "action": leg.get("action"),
                            "status": leg.get("status"),
                            "symbol": sym,
                            "asset_type": inst.get("kind") or inst.get("asset_type"),
                            "option": parse_occ_symbol(sym),
                            "filled_qty": _to_float(leg.get("filled_quantity")),
                            "total_qty": _to_float(leg.get("total_quantity")),
                            "execution_price": _to_float(leg.get("execution_price")),
                        }
                    )
                recent_fills.append(
                    {
                        "account_id": aid,
                        "institution": inst_name,
                        "brokerage_order_id": o.get("brokerage_order_id"),
                        "status": o.get("status"),
                        "order_type": o.get("order_type"),
                        "time_placed": o.get("time_placed"),
                        "time_executed": o.get("time_executed"),
                        "execution_price": _to_float(o.get("execution_price")),
                        "limit_price": _to_float(o.get("limit_price")),
                        "stop_price": _to_float(o.get("stop_price")),
                        "legs": legs,
                    }
                )
        except Exception as exc:
            errors.append({"account_id": aid, "institution": inst_name, "step": "recent_orders", "error": _safe_error_summary(exc)})

        if include_transactions:
            try:
                r_tx = _call_with_backoff(
                    lambda: st.account_information.get_account_transactions(
                        account_id=aid,
                        start_date=start_dt,
                        end_date=end_dt,
                        limit=200,
                        timeout=DEFAULT_TIMEOUT,
                    )
                )
                body = _as_dict(getattr(r_tx, "body", r_tx)) or {}
                rows = body.get("data") if isinstance(body, dict) else body
                for tx in rows or []:
                    inst = tx.get("instrument") or {}
                    sym = str(inst.get("symbol") or "") if isinstance(inst, dict) else ""
                    tx_ts = tx.get("date") or tx.get("trade_date")
                    priced_in = tx.get("priced_in")
                    if isinstance(priced_in, dict):
                        priced_in = priced_in.get("code")
                    transactions.append(
                        {
                            "account_id": aid,
                            "institution": inst_name,
                            "type": tx.get("type"),
                            "date": tx_ts,
                            "trade_date": tx_ts,
                            "settlement_date": tx.get("settlement_date"),
                            "symbol": sym or None,
                            "option": parse_occ_symbol(sym) if sym else None,
                            "units": _to_float(tx.get("units")),
                            "price": _to_float(tx.get("price")),
                            "amount": _to_float(tx.get("amount")),
                            "fee": _to_float(tx.get("fee")),
                            "currency": priced_in or "USD",
                        }
                    )
            except Exception as exc:
                errors.append({"account_id": aid, "institution": inst_name, "step": "transactions", "error": _safe_error_summary(exc)})

    return {
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "intraday_orders_count": len(recent_fills),
        "settled_transactions_count": len(transactions),
        "intraday_orders": recent_fills,
        "settled_transactions": transactions,
        "errors": errors,
        "partial_failure": len(errors) > 0,
    }


def get_equity_curve(client: Any = None) -> Dict[str, Any]:
    """Fetch the FREE 1-year estimated equity curve + return rates across investment accounts.

    Requires enabling the free 'Account Balance History' add-on in SnapTrade Dashboard -> Add-ons
    (https://dashboard.snaptrade.com/add-ons). Fails gracefully with instructions if not enabled yet.
    """
    st = client or build_client()
    accounts = [a for a in list_investment_accounts(st) if a.get("kind") == "investment"]

    curves: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    for acct in accounts:
        aid = acct["id"]
        inst_name = acct["institution"]
        curve_points: List[Dict[str, Any]] = []
        return_rates: Any = None
        addon_disabled = False

        try:
            resp = _call_with_backoff(
                lambda: st.account_information.get_account_balance_history(
                    account_id=aid, timeout=DEFAULT_TIMEOUT
                )
            )
            body = _as_dict(getattr(resp, "body", resp))
            raw_pts = (
                body
                if isinstance(body, list)
                else (body.get("history") or body.get("data") or body.get("results") or [])
            )
            for pt in raw_pts:
                if not isinstance(pt, dict):
                    continue
                dt_val = pt.get("date") or pt.get("timestamp")
                eq_val = _to_float(pt.get("total_value") or pt.get("value") or pt.get("balance"))
                if dt_val is not None and eq_val is not None:
                    curve_points.append({"date": str(dt_val), "value": eq_val})
        except Exception as exc:
            status = getattr(exc, "status", None)
            if status in (402, 403, 404):
                addon_disabled = True
            errors.append(
                {
                    "account_id": aid,
                    "institution": inst_name,
                    "step": "balance_history",
                    "addon_hint": "Enable free Account Balance History at https://dashboard.snaptrade.com/add-ons"
                    if addon_disabled
                    else None,
                    "error": _safe_error_summary(exc),
                }
            )

        try:
            rr_resp = _call_with_backoff(
                lambda: st.account_information.get_user_account_return_rates(
                    account_id=aid, timeout=DEFAULT_TIMEOUT
                )
            )
            return_rates = _as_dict(getattr(rr_resp, "body", rr_resp))
        except Exception:
            return_rates = None

        stats: Dict[str, Any] = {}
        if curve_points:
            curve_points.sort(key=lambda x: x["date"])
            # Ignore pre-funding dust (e.g., $1-$20 test deposits) so stats reflect the funded account.
            latest_val = curve_points[-1]["value"]
            funded_threshold = max(1000.0, latest_val * 0.01)
            calc_pts = [p for p in curve_points if p["value"] >= funded_threshold] or curve_points
            vals = [p["value"] for p in calc_pts]
            peak = vals[0]
            max_dd_pct = 0.0
            for v in vals:
                if v > peak:
                    peak = v
                if peak > 0:
                    dd = (v - peak) / peak * 100.0
                    if dd < max_dd_pct:
                        max_dd_pct = dd
            start_v, end_v = vals[0], vals[-1]
            change_pct = ((end_v - start_v) / start_v * 100.0) if start_v > 0 else None
            stats = {
                "points": len(calc_pts),
                "start_date": calc_pts[0]["date"],
                "end_date": calc_pts[-1]["date"],
                "start_value": round(start_v, 2),
                "latest_value": round(end_v, 2),
                "peak_value": round(max(vals), 2),
                "trough_value": round(min(vals), 2),
                "period_return_pct": round(change_pct, 2) if change_pct is not None else None,
                "max_drawdown_pct": round(max_dd_pct, 2),
            }

        curves.append(
            {
                "account": acct,
                "stats": stats,
                "return_rates": return_rates,
                "series": curve_points,
                "addon_disabled": addon_disabled,
            }
        )

    return {
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "curves": curves,
        "errors": errors,
        "partial_failure": len(errors) > 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only SnapTrade Personal API CLI for Options Copilot")
    parser.add_argument(
        "cmd",
        choices=["status", "health", "balances", "positions", "sync-positions", "fills", "equity-curve"],
        help="Read-only action to run",
    )
    parser.add_argument("--dry-run", action="store_true", help="Preview sync-positions without writing positions.json")
    parser.add_argument("--notify", action="store_true", help="Send ntfy/Telegram alert if any connection is disabled")
    parser.add_argument("--days", type=int, default=2, help="Lookback days for fills/transactions")
    args = parser.parse_args()

    if not is_configured():
        print(
            json.dumps(
                {
                    "configured": False,
                    "message": "Set SNAPTRADE_CLIENT_ID and SNAPTRADE_CONSUMER_KEY in C:\\dev\\options-copilot\\.env (from https://dashboard.snaptrade.com/api-key).",
                },
                indent=2,
            )
        )
        return

    client = build_client()
    if args.cmd == "status":
        api_ok = _as_dict(client.api_status.check(timeout=DEFAULT_TIMEOUT).body)
        health = check_connection_health(notify=args.notify, client=client)
        print(json.dumps({"api_status": api_ok, "health": health}, indent=2))
    elif args.cmd == "health":
        print(json.dumps(check_connection_health(notify=args.notify, client=client), indent=2))
    elif args.cmd == "balances":
        print(json.dumps(get_live_balances(client=client), indent=2))
    elif args.cmd == "positions":
        print(json.dumps(get_live_positions(client=client), indent=2))
    elif args.cmd == "sync-positions":
        print(json.dumps(sync_positions_file(dry_run=args.dry_run, client=client), indent=2))
    elif args.cmd == "fills":
        print(json.dumps(get_eod_fills(days=args.days, client=client), indent=2))
    elif args.cmd == "equity-curve":
        print(json.dumps(get_equity_curve(client=client), indent=2))


if __name__ == "__main__":
    main()

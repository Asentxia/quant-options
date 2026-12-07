from __future__ import annotations

import math
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

UW_BASE = "https://api.unusualwhales.com/api"
_UW_SEMAPHORE = threading.BoundedSemaphore(3)


def _opt_finite_float(val: Any) -> Optional[float]:
    if val is None or val == "" or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _opt_int(val: Any) -> Optional[int]:
    f = _opt_finite_float(val)
    return int(round(f)) if f is not None else None


def _get_uw_key() -> str:
    load_dotenv(Path(__file__).resolve().parent / ".env", override=False)
    k = os.getenv("UNUSUAL_WHALES_API_KEY", "").strip()
    if not k or k.startswith("PASTE_"):
        return ""
    return k


def _uw_get(path: str, params: Optional[Dict[str, Any]] = None, timeout: int = 8) -> Optional[Dict[str, Any]]:
    key = _get_uw_key()
    if not key:
        return None
    headers = {
        "Authorization": f"Bearer {key}",
        "Accept": "application/json",
        "User-Agent": "VirtuosoOptionsResearch/1.0",
    }
    with _UW_SEMAPHORE:
        try:
            r = requests.get(f"{UW_BASE}{path}", headers=headers, params=params or {}, timeout=timeout)
            if r.status_code == 200:
                return r.json()
            return {"_error": f"HTTP {r.status_code}"}
        except Exception as e:
            return {"_error": type(e).__name__}


def fetch_uw_intelligence(ticker: str, spot: float) -> Dict[str, Any]:
    """
    Pulls institutional options intelligence from Unusual Whales when UNUSUAL_WHALES_API_KEY is set.

    All dealer positioning (GEX) and trade-intent/flow attributions are explicitly tagged
    as estimates (`is_estimate=True`). Missing numeric fields remain `None` rather than
    being silently coerced to `0.0`.
    """
    t = ticker.upper().split(".")[-1]
    retrieved_at = datetime.now(timezone.utc).isoformat()
    if not _get_uw_key():
        return {
            "available": False,
            "retrieved_at_utc": retrieved_at,
            "reason": "UNUSUAL_WHALES_API_KEY not configured in environment or local .env.",
        }

    spot_f = _opt_finite_float(spot)
    if spot_f is None or spot_f <= 0:
        return {
            "available": False,
            "retrieved_at_utc": retrieved_at,
            "reason": "Invalid or non-finite spot price.",
        }

    out: Dict[str, Any] = {
        "available": True,
        "ticker": t,
        "retrieved_at_utc": retrieved_at,
        "is_estimate": True,
        "errors": [],
        "data_quality_warnings": [],
    }

    # 1. GEX by Strike (dealer-positioning estimate)
    gex_raw = _uw_get(f"/stock/{t}/greek-exposure/strike")
    if gex_raw and "data" in gex_raw and isinstance(gex_raw["data"], list) and gex_raw["data"]:
        rows = []
        sign_normalized = False
        partial_rows = 0
        for item in gex_raw["data"]:
            strike = _opt_finite_float(item.get("strike") if item.get("strike") is not None else item.get("strike_price"))
            if strike is None or strike <= 0 or abs(strike - spot_f) / spot_f > 0.15:
                continue
            cg = _opt_finite_float(item.get("call_gamma") if item.get("call_gamma") is not None else item.get("call_gex"))
            pg = _opt_finite_float(item.get("put_gamma") if item.get("put_gamma") is not None else item.get("put_gex"))
            if cg is None and pg is None:
                continue
            if cg is None or pg is None:
                partial_rows += 1
            # Documented dealer-positioning convention: short puts contribute negative dealer gamma
            if pg is not None and pg > 0:
                pg = -pg
                sign_normalized = True
            net_val = (cg or 0.0) + (pg or 0.0)
            rows.append({"strike": strike, "call_gex": cg, "put_gex": pg, "net_gex": net_val})
        rows.sort(key=lambda r: r["strike"])
        if rows:
            call_cands = [r for r in rows if r["strike"] >= spot_f * 0.995 and r["call_gex"] is not None and r["call_gex"] > 0]
            put_cands = [r for r in rows if r["strike"] <= spot_f * 1.005 and r["put_gex"] is not None and r["put_gex"] < 0]
            cw = max(call_cands, key=lambda r: r["call_gex"])["strike"] if call_cands else None
            pw = min(put_cands, key=lambda r: r["put_gex"])["strike"] if put_cands else None
            crossings = []
            for i in range(len(rows) - 1):
                a, b = rows[i], rows[i + 1]
                if (a["net_gex"] < 0 < b["net_gex"]) or (a["net_gex"] > 0 > b["net_gex"]):
                    w = abs(a["net_gex"]) / (abs(a["net_gex"]) + abs(b["net_gex"]))
                    crossings.append(round(a["strike"] + w * (b["strike"] - a["strike"]), 2))
            gf = min(crossings, key=lambda x: abs(x - spot_f)) if crossings else None
            net_tot = sum(r["net_gex"] for r in rows)
            out["gex"] = {
                "call_wall": cw,
                "put_wall": pw,
                "gamma_flip": gf,
                "net_gex_m": round(net_tot / 1e6, 2),
                "regime": "Positive Gamma" if net_tot >= 0 else "Negative Gamma",
                "is_estimate": True,
                "put_gamma_sign_normalized": sign_normalized,
                "partial_missing_side_rows": partial_rows,
                "methodology_note": "OI-based dealer GEX estimate assuming standard long-call/short-put dealer sign convention.",
            }
            if partial_rows > 0:
                out["data_quality_warnings"].append(
                    f"gex: {partial_rows} strike row(s) had a missing call or put gamma field."
                )
    elif gex_raw and "_error" in gex_raw:
        out["errors"].append(f"gex:{gex_raw['_error']}")

    # 2. Net Premium Ticks (flow confirmation / veto)
    np_raw = _uw_get(f"/stock/{t}/net-prem-ticks")
    if np_raw and "data" in np_raw and isinstance(np_raw["data"], list) and np_raw["data"]:
        ticks = np_raw["data"]
        last = ticks[-1]
        net_call = _opt_finite_float(last.get("net_call_premium"))
        net_put = _opt_finite_float(last.get("net_put_premium"))
        if net_call is None or net_put is None:
            out["net_premium"] = {
                "status": "DATA_UNAVAILABLE",
                "net_call_prem": net_call,
                "net_put_prem": net_put,
                "net_flow_diff": None,
                "delta_45m": None,
                "bias": "Unknown (Missing Fields)",
                "is_estimate": True,
            }
            out["data_quality_warnings"].append("net_prem: latest tick missing net_call_premium or net_put_premium.")
        else:
            net_flow = net_call - net_put
            prev_idx = max(0, len(ticks) - 45)
            prev = ticks[prev_idx]
            prev_call = _opt_finite_float(prev.get("net_call_premium"))
            prev_put = _opt_finite_float(prev.get("net_put_premium"))
            if prev_call is not None and prev_put is not None:
                delta_45m: Optional[float] = net_flow - (prev_call - prev_put)
                bias = (
                    "Bullish Net Prem"
                    if delta_45m > 250000
                    else ("Bearish Net Prem" if delta_45m < -250000 else "Neutral Net Prem")
                )
            else:
                delta_45m = None
                bias = "Unknown (Incomplete Window)"
            out["net_premium"] = {
                "status": "OK" if delta_45m is not None else "PARTIAL",
                "net_call_prem": round(net_call, 0),
                "net_put_prem": round(net_put, 0),
                "net_flow_diff": round(net_flow, 0),
                "delta_45m": round(delta_45m, 0) if delta_45m is not None else None,
                "bias": bias,
                "as_of": last.get("tape_time") or last.get("timestamp") or last.get("time"),
                "is_estimate": True,
            }
    elif np_raw and "_error" in np_raw:
        out["errors"].append(f"net_prem:{np_raw['_error']}")

    # 3. Recent Whale Flow Alerts (filter out multi-leg/hedges, highlight opening sweeps)
    fa_raw = _uw_get(f"/stock/{t}/flow-alerts", params={"limit": 15})
    if fa_raw and "data" in fa_raw and isinstance(fa_raw["data"], list):
        clean_alerts: List[Dict[str, Any]] = []
        bull_prem = 0.0
        bear_prem = 0.0
        for a in fa_raw["data"]:
            if a.get("has_multileg") or a.get("is_multileg"):
                continue
            prem = _opt_finite_float(a.get("total_premium") if a.get("total_premium") is not None else a.get("premium"))
            otype = str(a.get("type") or a.get("option_type") or "").upper()
            ask_prem = _opt_finite_float(a.get("total_ask_side_prem"))
            bid_prem = _opt_finite_float(a.get("total_bid_side_prem"))
            vol = _opt_int(a.get("volume"))
            oi = _opt_int(a.get("open_interest"))
            if prem is None or otype not in ("CALL", "PUT"):
                continue
            opening = (vol is not None and oi is not None and vol > oi and vol > 0)
            if ask_prem is not None and bid_prem is not None:
                side_tag = "ASK" if ask_prem >= bid_prem else "BID"
                if (otype == "CALL" and side_tag == "ASK") or (otype == "PUT" and side_tag == "BID"):
                    bull_prem += prem
                else:
                    bear_prem += prem
            else:
                side_tag = "UNKNOWN"
            clean_alerts.append(
                {
                    "contract": f"{a.get('strike')} {otype[:1]} {a.get('expiry')}",
                    "premium_k": round(prem / 1000.0, 1),
                    "side": side_tag,
                    "opening": opening,
                    "sweep": bool(a.get("has_sweep") or a.get("is_sweep")),
                }
            )
        out["whale_alerts"] = {
            "count": len(clean_alerts),
            "bull_prem_k": round(bull_prem / 1000.0, 1),
            "bear_prem_k": round(bear_prem / 1000.0, 1),
            "top": clean_alerts[:4],
            "is_estimate": True,
        }

    # 4. Dark Pool Blocks (Tier 4 Info Only)
    dp_raw = _uw_get(f"/darkpool/{t}", params={"limit": 10})
    if dp_raw and "data" in dp_raw and isinstance(dp_raw["data"], list):
        blocks = []
        for d in dp_raw["data"]:
            px = _opt_finite_float(d.get("price"))
            sz = _opt_int(d.get("size"))
            prem = _opt_finite_float(d.get("premium"))
            if prem is None and px is not None and sz is not None:
                prem = px * sz
            if px is not None and px > 0 and prem is not None and prem >= 500000:
                blocks.append({"price": round(px, 2), "size": sz or 0, "notional_m": round(prem / 1e6, 2)})
        blocks.sort(key=lambda b: -b["notional_m"])
        out["dark_pool_tier4"] = blocks[:3]

    # 5. Market Tide (broad market flow)
    mt_raw = _uw_get("/market/market-tide", params={"interval_5m": "true"})
    if mt_raw and "data" in mt_raw and isinstance(mt_raw["data"], list) and mt_raw["data"]:
        last_mt = mt_raw["data"][-1]
        ncp = _opt_finite_float(last_mt.get("net_call_premium"))
        npp = _opt_finite_float(last_mt.get("net_put_premium"))
        if ncp is None or npp is None:
            out["market_tide"] = {
                "status": "DATA_UNAVAILABLE",
                "net_call_m": None,
                "net_put_m": None,
                "bias": "Unknown",
                "is_estimate": True,
            }
        else:
            diff = ncp - npp
            out["market_tide"] = {
                "status": "OK",
                "net_call_m": round(ncp / 1e6, 2),
                "net_put_m": round(npp / 1e6, 2),
                "bias": "Bullish Tide" if diff > 10e6 else ("Bearish Tide" if diff < -10e6 else "Choppy/Flat Tide"),
                "as_of": last_mt.get("timestamp") or last_mt.get("time"),
                "is_estimate": True,
            }

    return out


def fetch_market_flow_candidates(limit: int = 8) -> List[Dict[str, Any]]:
    """
    Pulls hottest single-leg, ask-side, opening whale sweeps across the whole US market
    for Hunter Mode candidate discovery (still MUST pass all 4 Playbook gates before alerting).
    """
    if not _get_uw_key():
        return []
    raw = _uw_get("/option-trades/flow-alerts", params={"limit": 40})
    if not raw or "data" not in raw or not isinstance(raw["data"], list):
        return []
    scored: Dict[str, Dict[str, Any]] = {}
    for a in raw["data"]:
        if a.get("has_multileg") or a.get("is_multileg"):
            continue
        tk = str(a.get("ticker") or a.get("ticker_symbol") or "").upper().strip()
        if not tk or len(tk) > 5 or not tk.isalpha():
            continue
        prem = _opt_finite_float(a.get("total_premium") if a.get("total_premium") is not None else a.get("premium"))
        vol = _opt_int(a.get("volume"))
        oi = _opt_int(a.get("open_interest"))
        otype = str(a.get("type") or a.get("option_type") or "").upper()
        ask_p = _opt_finite_float(a.get("total_ask_side_prem"))
        bid_p = _opt_finite_float(a.get("total_bid_side_prem"))
        if prem is None or prem < 75000 or otype not in ("CALL", "PUT") or ask_p is None or bid_p is None:
            continue
        opening = vol is not None and oi is not None and vol > oi and vol > 100
        bull = (otype == "CALL" and ask_p >= bid_p) or (otype == "PUT" and bid_p > ask_p)
        entry = scored.setdefault(
            tk, {"ticker": tk, "bull_prem": 0.0, "bear_prem": 0.0, "opening_hits": 0, "top_contract": ""}
        )
        if bull:
            entry["bull_prem"] += prem
        else:
            entry["bear_prem"] += prem
        if opening:
            entry["opening_hits"] += 1
        if not entry["top_contract"]:
            entry["top_contract"] = f"{a.get('strike')}{otype[:1]} {a.get('expiry')}"
    ranked = sorted(
        scored.values(),
        key=lambda x: -(abs(x["bull_prem"] - x["bear_prem"]) + x["opening_hits"] * 50000),
    )
    return ranked[:limit]


if __name__ == "__main__":
    import json, sys

    sym = sys.argv[1] if len(sys.argv) > 1 else "SPY"
    px = float(sys.argv[2]) if len(sys.argv) > 2 else 730.0
    print(json.dumps(fetch_uw_intelligence(sym, px), indent=2))

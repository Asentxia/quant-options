from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

UW_BASE = "https://api.unusualwhales.com/api"
_UW_SEMAPHORE = threading.BoundedSemaphore(3)


def _get_uw_key() -> str:
    # Reload in case .env was updated without restarting process
    load_dotenv(Path(__file__).resolve().parent / ".env", override=True)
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
        "User-Agent": "OptionsCopilot/1.0",
    }
    with _UW_SEMAPHORE:
        try:
            r = requests.get(f"{UW_BASE}{path}", headers=headers, params=params or {}, timeout=timeout)
            if r.status_code == 200:
                return r.json()
            return {"_error": f"HTTP {r.status_code}", "_detail": r.text[:160]}
        except Exception as e:
            return {"_error": str(e)}


def fetch_uw_intelligence(ticker: str, spot: float) -> Dict[str, Any]:
    """
    Pulls institutional options intelligence from Unusual Whales when UNUSUAL_WHALES_API_KEY is set:
    1. GEX by Strike (Call Wall, Put Wall, Gamma Flip, Net GEX)
    2. Net Premium Ticks (live bullish/bearish flow + 3-bar price divergence inputs)
    3. Recent Whale Flow Alerts (sweeps, opening trades Vol > OI, ask-side aggression)
    4. Top Dark Pool Blocks (Tier 4 Info Only)
    5. Market Tide (broad SPY/market net call vs put premium)
    """
    t = ticker.upper().split(".")[-1]
    if not _get_uw_key():
        return {"available": False, "reason": "Add UNUSUAL_WHALES_API_KEY to C:\\dev\\options-copilot\\.env"}

    out: Dict[str, Any] = {"available": True, "ticker": t, "errors": []}

    # 1. GEX by Strike
    gex_raw = _uw_get(f"/stock/{t}/greek-exposure/strike")
    if gex_raw and "data" in gex_raw and isinstance(gex_raw["data"], list) and gex_raw["data"]:
        rows = []
        for item in gex_raw["data"]:
            try:
                strike = float(item.get("strike") or item.get("strike_price") or 0)
                if strike <= 0 or abs(strike - spot) / spot > 0.15:
                    continue
                cg = float(item.get("call_gamma") or item.get("call_gex") or 0)
                pg = float(item.get("put_gamma") or item.get("put_gex") or 0)
                # Ensure put gamma sign convention is negative if UW returns unsigned
                if pg > 0:
                    pg = -pg
                rows.append({"strike": strike, "call_gex": cg, "put_gex": pg, "net_gex": cg + pg})
            except Exception:
                continue
        rows.sort(key=lambda r: r["strike"])
        if rows:
            call_cands = [r for r in rows if r["strike"] >= spot * 0.995 and r["call_gex"] > 0]
            put_cands = [r for r in rows if r["strike"] <= spot * 1.005 and r["put_gex"] < 0]
            cw = max(call_cands, key=lambda r: r["call_gex"])["strike"] if call_cands else None
            pw = min(put_cands, key=lambda r: r["put_gex"])["strike"] if put_cands else None
            crossings = []
            for i in range(len(rows) - 1):
                a, b = rows[i], rows[i + 1]
                if (a["net_gex"] < 0 < b["net_gex"]) or (a["net_gex"] > 0 > b["net_gex"]):
                    w = abs(a["net_gex"]) / (abs(a["net_gex"]) + abs(b["net_gex"]))
                    crossings.append(round(a["strike"] + w * (b["strike"] - a["strike"]), 2))
            gf = min(crossings, key=lambda x: abs(x - spot)) if crossings else None
            net_tot = sum(r["net_gex"] for r in rows)
            out["gex"] = {
                "call_wall": cw,
                "put_wall": pw,
                "gamma_flip": gf,
                "net_gex_m": round(net_tot / 1e6, 2),
                "regime": "Positive Gamma" if net_tot >= 0 else "Negative Gamma",
            }
    elif gex_raw and "_error" in gex_raw:
        out["errors"].append(f"gex:{gex_raw['_error']}")

    # 2. Net Premium Ticks (flow confirmation / veto)
    np_raw = _uw_get(f"/stock/{t}/net-prem-ticks")
    if np_raw and "data" in np_raw and isinstance(np_raw["data"], list) and np_raw["data"]:
        ticks = np_raw["data"]
        last = ticks[-1]
        net_call = float(last.get("net_call_premium") or 0)
        net_put = float(last.get("net_put_premium") or 0)
        net_flow = net_call - net_put
        # Check last ~45 min trend (last 45 ticks if 1-min)
        prev_idx = max(0, len(ticks) - 45)
        prev = ticks[prev_idx]
        prev_flow = float(prev.get("net_call_premium") or 0) - float(prev.get("net_put_premium") or 0)
        delta_45m = net_flow - prev_flow
        bias = "Bullish Net Prem" if delta_45m > 250000 else ("Bearish Net Prem" if delta_45m < -250000 else "Neutral Net Prem")
        out["net_premium"] = {
            "net_call_prem": round(net_call, 0),
            "net_put_prem": round(net_put, 0),
            "net_flow_diff": round(net_flow, 0),
            "delta_45m": round(delta_45m, 0),
            "bias": bias,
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
                continue  # Playbook rule: filter multi-leg spreads/hedges
            prem = float(a.get("total_premium") or a.get("premium") or 0)
            otype = str(a.get("type") or a.get("option_type") or "").upper()
            ask_prem = float(a.get("total_ask_side_prem") or 0)
            bid_prem = float(a.get("total_bid_side_prem") or 0)
            vol = int(a.get("volume") or 0)
            oi = int(a.get("open_interest") or 0)
            opening = vol > oi and vol > 0
            side_tag = "ASK" if ask_prem >= bid_prem else "BID"
            if (otype == "CALL" and side_tag == "ASK") or (otype == "PUT" and side_tag == "BID"):
                bull_prem += prem
            else:
                bear_prem += prem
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
        }

    # 4. Dark Pool Blocks (Tier 4 Info Only)
    dp_raw = _uw_get(f"/darkpool/{t}", params={"limit": 10})
    if dp_raw and "data" in dp_raw and isinstance(dp_raw["data"], list):
        blocks = []
        for d in dp_raw["data"]:
            px = float(d.get("price") or 0)
            sz = int(d.get("size") or 0)
            prem = float(d.get("premium") or (px * sz))
            if px > 0 and prem >= 500000:
                blocks.append({"price": round(px, 2), "size": sz, "notional_m": round(prem / 1e6, 2)})
        blocks.sort(key=lambda b: -b["notional_m"])
        out["dark_pool_tier4"] = blocks[:3]

    # 5. Market Tide (broad market flow)
    mt_raw = _uw_get("/market/market-tide", params={"interval_5m": "true"})
    if mt_raw and "data" in mt_raw and isinstance(mt_raw["data"], list) and mt_raw["data"]:
        last_mt = mt_raw["data"][-1]
        ncp = float(last_mt.get("net_call_premium") or 0)
        npp = float(last_mt.get("net_put_premium") or 0)
        diff = ncp - npp
        out["market_tide"] = {
            "net_call_m": round(ncp / 1e6, 2),
            "net_put_m": round(npp / 1e6, 2),
            "bias": "Bullish Tide" if diff > 10e6 else ("Bearish Tide" if diff < -10e6 else "Choppy/Flat Tide"),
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
        prem = float(a.get("total_premium") or a.get("premium") or 0)
        vol = int(a.get("volume") or 0)
        oi = int(a.get("open_interest") or 0)
        otype = str(a.get("type") or a.get("option_type") or "").upper()
        ask_p = float(a.get("total_ask_side_prem") or 0)
        bid_p = float(a.get("total_bid_side_prem") or 0)
        if prem < 75000:
            continue
        opening = vol > oi and vol > 100
        bull = (otype == "CALL" and ask_p >= bid_p) or (otype == "PUT" and bid_p > ask_p)
        entry = scored.setdefault(tk, {"ticker": tk, "bull_prem": 0.0, "bear_prem": 0.0, "opening_hits": 0, "top_contract": ""})
        if bull:
            entry["bull_prem"] += prem
        else:
            entry["bear_prem"] += prem
        if opening:
            entry["opening_hits"] += 1
        if not entry["top_contract"]:
            entry["top_contract"] = f"{a.get('strike')}{otype[:1]} {a.get('expiry')}"
    ranked = sorted(scored.values(), key=lambda x: -(abs(x["bull_prem"] - x["bear_prem"]) + x["opening_hits"] * 50000))
    return ranked[:limit]


if __name__ == "__main__":
    import json, sys
    sym = sys.argv[1] if len(sys.argv) > 1 else "SPY"
    px = float(sys.argv[2]) if len(sys.argv) > 2 else 730.0
    print(json.dumps(fetch_uw_intelligence(sym, px), indent=2))

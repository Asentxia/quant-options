from __future__ import annotations

import json
import math
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from dotenv import load_dotenv

from news_feed import fetch_live_news
from uw_client import fetch_uw_intelligence
from causal_moves import compute_squeeze_details, classify_move_action, compute_robinhood_execution_guidance
import market_calendar

load_dotenv(Path(__file__).resolve().parent / ".env")

MOOMOO_CLI = os.getenv(
    "MOOMOO_CLI_PATH",
    "moomooapp-cli",
)
OPENAPI_HOST_URL = os.getenv("OPENAPI_HOST_URL", "http://127.0.0.1:22222")

TZ_ET = ZoneInfo("America/New_York")
TZ_MST = ZoneInfo("America/Phoenix")

# Strictly read-only Moomoo CLI command allowlist (blocks any trade/order/cancel/modify verbs)
READ_ONLY_MOOMOO_COMMANDS = frozenset({
    "get-security-snapshot",
    "request-history-kl",
    "get-option-expiration-date",
    "get-option-chain",
    "get-acc-list",
    "get-market-state",
})


def run_moomoo(args: List[str], timeout: int = 20) -> Dict[str, Any]:
    if not args or args[0] not in READ_ONLY_MOOMOO_COMMANDS:
        verb = args[0] if args else "<empty>"
        raise PermissionError(
            f"Blocked non-allowlisted Moomoo CLI command {verb!r}. Virtuoso enforces strictly read-only access."
        )
    env = os.environ.copy()
    env["OPENAPI_HOST_URL"] = OPENAPI_HOST_URL
    cmd = [MOOMOO_CLI, *args]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=timeout,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Moomoo CLI error ({res.returncode}): {res.stderr.strip() or res.stdout.strip()}")
    out = res.stdout.strip()
    if not out:
        return {}
    return json.loads(out)


def normalize_us_symbol(ticker: str) -> str:
    t = ticker.strip().upper()
    return t if "." in t else f"US.{t}"


def fetch_snapshot(symbols: List[str]) -> List[Dict[str, Any]]:
    if not symbols:
        return []
    out: List[Dict[str, Any]] = []
    for i in range(0, len(symbols), 80):
        batch = symbols[i : i + 80]
        data = run_moomoo(["get-security-snapshot", *batch])
        out.extend(data.get("snapshot_list", []))
    return out


def fetch_klines(
    symbol: str,
    kl_type: str,
    begin_date: str,
    end_date: str,
    max_pages: int = 5,
) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    next_key: Optional[str] = None
    for _ in range(max_pages):
        args = [
            "request-history-kl",
            "--kl-type",
            kl_type,
            "--rehab-type",
            "FORWARD",
            "--begin-time",
            begin_date,
            "--end-time",
            end_date,
            "--max-ack-kl-num",
            "1000",
        ]
        if next_key:
            args.extend(["--next-req-key", next_key])
        args.append(symbol)
        data = run_moomoo(args)
        kl = data.get("kl_list", [])
        if kl:
            rows.extend(kl)
        next_key = data.get("next_req_key")
        if not next_key:
            break

    if not rows:
        return pd.DataFrame(columns=["time", "timestamp", "open", "high", "low", "close", "volume", "turnover"])

    df = pd.DataFrame(rows)
    if "is_blank" in df.columns:
        df = df[df["is_blank"] != True].copy()
    df = df.rename(
        columns={
            "open_price": "open",
            "high_price": "high",
            "low_price": "low",
            "close_price": "close",
        }
    )
    for col in ["open", "high", "low", "close", "volume", "turnover", "timestamp"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["timestamp", "open", "high", "low", "close"])
    df = df.drop_duplicates(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)
    return df


def split_closed_and_forming(
    df: pd.DataFrame,
    now_ts: float,
    bar_duration_seconds: int = 0,
    timestamp_mode: str = "close",
) -> Tuple[pd.DataFrame, Optional[Dict[str, Any]]]:
    if df.empty:
        return df, None
    finite_mask = np.isfinite(df["timestamp"]) & np.isfinite(df["open"]) & np.isfinite(df["high"]) & np.isfinite(df["low"]) & np.isfinite(df["close"])
    clean = df[finite_mask]
    if clean.empty:
        return clean.copy().reset_index(drop=True), None
    if timestamp_mode == "open" and bar_duration_seconds > 0:
        bar_end = clean["timestamp"] + float(bar_duration_seconds)
    else:
        bar_end = clean["timestamp"]
    closed = clean[bar_end <= now_ts].copy().reset_index(drop=True)
    forming_df = clean[bar_end > now_ts]
    forming = None
    if not forming_df.empty:
        row = forming_df.iloc[-1]
        forming = {
            "time": str(row["time"]),
            "timestamp": float(row["timestamp"]),
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row["volume"]),
        }
    return closed, forming


def compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    if df.empty or len(df) < 2:
        return pd.Series(dtype=float)
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev_close).abs(),
            (df["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / period, adjust=False, min_periods=min(period, len(df))).mean()


def compute_ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def compute_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    if len(series) < period + 1:
        return pd.Series(dtype=float)
    delta = series.diff()
    gain = delta.clip(lower=0.0).ewm(alpha=1.0 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0.0)).ewm(alpha=1.0 / period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def find_confirmed_pivots(df: pd.DataFrame, k: int = 2) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    highs: List[Dict[str, Any]] = []
    lows: List[Dict[str, Any]] = []
    n = len(df)
    if n < 2 * k + 1:
        return highs, lows
    h = df["high"].values
    l = df["low"].values
    ts = df["timestamp"].values
    tstr = df["time"].values
    for i in range(k, n - k):
        win_h = h[i - k : i + k + 1]
        win_l = l[i - k : i + k + 1]
        if h[i] == np.max(win_h) and np.sum(win_h == h[i]) == 1:
            highs.append({"idx": i, "price": float(h[i]), "timestamp": float(ts[i]), "time": str(tstr[i])})
        if l[i] == np.min(win_l) and np.sum(win_l == l[i]) == 1:
            lows.append({"idx": i, "price": float(l[i]), "timestamp": float(ts[i]), "time": str(tstr[i])})
    return highs, lows


def cluster_sr_zones(prices: List[float], spot: float, atr: float, top_n: int = 3) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    if not prices or atr <= 0:
        return [], []
    tol = max(0.25 * atr, spot * 0.0005)
    sorted_p = sorted(prices)
    clusters: List[List[float]] = []
    for p in sorted_p:
        if not clusters or abs(p - np.mean(clusters[-1])) > tol:
            clusters.append([p])
        else:
            clusters[-1].append(p)
    zones = [
        {"price": round(float(np.mean(c)), 2), "low": round(float(min(c)), 2), "high": round(float(max(c)), 2), "touches": len(c)}
        for c in clusters
    ]
    above = sorted([z for z in zones if z["price"] > spot + tol * 0.2], key=lambda z: (-z["touches"], abs(z["price"] - spot)))[:top_n]
    below = sorted([z for z in zones if z["price"] < spot - tol * 0.2], key=lambda z: (-z["touches"], abs(z["price"] - spot)))[:top_n]
    return sorted(above, key=lambda z: z["price"]), sorted(below, key=lambda z: -z["price"])


def compute_volume_profile(df: pd.DataFrame, bins: int = 40) -> Dict[str, Any]:
    if df.empty or df["volume"].sum() <= 0:
        return {"poc": None, "vah": None, "val": None}
    lo, hi = float(df["low"].min()), float(df["high"].max())
    if hi <= lo:
        return {"poc": round(lo, 2), "vah": round(hi, 2), "val": round(lo, 2)}
    edges = np.linspace(lo, hi, bins + 1)
    centers = 0.5 * (edges[:-1] + edges[1:])
    typical = (df["high"] + df["low"] + df["close"]) / 3.0
    idx = np.clip(np.digitize(typical, edges) - 1, 0, bins - 1)
    vol_by_bin = np.zeros(bins, dtype=float)
    np.add.at(vol_by_bin, idx, df["volume"].values)
    poc_idx = int(np.argmax(vol_by_bin))
    target_vol = 0.70 * float(vol_by_bin.sum())
    left = right = poc_idx
    acc = float(vol_by_bin[poc_idx])
    while acc < target_vol and (left > 0 or right < bins - 1):
        lv = vol_by_bin[left - 1] if left > 0 else -1.0
        rv = vol_by_bin[right + 1] if right < bins - 1 else -1.0
        if rv >= lv and right < bins - 1:
            right += 1
            acc += float(vol_by_bin[right])
        elif left > 0:
            left -= 1
            acc += float(vol_by_bin[left])
        else:
            break
    return {"poc": round(float(centers[poc_idx]), 2), "vah": round(float(centers[right]), 2), "val": round(float(centers[left]), 2)}


def compute_session_vwap_with_bands(df_today: pd.DataFrame) -> Tuple[pd.Series, Optional[float]]:
    if df_today.empty:
        return pd.Series(dtype=float), None
    tp = (df_today["high"] + df_today["low"] + df_today["close"]) / 3.0
    vol = df_today["volume"].astype(float)
    cum_v = vol.cumsum().replace(0, np.nan)
    vwap = (tp * vol).cumsum() / cum_v
    var = (((tp - vwap) ** 2) * vol).cumsum() / cum_v
    std = np.sqrt(var.clip(lower=0.0))
    last_std = float(std.iloc[-1]) if (len(std) > 1 and not math.isnan(float(std.iloc[-1]))) else None
    return vwap, round(last_std, 2) if last_std is not None else None


def detect_liquidity_sweep(closed_5m: pd.DataFrame, key_levels: List[Tuple[str, Optional[float]]]) -> Optional[str]:
    """Playbook: Wicks never count as level breaks — detect liquidity sweeps / fake-outs on last 2 closed 5m bars."""
    if len(closed_5m) < 2:
        return None
    last = closed_5m.iloc[-1]
    hi, lo, cl, op = float(last["high"]), float(last["low"]), float(last["close"]), float(last["open"])
    for name, lvl in key_levels:
        if lvl is None:
            continue
        # Bearish sweep (bull trap): wick above level, closed back below
        if hi > lvl and cl < lvl and op < lvl:
            return f"BULL TRAP / SWEEP ABOVE {name} (${lvl:.2f}) — wicked to ${hi:.2f}, closed back below at ${cl:.2f}"
        # Bullish sweep (bear trap): wick below level, closed back above
        if lo < lvl and cl > lvl and op > lvl:
            return f"BEAR TRAP / SWEEP BELOW {name} (${lvl:.2f}) — wicked to ${lo:.2f}, closed back above at ${cl:.2f}"
    return None


def compute_gex_and_options(symbol: str, spot: float, dte_target: Optional[int] = None) -> Dict[str, Any]:
    try:
        exp_data = run_moomoo(["get-option-expiration-date", symbol])
        dates = exp_data.get("date_list", [])
        if not dates:
            return {"available": False, "reason": "No option expirations returned"}
        chosen = dates[0]
        if dte_target is not None:
            chosen = min(dates, key=lambda d: abs(int(d.get("option_expiry_date_distance", 999)) - dte_target))
        strike_date = chosen["strike_time"]
        dte = int(chosen.get("option_expiry_date_distance", 0))

        chain_data = run_moomoo(["get-option-chain", "--begin-time", strike_date, "--end-time", strike_date, symbol])
        chain_groups = chain_data.get("option_chain", [])
        if not chain_groups:
            return {"available": False, "reason": "Empty option chain"}
        pairs = chain_groups[0].get("option", [])
        if not pairs:
            return {"available": False, "reason": "No option pairs"}

        filtered = []
        for p in pairs:
            c, pt = p.get("call", {}), p.get("put", {})
            strike = c.get("option_ex_data", {}).get("strike_price") or pt.get("option_ex_data", {}).get("strike_price")
            if strike is not None:
                filtered.append((abs(float(strike) - spot), float(strike), c, pt))
        filtered.sort(key=lambda x: x[0])
        selected = filtered[:30]

        codes: List[str] = []
        for _, _, c, pt in selected:
            cc = c.get("basic", {}).get("security", {}).get("code")
            pc = pt.get("basic", {}).get("security", {}).get("code")
            if cc:
                codes.append(f"US.{cc}")
            if pc:
                codes.append(f"US.{pc}")

        snaps = fetch_snapshot(codes)
        by_strike: Dict[float, Dict[str, Any]] = {}
        total_call_vol = total_put_vol = opening_call_strikes = opening_put_strikes = 0

        for s in snaps:
            b = s.get("basic", {})
            ox = s.get("option_ex_data", {})
            strike = float(ox.get("strike_price", 0.0))
            otype = ox.get("type", "")
            gamma = float(ox.get("gamma", 0.0) or 0.0)
            delta = float(ox.get("delta", 0.0) or 0.0)
            theta = float(ox.get("theta", 0.0) or 0.0)
            vega = float(ox.get("vega", 0.0) or 0.0)
            iv = float(ox.get("implied_volatility", 0.0) or 0.0)
            oi = int(ox.get("open_interest", 0) or 0)
            vol = int(b.get("volume", 0) or 0)
            bid = float(b.get("bid_price", 0.0) or 0.0)
            ask = float(b.get("ask_price", 0.0) or 0.0)
            mid = (bid + ask) / 2.0 if (bid > 0 and ask > 0) else float(b.get("cur_price", 0.0) or 0.0)
            code = b.get("security", {}).get("code", "")

            entry = by_strike.setdefault(
                strike,
                {"strike": strike, "call_gex": 0.0, "put_gex": 0.0, "net_gex": 0.0, "call_oi": 0, "put_oi": 0, "call_vol": 0, "put_vol": 0, "call": None, "put": None},
            )
            gex_val = gamma * oi * 100.0 * (spot ** 2) * 0.01
            info = {
                "code": code,
                "bid": bid,
                "ask": ask,
                "mid": round(mid, 4),
                "spread_pct": round(((ask - bid) / mid * 100.0), 2) if mid > 0 else None,
                "iv": round(iv, 2),
                "delta": round(delta, 4),
                "gamma": round(gamma, 5),
                "theta": round(theta, 4),
                "vega": round(vega, 4),
                "oi": oi,
                "vol": vol,
                "opening_flag": vol > oi and vol > 500,
                "rh_limit_start": round(mid, 2),
                "rh_max_slip_ceiling": round(mid * 1.015, 2) if mid > 0 else None,
            }
            if otype == "CALL":
                entry["call_gex"] = gex_val
                entry["call_oi"] = oi
                entry["call_vol"] = vol
                entry["call"] = info
                total_call_vol += vol
                if vol > oi and vol > 500:
                    opening_call_strikes += 1
            elif otype == "PUT":
                entry["put_gex"] = -gex_val
                entry["put_oi"] = oi
                entry["put_vol"] = vol
                entry["put"] = info
                total_put_vol += vol
                if vol > oi and vol > 500:
                    opening_put_strikes += 1

        profile = sorted(by_strike.values(), key=lambda x: x["strike"])
        for row in profile:
            row["net_gex"] = row["call_gex"] + row["put_gex"]

        call_candidates = [r for r in profile if r["strike"] >= spot * 0.995 and r["call_gex"] > 0]
        call_wall = max(call_candidates, key=lambda r: r["call_gex"])["strike"] if call_candidates else None
        put_candidates = [r for r in profile if r["strike"] <= spot * 1.005 and r["put_gex"] < 0]
        put_wall = min(put_candidates, key=lambda r: r["put_gex"])["strike"] if put_candidates else None

        gamma_flip = None
        crossings = []
        for i in range(len(profile) - 1):
            a, b_row = profile[i], profile[i + 1]
            if (a["net_gex"] < 0 < b_row["net_gex"]) or (a["net_gex"] > 0 > b_row["net_gex"]):
                w = abs(a["net_gex"]) / (abs(a["net_gex"]) + abs(b_row["net_gex"]))
                crossings.append(round(a["strike"] + w * (b_row["strike"] - a["strike"]), 2))
        if crossings:
            gamma_flip = min(crossings, key=lambda x: abs(x - spot))

        net_gex_total = sum(r["net_gex"] for r in profile)
        gex_regime = "Positive Gamma (Mean-Reverting)" if net_gex_total >= 0 else "Negative Gamma (Trend / Volatile)"

        atm_row = min(profile, key=lambda r: abs(r["strike"] - spot)) if profile else None
        implied_move = implied_move_pct = atm_iv = None
        if atm_row and atm_row["call"] and atm_row["put"]:
            straddle = atm_row["call"]["mid"] + atm_row["put"]["mid"]
            if straddle > 0:
                implied_move = round(straddle, 2)
                implied_move_pct = round(straddle / spot * 100.0, 2)
            atm_iv = round(0.5 * (atm_row["call"]["iv"] + atm_row["put"]["iv"]), 2)

        max_pain = None
        if profile:
            best_s, best_pain = None, float("inf")
            for cand in profile:
                s_px = cand["strike"]
                pain = sum(max(0.0, s_px - r["strike"]) * r["call_oi"] * 100.0 + max(0.0, r["strike"] - s_px) * r["put_oi"] * 100.0 for r in profile)
                if pain < best_pain:
                    best_pain, best_s = pain, s_px
            max_pain = best_s

        pcr_vol = round(total_put_vol / total_call_vol, 2) if total_call_vol > 0 else None
        flow_bias = "Neutral"
        if pcr_vol is not None:
            if pcr_vol < 0.80:
                flow_bias = "Call-Heavy (Bullish)"
            elif pcr_vol > 1.15:
                flow_bias = "Put-Heavy (Bearish)"

        return {
            "available": True,
            "expiry": strike_date,
            "dte": dte,
            "call_wall": call_wall,
            "put_wall": put_wall,
            "gamma_flip": gamma_flip,
            "net_gex_total_m": round(net_gex_total / 1e6, 2),
            "gex_regime": gex_regime,
            "atm_strike": atm_row["strike"] if atm_row else None,
            "atm_iv": atm_iv,
            "implied_move": implied_move,
            "implied_move_pct": implied_move_pct,
            "max_pain_tier4": max_pain,
            "total_call_vol": total_call_vol,
            "total_put_vol": total_put_vol,
            "put_call_vol_ratio": pcr_vol,
            "opening_call_strikes": opening_call_strikes,
            "opening_put_strikes": opening_put_strikes,
            "flow_bias": flow_bias,
            "profile": [
                {
                    "strike": r["strike"],
                    "call_gex_m": round(r["call_gex"] / 1e6, 3),
                    "put_gex_m": round(r["put_gex"] / 1e6, 3),
                    "net_gex_m": round(r["net_gex"] / 1e6, 3),
                    "call_oi": r["call_oi"],
                    "put_oi": r["put_oi"],
                    "call_vol": r["call_vol"],
                    "put_vol": r["put_vol"],
                    "call": r["call"],
                    "put": r["put"],
                }
                for r in profile
            ],
        }
    except Exception as e:
        return {"available": False, "reason": str(e)}


def parse_contract_spec(spec: Optional[str]) -> Optional[Dict[str, Any]]:
    if not spec:
        return None
    s = spec.strip().upper()
    m = re.search(r"(\d+(?:\.\d+)?)\s*([CP])", s)
    if not m:
        return None
    strike = float(m.group(1))
    side = "CALL" if m.group(2) == "C" else "PUT"
    dte_m = re.search(r"(\d+)\s*DTE", s)
    dte = int(dte_m.group(1)) if dte_m else 0
    return {"strike": strike, "side": side, "dte": dte, "raw": spec.strip()}


def check_level_break(level: float, direction: str, closed_5m: pd.DataFrame, closed_15m: pd.DataFrame, is_short_dte: bool = True) -> Dict[str, Any]:
    buf = level * 0.001
    broke_15m = broke_5m = vol_ok_15m = vol_ok_5m = False
    if len(closed_15m) >= 2:
        last15 = closed_15m.iloc[-1]
        vma15 = float(closed_15m["volume"].tail(20).mean())
        vol_ok_15m = float(last15["volume"]) > vma15
        broke_15m = (float(last15["close"]) >= level + buf if direction == "UP" else float(last15["close"]) <= level - buf) and vol_ok_15m
    if len(closed_5m) >= 3:
        last2 = closed_5m.iloc[-2:]
        vma5 = float(closed_5m["volume"].tail(20).mean())
        vol_ok_5m = bool((last2["volume"] > vma5).any())
        broke_5m = (bool((last2["close"] > level).all()) if direction == "UP" else bool((last2["close"] < level).all())) and vol_ok_5m
    return {"confirmed": broke_5m if is_short_dte else (broke_15m or broke_5m), "broke_15m_01pct": broke_15m, "broke_2x5m": broke_5m}


def analyze_ticker(
    ticker: str,
    contract_spec: Optional[str] = None,
    entry_price: Optional[float] = None,
    include_candles: bool = False,
    include_news: bool = True,
    include_uw: bool = True,
) -> Dict[str, Any]:
    symbol = normalize_us_symbol(ticker)
    t_clean = symbol.split(".")[-1]
    now_utc = datetime.now(timezone.utc)
    now_ts = now_utc.timestamp()
    now_et = now_utc.astimezone(TZ_ET)
    now_mst = now_utc.astimezone(TZ_MST)
    today_et_str = now_et.strftime("%Y-%m-%d")
    tomorrow_et_str = (now_et + timedelta(days=1)).strftime("%Y-%m-%d")

    # 0. NEWS FIRST (Zero-Cost Live RSS)
    news = fetch_live_news(t_clean) if include_news else {"source": "skipped", "summary": "", "fresh_bullish_catalyst": False, "halt_flag": False, "macro_window": None}

    # 1. Live Snapshot (fetch SPY alongside for Relative Strength!)
    snap_syms = [symbol] if t_clean == "SPY" else [symbol, "US.SPY"]
    snaps = fetch_snapshot(snap_syms)
    if not snaps:
        raise RuntimeError(f"No snapshot returned for {symbol}")
    snap = snaps[0]["basic"]
    spy_snap = snaps[1]["basic"] if len(snaps) > 1 else snap

    spot = float(snap["cur_price"])
    if not math.isfinite(spot) or spot <= 0:
        raise ValueError(f"Invalid or non-finite spot price for {symbol}: {spot!r}")
    bid = float(snap.get("bid_price", spot))
    ask = float(snap.get("ask_price", spot))
    pdc = float(snap.get("last_close_price", spot))
    quote_quality_issues: List[str] = []
    if not (math.isfinite(bid) and math.isfinite(ask)):
        quote_quality_issues.append("DATA QUALITY: Underlying bid/ask quote contains non-finite values.")
        bid = spot
        ask = spot
    elif bid > 0 and ask > 0 and bid > ask:
        quote_quality_issues.append(f"DATA QUALITY: Crossed underlying quote detected (bid ${bid:.2f} > ask ${ask:.2f}).")
    day_chg_pct = round((spot - pdc) / pdc * 100.0, 2) if pdc > 0 else 0.0
    spy_pdc = float(spy_snap.get("last_close_price", spy_snap["cur_price"]))
    spy_chg_pct = round((float(spy_snap["cur_price"]) - spy_pdc) / spy_pdc * 100.0, 2) if spy_pdc > 0 else 0.0
    rs_vs_spy = round(day_chg_pct - spy_chg_pct, 2)
    rs_label = "Benchmark (SPY)" if t_clean == "SPY" else (f"Outperforming SPY ({rs_vs_spy:+.2f}%)" if rs_vs_spy > 0.35 else (f"Lagging SPY ({rs_vs_spy:+.2f}%)" if rs_vs_spy < -0.35 else f"In-Line w/ SPY ({rs_vs_spy:+.2f}%)"))

    pm = snap.get("pre_market", {}) or {}
    pmh = float(pm["high_price"]) if pm.get("high_price") else None
    pml = float(pm["low_price"]) if pm.get("low_price") else None
    moomoo_vwap = float(snap["avg_price"]) if snap.get("avg_price") else None
    is_suspended = bool(snap.get("is_suspend", False)) or bool(news.get("halt_flag"))

    # 2. Strictly Closed K-lines (5m, 15m, Daily)
    start_intraday = (now_et - timedelta(days=7)).strftime("%Y-%m-%d")
    start_daily = (now_et - timedelta(days=340)).strftime("%Y-%m-%d")
    df5_raw = fetch_klines(symbol, "MINUTE5", start_intraday, tomorrow_et_str)
    df15_raw = fetch_klines(symbol, "MINUTE15", start_intraday, tomorrow_et_str)
    df_day_raw = fetch_klines(symbol, "DAY", start_daily, tomorrow_et_str)

    df5, forming_5m = split_closed_and_forming(df5_raw, now_ts)
    df15, _ = split_closed_and_forming(df15_raw, now_ts)
    df_day_closed = df_day_raw[df_day_raw["time"].str.slice(0, 10) < today_et_str].copy().reset_index(drop=True)

    pdh = float(df_day_closed.iloc[-1]["high"]) if not df_day_closed.empty else None
    pdl = float(df_day_closed.iloc[-1]["low"]) if not df_day_closed.empty else None
    if not df_day_closed.empty:
        pdc = float(df_day_closed.iloc[-1]["close"])

    sma50 = round(float(df_day_closed["close"].tail(50).mean()), 2) if len(df_day_closed) >= 50 else None
    sma200 = round(float(df_day_closed["close"].tail(200).mean()), 2) if len(df_day_closed) >= 200 else None
    day_piv_h, day_piv_l = find_confirmed_pivots(df_day_closed.tail(60).reset_index(drop=True), k=2)

    df5_today = df5[df5["time"].str.startswith(today_et_str)].copy().reset_index(drop=True)
    df5_today_rth = df5_today[df5_today["time"].str.slice(11, 16) >= "09:35"].copy().reset_index(drop=True)

    vwap_series_today, vwap_std = compute_session_vwap_with_bands(df5_today_rth)
    if not vwap_series_today.empty and not math.isnan(float(vwap_series_today.iloc[-1])):
        session_vwap = round(float(vwap_series_today.iloc[-1]), 2)
        vwap_source = "rth_5m_bars"
    elif moomoo_vwap and math.isfinite(moomoo_vwap) and moomoo_vwap > 0:
        session_vwap = round(moomoo_vwap, 2)
        vwap_source = "moomoo_avg_price"
    else:
        session_vwap = round(spot, 2)
        vwap_source = "unavailable_spot_fallback"
        quote_quality_issues.append("DATA QUALITY: Session VWAP unavailable from RTH bars/feed; temporarily displaying spot reference.")

    vwap_upper_1s = round(session_vwap + vwap_std, 2) if vwap_std else None
    vwap_lower_1s = round(session_vwap - vwap_std, 2) if vwap_std else None
    vwap_upper_2s = round(session_vwap + 2 * vwap_std, 2) if vwap_std else None
    vwap_lower_2s = round(session_vwap - 2 * vwap_std, 2) if vwap_std else None

    vwap_slope = "Flat"
    if len(vwap_series_today) >= 6:
        dv = float(vwap_series_today.iloc[-1] - vwap_series_today.iloc[-6])
        vwap_slope = "Rising" if dv > spot * 0.0004 else ("Falling" if dv < -spot * 0.0004 else "Flat")
    elif len(vwap_series_today) >= 2:
        dv = float(vwap_series_today.iloc[-1] - vwap_series_today.iloc[0])
        vwap_slope = "Rising" if dv > 0 else ("Falling" if dv < 0 else "Flat")

    or15_bars = df5_today_rth[df5_today_rth["time"].str.slice(11, 16) <= "09:45"]
    or15_complete = len(or15_bars) >= 3
    or15h = round(float(or15_bars["high"].max()), 2) if not or15_bars.empty else None
    or15l = round(float(or15_bars["low"].min()), 2) if not or15_bars.empty else None

    or30_bars = df5_today_rth[df5_today_rth["time"].str.slice(11, 16) <= "10:00"]
    or30_complete = len(or30_bars) >= 6
    or30h = round(float(or30_bars["high"].max()), 2) if not or30_bars.empty else None
    or30l = round(float(or30_bars["low"].min()), 2) if not or30_bars.empty else None

    atr5_s = compute_atr(df5, 14)
    atr15_s = compute_atr(df15, 14)
    atr5 = round(float(atr5_s.iloc[-1]), 3) if not atr5_s.empty else round(spot * 0.002, 3)
    atr15 = round(float(atr15_s.iloc[-1]), 3) if not atr15_s.empty else round(spot * 0.004, 3)

    ema9_5m = round(float(compute_ema(df5["close"], 9).iloc[-1]), 2) if not df5.empty else None
    ema21_5m = round(float(compute_ema(df5["close"], 21).iloc[-1]), 2) if not df5.empty else None
    ema21_15m = round(float(compute_ema(df15["close"], 21).iloc[-1]), 2) if not df15.empty else None

    rsi5_s = compute_rsi(df5["close"], 14)
    rsi15_s = compute_rsi(df15["close"], 14)
    rsi5 = round(float(rsi5_s.iloc[-1]), 1) if not rsi5_s.empty and not math.isnan(float(rsi5_s.iloc[-1])) else None
    rsi15 = round(float(rsi15_s.iloc[-1]), 1) if not rsi15_s.empty and not math.isnan(float(rsi15_s.iloc[-1])) else None

    last_closed_5m = df5.iloc[-1] if not df5.empty else None
    last_close = float(last_closed_5m["close"]) if last_closed_5m is not None else spot
    last_close_15m = float(df15.iloc[-1]["close"]) if not df15.empty else last_close
    vol_ma20_5m = float(df5["volume"].tail(20).mean()) if len(df5) >= 5 else 0.0
    last_vol_5m = float(last_closed_5m["volume"]) if last_closed_5m is not None else 0.0
    rvol_5m = round(last_vol_5m / vol_ma20_5m, 2) if vol_ma20_5m > 0 else 1.0

    # Multi-Timeframe Alignment Score (5m vs VWAP/21EMA, 15m vs 21EMA, Daily vs 50DMA)
    mtf_bull = 0
    mtf_total = 0
    if ema21_5m is not None:
        mtf_total += 1
        if last_close >= session_vwap and last_close >= ema21_5m:
            mtf_bull += 1
    if ema21_15m is not None:
        mtf_total += 1
        if last_close_15m >= ema21_15m:
            mtf_bull += 1
    if sma50 is not None:
        mtf_total += 1
        if spot >= sma50:
            mtf_bull += 1
    mtf_summary = f"{mtf_bull}/{mtf_total} Bullish" if mtf_total > 0 else "N/A"

    squeeze_on = False
    if len(df5) >= 20:
        sma20 = df5["close"].rolling(20).mean().iloc[-1]
        std20 = df5["close"].rolling(20).std().iloc[-1]
        kc_mid = compute_ema(df5["close"], 20).iloc[-1]
        squeeze_on = bool((sma20 + 2 * std20) < (kc_mid + 1.5 * atr5) and (sma20 - 2 * std20) > (kc_mid - 1.5 * atr5))

    piv5_h, piv5_l = find_confirmed_pivots(df5.tail(80).reset_index(drop=True), k=2)
    piv15_h, piv15_l = find_confirmed_pivots(df15.tail(80).reset_index(drop=True), k=2)
    structure = "Range / Developing"
    if len(piv5_h) >= 2 and len(piv5_l) >= 2:
        hh, hl = piv5_h[-1]["price"] > piv5_h[-2]["price"], piv5_l[-1]["price"] > piv5_l[-2]["price"]
        lh, ll = piv5_h[-1]["price"] < piv5_h[-2]["price"], piv5_l[-1]["price"] < piv5_l[-2]["price"]
        structure = "Bullish Uptrend (HH/HL)" if (hh and hl) else ("Bearish Downtrend (LH/LL)" if (lh and ll) else ("Broadening / Volatile" if (hh and ll) else "Consolidation / Coiling"))
    last_swing_high = piv5_h[-1]["price"] if piv5_h else None
    last_swing_low = piv5_l[-1]["price"] if piv5_l else None

    sweep_alert = detect_liquidity_sweep(df5, [("PDH", pdh), ("PDL", pdl), ("PMH", pmh), ("PML", pml), ("OR15H", or15h), ("OR15L", or15l), ("Swing High", last_swing_high), ("Swing Low", last_swing_low)])

    all_piv_prices = [p["price"] for p in piv15_h] + [p["price"] for p in piv15_l] + [p["price"] for p in day_piv_h[-6:]] + [p["price"] for p in day_piv_l[-6:]]
    sr_above, sr_below = cluster_sr_zones(all_piv_prices, spot, atr15, top_n=3)

    vp = compute_volume_profile(df5.tail(234))
    vp_acceptance = "Inside Value"
    if vp["vah"] and vp["val"] and len(df15) >= 2:
        c2 = df15["close"].tail(2)
        if bool((c2 > vp["vah"]).all()):
            vp_acceptance = "Accepted Above VAH"
        elif bool((c2 < vp["val"]).all()):
            vp_acceptance = "Accepted Below VAL"

    # Options Chain + Live Dealer GEX (Moomoo + Unusual Whales fusion)
    parsed = parse_contract_spec(contract_spec)
    gex = compute_gex_and_options(symbol, spot, dte_target=parsed["dte"] if parsed else 0)
    uw = fetch_uw_intelligence(t_clean, spot) if include_uw else {"available": False, "reason": "skipped"}

    # Fuse UW GEX if Moomoo GEX was unavailable or missing walls
    if uw.get("available") and uw.get("gex"):
        ug = uw["gex"]
        if not gex.get("call_wall") and ug.get("call_wall"):
            gex["call_wall"] = ug["call_wall"]
        if not gex.get("put_wall") and ug.get("put_wall"):
            gex["put_wall"] = ug["put_wall"]
        if not gex.get("gamma_flip") and ug.get("gamma_flip"):
            gex["gamma_flip"] = ug["gamma_flip"]
        if not gex.get("gex_regime") and ug.get("regime"):
            gex["gex_regime"] = f"{ug['regime']} (UW)"

    # Contract Audit + Time-Adjusted Reachability + Robinhood Limit-Walk
    contract_audit = None
    if parsed:
        target_strike = parsed["strike"]
        side_key = "call" if parsed["side"] == "CALL" else "put"
        cinfo = None
        if gex.get("available") and gex.get("profile"):
            match_row = min(gex["profile"], key=lambda r: abs(r["strike"] - target_strike))
            if abs(match_row["strike"] - target_strike) < 0.01:
                cinfo = match_row.get(side_key)
        dist_to_strike = round(target_strike - spot, 2)
        dist_atr = round(abs(dist_to_strike) / atr15, 2) if atr15 > 0 else None
        implied_move = gex.get("implied_move")

        # Remaining session time scaling for 0DTE reachability (early-close aware in America/New_York)
        rem_mins = max(5.0, market_calendar.remaining_session_minutes(now_utc))
        tot_mins = max(60.0, market_calendar.total_session_minutes(now_utc))
        rem_frac = min(1.0, rem_mins / tot_mins)
        rem_expected = round(implied_move * math.sqrt(rem_frac), 2) if (implied_move and parsed["dte"] == 0) else implied_move

        is_itm = (parsed["side"] == "CALL" and spot >= target_strike) or (parsed["side"] == "PUT" and spot <= target_strike)
        if is_itm:
            reach = "ITM"
        elif rem_expected and abs(dist_to_strike) <= rem_expected * 0.7:
            reach = "Reachable"
        elif rem_expected and abs(dist_to_strike) <= rem_expected:
            reach = "Stretched"
        elif rem_expected:
            reach = "Lotto / Unlikely"
        else:
            reach = "Unknown"

        lottery_otm = bool(implied_move and not is_itm and abs(dist_to_strike) > implied_move)
        wide_spread = bool(cinfo and cinfo.get("spread_pct") is not None and (cinfo["spread_pct"] > 5.0 or (cinfo["mid"] < 2.0 and (cinfo["ask"] - cinfo["bid"]) > 0.10)))
        contract_audit = {
            "spec": parsed,
            "entry_price": entry_price,
            "quote": cinfo,
            "distance_to_strike": dist_to_strike,
            "distance_in_atr15": dist_atr,
            "remaining_expected_move": rem_expected,
            "reachability": reach,
            "lottery_otm_flag": lottery_otm,
            "wide_spread_flag": wide_spread,
        }

    # Guardrails & Flow Divergence
    warnings: List[str] = list(quote_quality_issues)
    if is_suspended:
        warnings.append("HALT / SUSPENDED: Exchange halt detected!")
    if news.get("macro_window"):
        warnings.append(news["macro_window"])
    if sweep_alert:
        warnings.append(sweep_alert)

    dist_vwap_atr = round((last_close - session_vwap) / atr5, 2) if atr5 > 0 else 0.0
    if abs(dist_vwap_atr) > 1.5:
        warnings.append(f"CHASING RISK: {dist_vwap_atr:+.2f} ATR(5m) from VWAP (>1.5 limit).")
    if vwap_upper_2s and last_close > vwap_upper_2s:
        warnings.append(f"STRETCHED > +2SD VWAP (${vwap_upper_2s}): Mean-reversion risk.")
    elif vwap_lower_2s and last_close < vwap_lower_2s:
        warnings.append(f"STRETCHED < -2SD VWAP (${vwap_lower_2s}): Oversold snapback risk.")

    side = parsed["side"] if parsed else ("CALL" if last_close >= session_vwap else "PUT")
    if side == "PUT" and news.get("fresh_bullish_catalyst"):
        warnings.append("FRESH BULLISH CATALYST RULE (<1 session old): Block shorts until confirmed CHOCH + failed retest.")

    lunch_active, lunch_label = market_calendar.is_lunch_lull_et(now_utc)
    lunch_lull = (parsed is None or parsed["dte"] == 0) and lunch_active
    if lunch_lull:
        warnings.append(f"0DTE LUNCH LULL ({lunch_label}): High theta bleed / chop window.")
    pin_active, pin_label = market_calendar.is_expiry_pin_window(now_utc)
    if parsed and parsed["dte"] == 0 and pin_active and abs(spot - parsed["strike"]) <= 0.25 * atr15:
        warnings.append(f"EXPIRY PIN / EXERCISE RISK ({pin_label} within 0.25 ATR of strike).")

    if contract_audit:
        if contract_audit["lottery_otm_flag"]:
            warnings.append(f"LOTTERY OTM: Strike ${parsed['strike']} outside implied move (+/-${gex.get('implied_move')}).")
        if contract_audit["wide_spread_flag"]:
            warnings.append("WIDE SPREAD: Exceeds 5% of mid (or >$0.10 sub-$2).")

    # Flow Divergence Check (UW Net Prem or Moomoo PCR)
    flow_disagrees = False
    uw_np = uw.get("net_premium") if uw.get("available") else None
    if side == "CALL" and ((uw_np and "Bearish" in uw_np["bias"]) or (gex.get("put_call_vol_ratio") and gex["put_call_vol_ratio"] > 1.15)):
        flow_disagrees = True
        warnings.append("FLOW VETO WARNING: Options flow is Put-heavy / Bearish against Calls.")
    elif side == "PUT" and ((uw_np and "Bullish" in uw_np["bias"]) or (gex.get("put_call_vol_ratio") and gex["put_call_vol_ratio"] < 0.80)):
        flow_disagrees = True
        warnings.append("FLOW VETO WARNING: Options flow is Call-heavy / Bullish against Puts.")

    # Kill-Price & 6-State Verdict + 0-100 Health Score
    short_dte = (parsed["dte"] <= 1) if parsed else True
    health = 100

    if side == "CALL":
        anchors = [x for x in [session_vwap, or15l, last_swing_low, gex.get("put_wall")] if x is not None and x <= spot + atr5]
        anchor = max([x for x in anchors if x <= last_close], default=session_vwap)
        kill_price = round(anchor * 0.999, 2)
        break_kill = check_level_break(anchor, "DOWN", df5, df15, is_short_dte=short_dte)
        vwap_break = check_level_break(session_vwap, "DOWN", df5, df15, is_short_dte=short_dte)

        if last_close < session_vwap:
            health -= 25
        if ema21_5m and last_close < ema21_5m:
            health -= 15
        if flow_disagrees:
            health -= 15
        if abs(dist_vwap_atr) > 1.5:
            health -= 15
        if lunch_lull:
            health -= 10
        if contract_audit and contract_audit["lottery_otm_flag"]:
            health -= 20
        if contract_audit and contract_audit["wide_spread_flag"]:
            health -= 15

        if is_suspended:
            verdict, why, flips = "Unknown", "Halted/suspended — wait for resumption.", "2 closed 5m bars post-halt."
            health = 0
        elif break_kill["confirmed"] or last_close < kill_price:
            verdict = "Invalidated"
            why = f"Closed below Kill-Price ${kill_price:.2f} (structure broken)."
            flips = f"Reclaim 2 closed 5m bars above ${anchor:.2f} on volume."
            health = 0
        elif vwap_break["confirmed"] or (last_close < session_vwap and flow_disagrees):
            verdict = "Warning"
            why = f"Below VWAP (${session_vwap:.2f}) with bearish flow/pressure; nearing Kill ${kill_price:.2f}."
            flips = f"Cut below ${kill_price:.2f}; safe back above VWAP ${session_vwap:.2f}."
        elif squeeze_on:
            verdict = "Consolidating"
            why = f"Squeeze coiling near VWAP (${session_vwap:.2f}); waiting on expansion."
            flips = f"Breakout above ${or15h or round(spot + atr5, 2):.2f} -> Intact; below ${kill_price:.2f} -> Cut."
        elif last_close >= session_vwap and (ema21_5m is None or last_close >= ema21_5m):
            if rvol_5m < 1.0 and last_closed_5m is not None and float(last_closed_5m["close"]) < float(last_closed_5m["open"]):
                verdict = "Pullback-normal"
                why = f"Quiet pullback (RVOL {rvol_5m}x) holding above VWAP (${session_vwap:.2f})."
                flips = f"Lose VWAP ${session_vwap:.2f} -> Warning; push higher -> Intact."
            else:
                verdict = "Intact"
                why = f"Holding above {vwap_slope.lower()} VWAP (${session_vwap:.2f}); MTF {mtf_summary}, {rs_label}."
                flips = f"Lose VWAP ${session_vwap:.2f} -> Warning; below ${kill_price:.2f} -> Cut."
        else:
            verdict = "Pullback-normal"
            why = f"Testing support above Kill ${kill_price:.2f}; no breakdown yet."
            flips = f"Break below ${kill_price:.2f} -> Cut; reclaim VWAP ${session_vwap:.2f} -> Intact."
    else:
        anchors = [x for x in [session_vwap, or15h, last_swing_high, gex.get("call_wall")] if x is not None and x >= spot - atr5]
        anchor = min([x for x in anchors if x >= last_close], default=session_vwap)
        kill_price = round(anchor * 1.001, 2)
        break_kill = check_level_break(anchor, "UP", df5, df15, is_short_dte=short_dte)
        vwap_break = check_level_break(session_vwap, "UP", df5, df15, is_short_dte=short_dte)

        if last_close > session_vwap:
            health -= 25
        if ema21_5m and last_close > ema21_5m:
            health -= 15
        if flow_disagrees:
            health -= 15
        if news.get("fresh_bullish_catalyst"):
            health -= 25
        if lunch_lull:
            health -= 10

        if is_suspended:
            verdict, why, flips, health = "Unknown", "Halted/suspended.", "Resumption.", 0
        elif break_kill["confirmed"] or last_close > kill_price:
            verdict, why, flips, health = "Invalidated", f"Closed above bearish Kill ${kill_price:.2f}.", f"Fail back below ${anchor:.2f}.", 0
        elif vwap_break["confirmed"] or news.get("fresh_bullish_catalyst"):
            verdict = "Warning"
            why = f"Reclaimed VWAP (${session_vwap:.2f}) or fresh bullish catalyst active."
            flips = f"Cut above ${kill_price:.2f}; reject back below VWAP ${session_vwap:.2f} -> Intact."
        elif squeeze_on:
            verdict = "Consolidating"
            why = f"Squeeze coiling below VWAP (${session_vwap:.2f})."
            flips = f"Break below ${or15l or round(spot - atr5, 2):.2f} -> Intact; above ${kill_price:.2f} -> Cut."
        elif last_close <= session_vwap and (ema21_5m is None or last_close <= ema21_5m):
            verdict = "Intact"
            why = f"Trending below {vwap_slope.lower()} VWAP (${session_vwap:.2f}); MTF {mtf_summary}."
            flips = f"Reclaim VWAP ${session_vwap:.2f} -> Warning; above ${kill_price:.2f} -> Cut."
        else:
            verdict = "Pullback-normal"
            why = f"Bounce staying below Kill ${kill_price:.2f}."
            flips = f"Break above ${kill_price:.2f} -> Cut; drop below VWAP ${session_vwap:.2f} -> Intact."

    health = max(0, min(100, health))

    squeeze_info = compute_squeeze_details(df5, atr5)
    move_action = classify_move_action(
        last_close=last_close,
        session_vwap=session_vwap,
        ema21_5m=ema21_5m,
        rvol_5m=rvol_5m,
        last_closed_5m=last_closed_5m,
        kill_price=kill_price,
        squeeze_info=squeeze_info,
        gex=gex,
        side=side,
    )
    robinhood_guidance = compute_robinhood_execution_guidance(parsed, spot, gex, contract_audit)

    levels: List[Dict[str, Any]] = []
    def add_lvl(tier: int, name: str, price: Optional[float], color: str, style: str = "dashed"):
        if price is not None:
            levels.append({"tier": tier, "name": name, "price": round(float(price), 2), "color": color, "style": style})

    add_lvl(0, "KILL-PRICE", kill_price, "#ef4444", "solid")
    add_lvl(1, "Session VWAP", session_vwap, "#22d3ee", "solid")
    add_lvl(1, "VWAP +1σ", vwap_upper_1s, "#0891b2", "dotted")
    add_lvl(1, "VWAP -1σ", vwap_lower_1s, "#0891b2", "dotted")
    add_lvl(1, "GEX Call Wall", gex.get("call_wall"), "#10b981", "dashed")
    add_lvl(1, "GEX Put Wall", gex.get("put_wall"), "#f43f5e", "dashed")
    add_lvl(1, "GEX Gamma Flip", gex.get("gamma_flip"), "#f59e0b", "dotted")
    add_lvl(2, "PDH", pdh, "#94a3b8", "dashed")
    add_lvl(2, "PDL", pdl, "#94a3b8", "dashed")
    add_lvl(2, "PDC", pdc, "#64748b", "dotted")
    add_lvl(2, "PMH", pmh, "#a78bfa", "dashed")
    add_lvl(2, "PML", pml, "#a78bfa", "dashed")
    add_lvl(2, "OR15H" + ("" if or15_complete else " (forming)"), or15h, "#38bdf8", "dotted")
    add_lvl(2, "OR15L" + ("" if or15_complete else " (forming)"), or15l, "#38bdf8", "dotted")
    if or30_complete:
        add_lvl(2, "OR30H", or30h, "#0ea5e9", "dotted")
        add_lvl(2, "OR30L", or30l, "#0ea5e9", "dotted")
    add_lvl(2, "50 DMA", sma50, "#fbbf24", "dotted")
    add_lvl(2, "200 DMA", sma200, "#fb923c", "dotted")
    add_lvl(3, "VP POC", vp.get("poc"), "#e879f9", "dotted")
    add_lvl(3, "VP VAH", vp.get("vah"), "#c084fc", "dotted")
    add_lvl(3, "VP VAL", vp.get("val"), "#c084fc", "dotted")
    for idx_z, z in enumerate(sr_above, 1):
        add_lvl(3, f"R{idx_z} ({z['touches']}x)", z["price"], "#fb7185", "dotted")
    for idx_z, z in enumerate(sr_below, 1):
        add_lvl(3, f"S{idx_z} ({z['touches']}x)", z["price"], "#34d399", "dotted")
    add_lvl(4, "Max Pain (Info)", gex.get("max_pain_tier4"), "#475569", "dotted")

    result: Dict[str, Any] = {
        "symbol": symbol,
        "ticker": t_clean,
        "timestamp_mst": now_mst.strftime("%Y-%m-%d %H:%M:%S MST"),
        "timestamp_et": now_et.strftime("%Y-%m-%d %H:%M:%S ET"),
        "spot": round(spot, 2),
        "day_change_pct": day_chg_pct,
        "rs_vs_spy": rs_vs_spy,
        "rs_label": rs_label,
        "bid": round(bid, 2),
        "ask": round(ask, 2),
        "news": news,
        "unusual_whales": uw,
        "last_closed_5m": {
            "time_et": str(last_closed_5m["time"]) if last_closed_5m is not None else None,
            "close": round(last_close, 2),
            "volume": int(last_vol_5m),
        },
        "forming_5m": forming_5m,
        "bias_evaluated": side,
        "health_score": health,
        "move_action": move_action,
        "squeeze_info": squeeze_info,
        "robinhood_execution": robinhood_guidance,
        "verdict_deterministic": {
            "state": verdict,
            "kill_price": kill_price,
            "why": why,
            "what_flips_it": flips,
        },
        "tier1": {
            "session_vwap": session_vwap,
            "vwap_slope": vwap_slope,
            "vwap_upper_1s": vwap_upper_1s,
            "vwap_lower_1s": vwap_lower_1s,
            "vwap_upper_2s": vwap_upper_2s,
            "vwap_lower_2s": vwap_lower_2s,
            "dist_from_vwap_atr5": dist_vwap_atr,
            "gex_call_wall": gex.get("call_wall"),
            "gex_put_wall": gex.get("put_wall"),
            "gex_gamma_flip": gex.get("gamma_flip"),
            "gex_regime": gex.get("gex_regime"),
            "net_gex_total_m": gex.get("net_gex_total_m"),
        },
        "tier2": {
            "pdh": pdh, "pdl": pdl, "pdc": pdc, "pmh": pmh, "pml": pml,
            "or15h": or15h, "or15l": or15l, "or15_complete": or15_complete,
            "or30h": or30h, "or30l": or30l, "or30_complete": or30_complete,
            "sma50": sma50, "sma200": sma200,
        },
        "tier3": {
            "vp_poc": vp.get("poc"), "vp_vah": vp.get("vah"), "vp_val": vp.get("val"),
            "vp_acceptance": vp_acceptance, "sr_above": sr_above, "sr_below": sr_below,
        },
        "indicators": {
            "ema9_5m": ema9_5m, "ema21_5m": ema21_5m, "ema21_15m": ema21_15m,
            "rsi5": rsi5, "rsi15": rsi15, "mtf_alignment": mtf_summary,
            "atr5": atr5, "atr15": atr15, "rvol_5m": rvol_5m,
            "squeeze_on": squeeze_on, "structure_5m": structure,
            "liquidity_sweep": sweep_alert,
            "last_swing_high": last_swing_high, "last_swing_low": last_swing_low,
        },
        "options_gex": gex,
        "contract_audit": contract_audit,
        "guardrail_warnings": warnings,
        "data_quality": {
            "vwap_source": vwap_source,
            "quote_issues": quote_quality_issues,
            "calendar_tz": "America/New_York",
            "display_tz": "America/Phoenix",
        },
        "levels": levels,
    }

    if include_candles:
        tail5 = df5.tail(180).copy().reset_index(drop=True)
        e9_all = compute_ema(df5["close"], 9).tail(180).values
        e21_all = compute_ema(df5["close"], 21).tail(180).values
        vma_all = df5["volume"].rolling(20, min_periods=1).mean().tail(180).values
        vwap_vals = np.full(len(tail5), np.nan)
        for _, grp in tail5.groupby(tail5["time"].str.slice(0, 10)):
            rth = grp[grp["time"].str.slice(11, 16) >= "09:35"]
            if not rth.empty:
                tp = (rth["high"] + rth["low"] + rth["close"]) / 3.0
                vwap_vals[rth.index] = ((tp * rth["volume"]).cumsum() / rth["volume"].cumsum().replace(0, np.nan)).values

        candles, ema9_pts, ema21_pts, vwap_pts, vol_pts = [], [], [], [], []
        for idx_r, row in tail5.iterrows():
            t_disp = market_calendar.utc_to_phoenix_chart_ts(float(row["timestamp"]))
            is_up = float(row["close"]) >= float(row["open"])
            vol_expand = float(row["volume"]) > float(vma_all[idx_r])
            candles.append({"time": t_disp, "open": round(float(row["open"]), 2), "high": round(float(row["high"]), 2), "low": round(float(row["low"]), 2), "close": round(float(row["close"]), 2)})
            ema9_pts.append({"time": t_disp, "value": round(float(e9_all[idx_r]), 2)})
            ema21_pts.append({"time": t_disp, "value": round(float(e21_all[idx_r]), 2)})
            if not math.isnan(vwap_vals[idx_r]):
                vwap_pts.append({"time": t_disp, "value": round(float(vwap_vals[idx_r]), 2)})
            vol_pts.append({"time": t_disp, "value": int(row["volume"]), "color": "rgba(16,185,129,0.85)" if (is_up and vol_expand) else "rgba(16,185,129,0.35)" if is_up else "rgba(244,63,94,0.85)" if vol_expand else "rgba(244,63,94,0.35)"})
        if forming_5m:
            t_disp = market_calendar.utc_to_phoenix_chart_ts(float(forming_5m["timestamp"]))
            if not candles or candles[-1]["time"] < t_disp:
                candles.append({"time": t_disp, "open": round(forming_5m["open"], 2), "high": round(forming_5m["high"], 2), "low": round(forming_5m["low"], 2), "close": round(forming_5m["close"], 2)})
        result["chart"] = {"candles_5m": candles, "ema9": ema9_pts, "ema21": ema21_pts, "vwap": vwap_pts, "volume": vol_pts}

    return result

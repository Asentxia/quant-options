from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Dict, List, Optional
import pandas as pd
import numpy as np

import market_calendar


def compute_squeeze_details(df5: pd.DataFrame, atr5: float) -> Dict[str, Any]:
    """Calculate Bollinger Bands (20, 2.0) vs Keltner Channels (20, 1.5) squeeze metrics on closed 5m bars."""
    if len(df5) < 20 or atr5 <= 0:
        return {"is_active": False, "upper": None, "lower": None, "bars": 0}

    close = df5["close"]
    sma20 = close.rolling(20).mean().iloc[-1]
    std20 = close.rolling(20).std().iloc[-1]
    bb_u, bb_l = sma20 + 2.0 * std20, sma20 - 2.0 * std20

    kc_mid = close.ewm(span=20, adjust=False).mean().iloc[-1]
    kc_u, kc_l = kc_mid + 1.5 * atr5, kc_mid - 1.5 * atr5

    is_squeeze = bool(bb_u < kc_u and bb_l > kc_l)

    # Count consecutive bars in squeeze
    bars_in_squeeze = 0
    if is_squeeze:
        for i in range(1, min(30, len(df5))):
            c_win = close.iloc[:-i]
            if len(c_win) < 20:
                break
            s = c_win.rolling(20).mean().iloc[-1]
            st = c_win.rolling(20).std().iloc[-1]
            b_u, b_l = s + 2.0 * st, s - 2.0 * st
            k_mid = c_win.ewm(span=20, adjust=False).mean().iloc[-1]
            k_u, k_l = k_mid + 1.5 * atr5, k_mid - 1.5 * atr5
            if b_u < k_u and b_l > k_l:
                bars_in_squeeze += 1
            else:
                break

    return {
        "is_active": is_squeeze,
        "upper": round(float(bb_u), 2) if is_squeeze else None,
        "lower": round(float(bb_l), 2) if is_squeeze else None,
        "bars": bars_in_squeeze + (1 if is_squeeze else 0),
    }


def classify_move_action(
    last_close: float,
    session_vwap: float,
    ema21_5m: Optional[float],
    rvol_5m: float,
    last_closed_5m: Optional[Dict[str, Any]],
    kill_price: float,
    squeeze_info: Dict[str, Any],
    gex: Dict[str, Any],
    side: str = "CALL",
) -> Dict[str, Any]:
    """Causal classification of move type into 5 distinct operational modes."""
    has_bar = last_closed_5m is not None and (not isinstance(last_closed_5m, pd.Series) or not last_closed_5m.empty)
    is_red = has_bar and float(last_closed_5m["close"]) < float(last_closed_5m["open"])
    is_green = has_bar and float(last_closed_5m["close"]) >= float(last_closed_5m["open"])

    # 1. Check Kill-Price Breach (Distribution / Breakdown)
    if side == "CALL" and last_close < kill_price:
        return {
            "move_tag": "REAL_DISTRIBUTION",
            "badge_text": "DISTRIBUTION / THESIS DEAD",
            "badge_color": "#ef4444",
            "badge_bg": "rgba(239, 68, 68, 0.18)",
            "description": f"Closed price (${last_close:.2f}) broke below Kill-Price (${kill_price:.2f}) with structural breakdown.",
            "action": "EXIT POSITION IMMEDIATELY",
        }
    if side == "PUT" and last_close > kill_price:
        return {
            "move_tag": "REAL_DISTRIBUTION",
            "badge_text": "DISTRIBUTION / THESIS DEAD",
            "badge_color": "#ef4444",
            "badge_bg": "rgba(239, 68, 68, 0.18)",
            "description": f"Closed price (${last_close:.2f}) broke above bearish Kill-Price (${kill_price:.2f}).",
            "action": "EXIT POSITION IMMEDIATELY",
        }

    # 2. Check Consolidation / Volatility Squeeze
    if squeeze_info.get("is_active"):
        return {
            "move_tag": "CONSOLIDATION_SQUEEZE",
            "badge_text": "COIL SQUEEZE ACTIVE",
            "badge_color": "#f59e0b",
            "badge_bg": "rgba(245, 158, 11, 0.18)",
            "description": f"BB contracted inside KC for {squeeze_info.get('bars', 1)} bars near VWAP (${session_vwap:.2f}). Energy coiling.",
            "action": "AWAIT DIRECTIONAL BREAKOUT (DO NOT OVER-TRADE)",
        }

    # 3. Check Healthy Pullback
    if side == "CALL":
        if last_close >= session_vwap and (ema21_5m is None or last_close >= ema21_5m) and is_red and rvol_5m < 1.0:
            return {
                "move_tag": "HEALTHY_PULLBACK",
                "badge_text": "HEALTHY PULLBACK (NORMAL SELLING)",
                "badge_color": "#10b981",
                "badge_bg": "rgba(16, 185, 129, 0.18)",
                "description": f"Low relative volume ({rvol_5m:.2f}x) red candle holding above Session VWAP (${session_vwap:.2f}) and 21 EMA. Orderly retracement.",
                "action": "HOLD POSITION — DO NOT PANIC-SELL DIP",
            }
    else:
        if last_close <= session_vwap and (ema21_5m is None or last_close <= ema21_5m) and is_green and rvol_5m < 1.0:
            return {
                "move_tag": "HEALTHY_PULLBACK",
                "badge_text": "HEALTHY PULLBACK (NORMAL BOUNCE)",
                "badge_color": "#10b981",
                "badge_bg": "rgba(16, 185, 129, 0.18)",
                "description": f"Low relative volume ({rvol_5m:.2f}x) green bounce staying below Session VWAP (${session_vwap:.2f}) and 21 EMA. Resistance holding.",
                "action": "HOLD SHORT — DO NOT PANIC-COVER",
            }

    # 4. Check Volume Breakout / Trend Expansion
    if rvol_5m >= 1.5:
        if (side == "CALL" and is_green and last_close > session_vwap) or (side == "PUT" and is_red and last_close < session_vwap):
            return {
                "move_tag": "REAL_BREAKOUT",
                "badge_text": "HIGH-VOLUME EXPANSION",
                "badge_color": "#22d3ee",
                "badge_bg": "rgba(34, 211, 238, 0.18)",
                "description": f"Expanding volume ({rvol_5m:.2f}x) confirming directional impulse in alignment with trend.",
                "action": "TRAIL STOP TO BREAKEVEN / SCALE PARTIAL AT TARGET 1",
            }

    # 5. Default Trending / Range Development
    return {
        "move_tag": "TRENDING_ORDERLY",
        "badge_text": "ORDERLY TREND CONTINUATION",
        "badge_color": "#a78bfa",
        "badge_bg": "rgba(167, 139, 250, 0.18)",
        "description": f"Price (${last_close:.2f}) is trading on the valid side of Session VWAP (${session_vwap:.2f}).",
        "action": "MAINTAIN POSITION RULES AND TRAIL STOP",
    }


def compute_thesis_health_score(
    last_close: float,
    session_vwap: float,
    kill_price: float,
    rvol_5m: float,
    gex: Dict[str, Any],
    side: str,
    now_mst_hour: int,
    now_mst_minute: int,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Calculate deterministic 100 -> 0 points Factor-Deduction Thesis Health Index."""
    score = 100
    deductions: List[Dict[str, Any]] = []

    def deduct(points: int, reason: str):
        nonlocal score
        score = max(0, score - points)
        deductions.append({"points": points, "reason": reason})

    # Rule 1: VWAP breach
    if side == "CALL" and last_close < session_vwap:
        deduct(20, f"Closed below Session VWAP (${session_vwap:.2f})")
    elif side == "PUT" and last_close > session_vwap:
        deduct(20, f"Closed above Session VWAP (${session_vwap:.2f})")

    # Rule 2: GEX regime opposition (trading below gamma flip for calls)
    flip = gex.get("gamma_flip")
    if flip:
        if side == "CALL" and last_close < flip:
            deduct(15, f"Below Zero-Gamma Flip (${flip:.2f}) into Negative Gamma")
        elif side == "PUT" and last_close > flip:
            deduct(15, f"Above Zero-Gamma Flip (${flip:.2f}) into Positive Gamma")

    # Rule 3: Flow opposition
    flow_bias = gex.get("flow_bias", "Neutral")
    if side == "CALL" and "Put-Heavy" in flow_bias:
        deduct(20, "Institutional flow is Put-Heavy (opposing long call)")
    elif side == "PUT" and "Call-Heavy" in flow_bias:
        deduct(20, "Institutional flow is Call-Heavy (opposing put)")

    # Rule 4: Theta decay lunch lull or late afternoon (America/New_York anchored when now_utc supplied)
    if now_utc is not None:
        lunch_active, lunch_label = market_calendar.is_lunch_lull_et(now_utc)
        pin_active, pin_label = market_calendar.is_expiry_pin_window(now_utc)
        if lunch_active:
            deduct(10, f"0DTE Lunch Lull Window ({lunch_label}): Elevated theta bleed")
        elif pin_active:
            deduct(15, f"Late session theta cliff ({pin_label})")
    else:
        hm = now_mst_hour * 60 + now_mst_minute
        if 9 * 60 + 30 <= hm <= 11 * 60 + 30:
            deduct(10, "0DTE Lunch Lull Window (legacy MST fallback): Elevated theta bleed")
        elif hm >= 13 * 60:
            deduct(15, "Late session theta cliff (legacy MST fallback)")

    # Rule 5: Nearing Kill-Price (< 0.2% buffer)
    dist_kill_pct = abs(last_close - kill_price) / last_close * 100.0
    if dist_kill_pct < 0.25:
        deduct(25, f"Approaching Kill-Price (${kill_price:.2f}, only {dist_kill_pct:.2f}% buffer left)")

    # Categorical Health State
    if score >= 85:
        status = "Intact (Prime Setup)"
        status_color = "#10b981"
    elif score >= 70:
        status = "Pullback-Normal (Healthy Retracement)"
        status_color = "#34d399"
    elif score >= 50:
        status = "Consolidating (Theta Burn Risk)"
        status_color = "#f59e0b"
    elif score >= 30:
        status = "Warning (Tighten Trailing Stop)"
        status_color = "#f97316"
    else:
        status = "Invalidated / Threat (Exit Recommended)"
        status_color = "#ef4444"

    return {
        "score": score,
        "max_score": 100,
        "status": status,
        "status_color": status_color,
        "deductions": deductions,
    }


def compute_robinhood_execution_guidance(
    parsed: Optional[Dict[str, Any]],
    spot: float,
    gex: Dict[str, Any],
    contract_audit: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Generate exact step-by-step limit order walking instructions for Robinhood."""
    if not parsed or not contract_audit or not contract_audit.get("quote"):
        return {
            "available": False,
            "advisory_only": True,
            "execution_authority": "human_only",
            "message": "Enter strike/side (e.g., '731C 0DTE') in Contract box for manual liquidity reference."
        }

    q = contract_audit["quote"]
    bid = q.get("bid", 0.0)
    ask = q.get("ask", 0.0)
    mid = q.get("mid", 0.0)
    spread_pct = q.get("spread_pct", 0.0)

    step1_limit = round(mid, 2)
    step2_limit = round(mid + 0.01, 2)
    max_slippage = round(mid * 1.015, 2)  # 1.5% max spread drag

    return {
        "available": True,
        "advisory_only": True,
        "execution_authority": "human_only",
        "contract": f"{parsed['strike']}{parsed['side'][0]} ({parsed['dte']} DTE)",
        "bid": round(bid, 2),
        "ask": round(ask, 2),
        "mid": round(mid, 2),
        "spread_pct": spread_pct,
        "step1": f"Submit initial Limit Order @ ${step1_limit:.2f} (Natural Mid-Price). Wait 5 seconds.",
        "step2": f"If unfilled, walk Limit Order to ${step2_limit:.2f} (+1 cent). Wait 5 seconds.",
        "max_ceiling": f"${max_slippage:.2f} (1.5% max slippage ceiling). If still unfilled, CANCEL & WALK AWAY.",
        "is_wide_spread": spread_pct > 5.0 or (mid < 2.0 and (ask - bid) > 0.10),
    }


def compute_situational_navigation(
    spot: float,
    session_vwap: float,
    kill_price: float,
    squeeze_info: Dict[str, Any],
    gex: Dict[str, Any],
    sr_above: List[Dict[str, Any]],
    sr_below: List[Dict[str, Any]],
    or15h: Optional[float],
    or15l: Optional[float],
    side: str = "CALL",
) -> Dict[str, Any]:
    """Computes exact visual navigation rules: What must hold/bounce above, what must pass, and danger stop."""
    is_call = (side == "CALL")

    # 1. Floor to Hold / Bounce Above
    if is_call:
        floor_candidates = [session_vwap]
        if sr_below:
            floor_candidates.append(sr_below[0]["price"])
        if squeeze_info.get("is_active") and squeeze_info.get("lower"):
            floor_candidates.append(squeeze_info["lower"])
        if gex.get("put_wall") and gex["put_wall"] <= spot:
            floor_candidates.append(gex["put_wall"])
        hold_px = max([x for x in floor_candidates if x <= spot], default=session_vwap)
        must_hold_desc = f"Above ${hold_px:.2f} (Session VWAP / S1 Floor). Dips holding here are healthy."
    else:
        ceiling_candidates = [session_vwap]
        if sr_above:
            ceiling_candidates.append(sr_above[0]["price"])
        if squeeze_info.get("is_active") and squeeze_info.get("upper"):
            ceiling_candidates.append(squeeze_info["upper"])
        hold_px = min([x for x in ceiling_candidates if x >= spot], default=session_vwap)
        must_hold_desc = f"Below ${hold_px:.2f} (Session VWAP / R1 Ceiling). Rallies staying here are short bounces."

    # 2. Ceiling to Pass / Break Out
    pass_candidates = []
    if is_call:
        if squeeze_info.get("is_active") and squeeze_info.get("upper"):
            pass_candidates.append((squeeze_info["upper"], "Squeeze Box Ceiling"))
        if or15h and or15h > spot:
            pass_candidates.append((or15h, "OR15 High"))
        if sr_above:
            pass_candidates.append((sr_above[0]["price"], f"R1 Resistance ({sr_above[0]['touches']}x)"))
        if gex.get("call_wall") and gex["call_wall"] > spot:
            pass_candidates.append((gex["call_wall"], "GEX Call Wall Target"))
        pass_px, pass_name = min(pass_candidates, key=lambda x: x[0]) if pass_candidates else (round(spot * 1.01, 2), "Target Ceiling")
        must_pass_desc = f"Must close 15m bar above ${pass_px:.2f} ({pass_name}) on volume to trigger expansion."
    else:
        if squeeze_info.get("is_active") and squeeze_info.get("lower"):
            pass_candidates.append((squeeze_info["lower"], "Squeeze Box Floor"))
        if or15l and or15l < spot:
            pass_candidates.append((or15l, "OR15 Low"))
        if sr_below:
            pass_candidates.append((sr_below[0]["price"], f"S1 Support ({sr_below[0]['touches']}x)"))
        if gex.get("put_wall") and gex["put_wall"] < spot:
            pass_candidates.append((gex["put_wall"], "GEX Put Wall Target"))
        pass_px, pass_name = max(pass_candidates, key=lambda x: x[0]) if pass_candidates else (round(spot * 0.99, 2), "Breakdown Floor")
        must_pass_desc = f"Must close 15m bar below ${pass_px:.2f} ({pass_name}) on volume to trigger continuation."

    danger_desc = f"Confirmed close beyond ${kill_price:.2f} immediately cuts position. Zero rationalization."

    range_box = {
        "is_active": squeeze_info.get("is_active", False),
        "upper": squeeze_info.get("upper"),
        "lower": squeeze_info.get("lower"),
        "label": f"SQUEEZE RANGE ({squeeze_info.get('bars', 1)} bars)" if squeeze_info.get("is_active") else "NO COIL SQUEEZE",
        "must_pass": pass_px,
        "must_hold": hold_px,
    }

    return {
        "must_hold": {"price": round(hold_px, 2), "text": must_hold_desc},
        "must_pass": {"price": round(pass_px, 2), "name": pass_name, "text": must_pass_desc},
        "danger_stop": {"price": round(kill_price, 2), "text": danger_desc},
        "range_box": range_box,
    }

from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from zoneinfo import ZoneInfo

from ai_router import get_smart_verdict
from broker_snaptrade import get_positions_file_path
from engine import analyze_ticker
import market_calendar
from notifier import send_alert
from risk_memory import (
    calculate_position_size,
    check_tilt_guardrails,
    log_decision,
    record_alert,
    was_alert_sent_recently,
)
from uw_client import fetch_market_flow_candidates

APP_DIR = Path(__file__).resolve().parent
POS_FILE = get_positions_file_path()
WATCH_FILE = APP_DIR / "watchlist.json"
TZ_MST = ZoneInfo("America/Phoenix")


def run_bodyguard(send_push: bool = True) -> List[Dict[str, Any]]:
    """Mode B: Protects active positions in positions.json — alerts ONLY on Warning, Invalidated (Kill-Price), or Trim Zone."""
    if not POS_FILE.exists():
        return []
    positions = json.loads(POS_FILE.read_text(encoding="utf-8"))
    alerts_fired: List[Dict[str, Any]] = []

    def _fetch_pos(item: Dict[str, Any]):
        ticker = item["ticker"].upper()
        contract = item.get("contract", "")
        try:
            return item, analyze_ticker(ticker, contract_spec=contract, include_candles=False, include_news=True, include_uw=True), None
        except Exception as e:
            return item, None, str(e)

    with ThreadPoolExecutor(max_workers=4) as pool:
        scanned = list(pool.map(_fetch_pos, positions))

    for item, snap, err in scanned:
        ticker = item["ticker"].upper()
        contract = item.get("contract", "")
        qty = item.get("qty", 1)
        if err or not snap:
            print(f"[Bodyguard ERR] {ticker} {contract}: {err}")
            continue

        v = get_smart_verdict(snap, allow_llm=False)  # Fast deterministic for 5m bodyguard loop
        state = v["state"]
        kill = v["kill_price"]
        health = snap["health_score"]
        spot = snap["spot"]
        vwap = snap["tier1"]["session_vwap"]
        u2 = snap["tier1"].get("vwap_upper_2s")
        cw = snap["tier1"].get("gex_call_wall")
        ca = snap.get("contract_audit") or {}
        q = ca.get("quote") or {}

        log_decision("bodyguard", ticker, contract, spot, vwap, state, health, kill, v["why"], snap["guardrail_warnings"])

        trigger_reason = None
        priority = "high"
        tags = "warning"

        if state == "Invalidated":
            trigger_reason = f"KILL-PRICE HIT (${kill:.2f}) - CUT NOW"
            priority = "urgent"
            tags = "rotating_light"
        elif state == "Warning":
            trigger_reason = f"WARNING (Health {health}/100) - Watch Kill ${kill:.2f}"
            priority = "high"
            tags = "warning"
        elif (u2 and spot >= u2) or (cw and spot >= cw * 0.997 and snap["bias_evaluated"] == "CALL"):
            trigger_reason = f"TRIM / TAKE PROFIT ZONE (Stretched near +2SD ${u2} / Call Wall ${cw})"
            priority = "default"
            tags = "moneybag"

        if trigger_reason:
            key = f"BG:{ticker}:{contract}:{state}:{trigger_reason[:12]}"
            if not was_alert_sent_recently(key, cooldown_minutes=20):
                opt_txt = f"Option Mid ${q['mid']:.2f} (Limit Walk ${q['rh_limit_start']:.2f})" if q else ""
                body = (
                    f"{ticker} {contract} (x{qty}) | Now ${spot:.2f} | Kill ${kill:.2f}\n"
                    f"Why: {v['why']}\n"
                    f"Flip: {v['what_flips_it']}\n"
                    f"{opt_txt}"
                ).strip()
                if send_push:
                    ch = send_alert(f"[BODYGUARD] {ticker} - {trigger_reason}", body, priority=priority, tags=tags)
                    record_alert(key, ",".join(ch) or "console", body)
                else:
                    print(f"\n[DRY-RUN BODYGUARD] {ticker} - {trigger_reason}\n{body}")
                alerts_fired.append({"ticker": ticker, "contract": contract, "reason": trigger_reason, "state": state, "spot": spot, "kill": kill})
    return alerts_fired


def run_hunter(send_push: bool = True, max_scan: int = 10) -> List[Dict[str, Any]]:
    """
    Mode A: 4-Gate A+ Setup Scanner (Zero Spam).
    Combines watchlist.json + hottest Unusual Whales live opening sweeps.
    Blocks all new alerts if tilt/drawdown/overtrading guardrail is tripped.
    """
    tilt = check_tilt_guardrails()
    if not tilt["trading_allowed"]:
        print("[Hunter BLOCKED by Risk Guardrail]", " | ".join(tilt["blocks"]))
        return []

    watchlist = json.loads(WATCH_FILE.read_text(encoding="utf-8")) if WATCH_FILE.exists() else ["SPY", "QQQ", "NVDA"]
    uw_hot = fetch_market_flow_candidates(limit=5)
    candidates: List[str] = []
    for c in [x["ticker"] for x in uw_hot] + watchlist:
        if c not in candidates:
            candidates.append(c)
    candidates = candidates[:max_scan]

    setups: List[Dict[str, Any]] = []
    def _fetch_cand(tk: str):
        try:
            return tk, analyze_ticker(tk, contract_spec=None, include_candles=False, include_news=True, include_uw=True)
        except Exception:
            return tk, None

    with ThreadPoolExecutor(max_workers=4) as pool:
        cand_snaps = list(pool.map(_fetch_cand, candidates))

    for ticker, snap in cand_snaps:
        if not snap:
            continue

        news = snap["news"]
        t1 = snap["tier1"]
        ind = snap["indicators"]
        uw = snap.get("unusual_whales") or {}
        spot = snap["spot"]
        vwap = t1["session_vwap"]
        bias = snap["bias_evaluated"]  # CALL if above VWAP else PUT

        # GATE 1: News & Macro Clear
        if news.get("halt_flag") or news.get("macro_window"):
            continue
        if bias == "PUT" and news.get("fresh_bullish_catalyst"):
            continue

        # GATE 2: Price, Structure, RVOL & Not Chasing
        if snap["health_score"] < 75:
            continue
        if abs(t1["dist_from_vwap_atr5"]) > 1.35:
            continue  # Never alert chased entries
        if ind["rvol_5m"] < 1.1:
            continue
        if bias == "CALL" and ("Bearish" in ind["structure_5m"] or t1["vwap_slope"] == "Falling"):
            continue
        if bias == "PUT" and ("Bullish" in ind["structure_5m"] or t1["vwap_slope"] == "Rising"):
            continue

        # GATE 3: GEX Room to Run (at least 0.5% before opposing wall)
        cw, pw = t1.get("gex_call_wall"), t1.get("gex_put_wall")
        if bias == "CALL" and cw and (cw - spot) / spot < 0.005:
            continue
        if bias == "PUT" and pw and (spot - pw) / spot < 0.005:
            continue

        # GATE 4: Unusual Whales Flow + Market Tide Confirm
        if not uw.get("available"):
            continue
        np_bias = (uw.get("net_premium") or {}).get("bias", "")
        tide_bias = (uw.get("market_tide") or {}).get("bias", "")
        wa = uw.get("whale_alerts") or {}
        if bias == "CALL":
            flow_ok = ("Bullish" in np_bias or wa.get("bull_prem_k", 0) > wa.get("bear_prem_k", 0) * 1.3) and ("Bearish" not in tide_bias)
        else:
            flow_ok = ("Bearish" in np_bias or wa.get("bear_prem_k", 0) > wa.get("bull_prem_k", 0) * 1.3) and ("Bullish" not in tide_bias)
        if not flow_ok:
            continue

        # Passed ALL 4 GATES! Build A+ Setup Card with deterministic sizing
        v = get_smart_verdict(snap, allow_llm=True)
        atm_s = snap["options_gex"].get("atm_strike") or round(spot)
        est_mid = (snap["options_gex"].get("implied_move") or (spot * 0.01)) / 2.0
        sizing = calculate_position_size(est_mid)
        key = f"HUNT:{ticker}:{bias}"
        if not was_alert_sent_recently(key, cooldown_minutes=45):
            direction_word = "CALLS" if bias == "CALL" else "PUTS"
            target_wall = cw if bias == "CALL" else pw
            body = (
                f"A+ {direction_word} SETUP | {ticker} @ ${spot:.2f} | Health {snap['health_score']}/100\n"
                f"Kill-Price: ${v['kill_price']:.2f} | Target Wall: ${target_wall}\n"
                f"Flow: {np_bias} | Tide: {tide_bias} | RVOL {ind['rvol_5m']}x | MTF {ind['mtf_alignment']}\n"
                f"Suggested ATM ~${atm_s}{bias[:1]} | Max Size: {sizing['recommended_contracts']}x (1.5% risk cap)\n"
                f"News: {news.get('summary', '')[:90]}"
            )
            log_decision("hunter_a_plus", ticker, f"{atm_s}{bias[:1]}", spot, vwap, v["state"], snap["health_score"], v["kill_price"], v["why"], snap["guardrail_warnings"])
            if send_push:
                ch = send_alert(f"[A+ {direction_word}] {ticker} @ ${spot:.2f}", body, priority="high", tags="dart")
                record_alert(key, ",".join(ch) or "console", body)
            else:
                print(f"\n[DRY-RUN HUNTER] A+ {direction_word} {ticker} @ ${spot:.2f}\n{body}")
            setups.append({"ticker": ticker, "bias": bias, "spot": spot, "kill": v["kill_price"], "health": snap["health_score"]})

    return setups


def sleep_until_next_closed_5m() -> None:
    now = time.time()
    # Wake up strictly 6 seconds after the next 5-minute close (:00:06, :05:06, :10:06...)
    next_slot = ((int(now) // 300) + 1) * 300 + 6
    wait = max(5.0, next_slot - now)
    print(f"[Daemon] Sleeping {int(wait)}s until next closed 5m candle...")
    time.sleep(wait)


def is_market_hours_mst(now_utc: datetime | None = None) -> bool:
    """Check US regular options trading hours in America/New_York (DST, holiday & early-close aware)."""
    return market_calendar.is_regular_market_hours(dt_utc=now_utc, grace_minutes_after_close=5)


def main() -> None:
    parser = argparse.ArgumentParser(description="Options Copilot 2-Mode Alert Daemon (Bodyguard + 4-Gate Hunter)")
    parser.add_argument("--once", action="store_true", help="Run one Bodyguard + Hunter scan and exit")
    parser.add_argument("--dry-run", action="store_true", help="Print alerts to console without sending phone push")
    parser.add_argument("--loop", action="store_true", help="Run continuously every closed 5m candle during market hours")
    args = parser.parse_args()

    send_push = not args.dry_run
    if args.once or not args.loop:
        print(f"=== Running Bodyguard + 4-Gate Hunter Pass ({datetime.now(TZ_MST).strftime('%H:%M:%S MST')}) ===")
        bg = run_bodyguard(send_push=send_push)
        ht = run_hunter(send_push=send_push)
        print(f"=== Pass Complete | Bodyguard Alerts: {len(bg)} | Hunter A+ Setups: {len(ht)} ===")
        return

    print("=== Alert Daemon Started (Wakes 6s after every closed 5m bar during NYSE America/New_York RTH) ===")
    while True:
        if is_market_hours_mst():
            run_bodyguard(send_push=send_push)
            run_hunter(send_push=send_push)
        else:
            print(f"[Daemon] Outside market hours ({datetime.now(TZ_MST).strftime('%H:%M MST')}).")
        sleep_until_next_closed_5m()


if __name__ == "__main__":
    main()

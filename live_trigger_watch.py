"""
Live Profit-Protection Bodyguard & A+ Unusual Whales Monster-Flow Radar:
1) PROFIT-PROTECTION BODYGUARD (every 15s, strictly CLOSED 5m & 15m bars only):
   - ANT 12/11 $124C:
       * Yellow Warning: 1 closed 5m < $121.86 (UW Gamma Flip)
       * RED HARD CUT:   2 consecutive closed 5m OR 1 closed 15m < $120.19
       * Green Breakout: 5m close > $124.20 | Trim Target: >= $125.90
   - SPOT 12/11 $635C:
       * Yellow Warning: 1 closed 5m < $635.00 (UW $635 Magnet + VWAP loss)
       * RED HARD CUT:   2 consecutive closed 5m OR 1 closed 15m < $632.65 (UW Gamma Flip)
       * Green Breakout: 5m close > $641.33 -> Intact | Trim Target: >= $647.50 ($650 Call Wall)
       * Microstructure flag: WIDE SPREAD (~22%) -> LIMIT ONLY at Mid!
2) A+ UNUSUAL WHALES MONSTER-FLOW RADAR (every 3 minutes):
   - ONLY alerts on fresh single-leg ASK-side opening sweeps/blocks >= $500K,
     Vol > OI (Vol >= 200), 2-30 DTE, no earnings within 5 days, AND confirmed by Moomoo VWAP.
Sends instant alerts via ntfy.sh + Windows desktop toast/beep. Auto-stops at 14:05 MST.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine
import broker_snaptrade
import market_calendar
import news_feed
import notifier
import uw_client

MST = ZoneInfo("America/Phoenix")
BASE = Path(__file__).resolve().parent
LOG_FILE = BASE / "trigger_watch.log"
STATE_FILE = BASE / "trigger_watch_state.json"

POLL_SECONDS = 15
WHALE_SCAN_EVERY_SEC = 180

def load_bodyguard_positions(path: Path | None = None) -> List[Dict[str, Any]]:
    """Load private local bodyguard positions from configured JSON file (never hardcoded in source)."""
    target = path
    if target is None:
        env_p = os.getenv("VIRTUOSO_BODYGUARD_POSITIONS_FILE", "").strip()
        target = Path(env_p) if env_p else broker_snaptrade.get_positions_file_path()
    if not target.exists():
        return []
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(raw, list):
        return []
    out: List[Dict[str, Any]] = []
    for row in raw:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("sym") or row.get("ticker") or "").upper().strip()
        if not sym:
            continue
        if row.get("kill_below") is None and row.get("kill_price") is None:
            continue
        kill_below = float(row.get("kill_below") if row.get("kill_below") is not None else row["kill_price"])
        warn_below = float(row.get("warn_below") if row.get("warn_below") is not None else kill_below * 1.005)
        breakout_above = float(row.get("breakout_above") if row.get("breakout_above") is not None else warn_below * 1.01)
        trim_above = float(row.get("trim_above") if row.get("trim_above") is not None else breakout_above * 1.02)
        out.append({
            "sym": sym,
            "moomoo_code": str(row.get("moomoo_code") or f"US.{sym}"),
            "contract": str(row.get("contract") or ""),
            "label": str(row.get("label") or f"{sym} {row.get('contract', '')}".strip()),
            "warn_below": warn_below,
            "kill_below": kill_below,
            "breakout_above": breakout_above,
            "trim_above": trim_above,
            "exec_note": str(row.get("exec_note") or "Manual reference only — verify NBBO spread before any human action."),
        })
    return out


BODYGUARD_POSITIONS: List[Dict[str, Any]] = []


def log(msg: str) -> None:
    ts = datetime.now(MST).strftime("%H:%M:%S MST")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_state() -> Dict[str, Any]:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"alerts": {}, "seen_whales": []}


def save_state(state: Dict[str, Any]) -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{STATE_FILE.name}.", suffix=".tmp", dir=str(STATE_FILE.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(state, indent=2) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, STATE_FILE)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
    except Exception:
        pass


def desktop_alert(title: str, body: str, urgent: bool = True) -> None:
    try:
        import winsound
        if urgent:
            for freq, dur in [(880, 180), (1175, 180), (1568, 280)]:
                winsound.Beep(freq, dur)
        else:
            winsound.Beep(880, 140)
    except Exception:
        pass

    # Pass untrusted alert strings via environment variables, never interpolated into PowerShell source
    safe_title = title.replace("\r", " ").replace("\n", " ")[:100]
    safe_body = body.replace("\r", " ").replace("\n", " | ")[:240]
    ps_cmd = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$n = New-Object System.Windows.Forms.NotifyIcon; "
        "$n.Icon = [System.Drawing.SystemIcons]::Information; "
        "$n.BalloonTipTitle = $env:VIRTUOSO_TOAST_TITLE; "
        "$n.BalloonTipText = $env:VIRTUOSO_TOAST_BODY; "
        "$n.Visible = $true; "
        "$n.ShowBalloonTip(8000); "
        "Start-Sleep -Seconds 9; $n.Dispose()"
    )
    ps_env = os.environ.copy()
    ps_env["VIRTUOSO_TOAST_TITLE"] = safe_title
    ps_env["VIRTUOSO_TOAST_BODY"] = safe_body
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
            env=ps_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


def fire_alert(title: str, body: str, priority: str = "urgent", tags: str = "rotating_light") -> None:
    log(f"ALERT [{priority.upper()}]: {title} | {body.replace(chr(10), ' ')}")
    sent = notifier.send_alert(title, body, priority=priority, tags=tags)
    desktop_alert(title, body, urgent=(priority in ("high", "urgent")))
    log(f"Delivered via: {sent} + Windows desktop")


def extract_closed_5m_and_15m(
    moomoo_code: str, today_str: str, last_closed_time_et: str
) -> Tuple[List[Tuple[str, float]], List[Tuple[str, float]]]:
    """
    Pulls strictly CLOSED 5m and 15m bars from Moomoo using exact MINUTE5/MINUTE15
    types and engine.split_closed_and_forming (zero lookahead).
    """
    now_utc = datetime.now(timezone.utc)
    now_ts = now_utc.timestamp()
    start_str = (now_utc - timedelta(days=3)).strftime("%Y-%m-%d")
    end_str = (now_utc + timedelta(days=1)).strftime("%Y-%m-%d")

    df5_raw = engine.fetch_klines(moomoo_code, "MINUTE5", start_str, end_str, max_pages=2)
    df15_raw = engine.fetch_klines(moomoo_code, "MINUTE15", start_str, end_str, max_pages=2)

    df5, _ = engine.split_closed_and_forming(df5_raw, now_ts)
    df15, _ = engine.split_closed_and_forming(df15_raw, now_ts)

    rows_5m: List[Tuple[str, float]] = [
        (str(r["time"]), float(r["close"])) for _, r in df5.tail(30).iterrows()
    ] if df5 is not None and not df5.empty else []
    rows_15m: List[Tuple[str, float]] = [
        (str(r["time"]), float(r["close"])) for _, r in df15.tail(20).iterrows()
    ] if df15 is not None and not df15.empty else []

    return rows_5m, rows_15m


def check_position(pos: Dict[str, Any], today_str: str, state: Dict[str, Any]) -> None:
    sym = pos["sym"]
    label = pos["label"]
    alerts = state.setdefault("alerts", {})

    res = engine.analyze_ticker(
        sym,
        contract_spec=pos["contract"],
        include_news=False,
        include_uw=False,
    )
    spot = float(res.get("spot") or 0)
    bar = res.get("last_closed_5m") or {}
    bar_t = str(bar.get("time_et") or "")
    vwap = (res.get("tier1") or {}).get("session_vwap")
    q = (res.get("contract_audit") or {}).get("quote") or {}
    bid = float(q.get("bid") or 0)
    ask = float(q.get("ask") or 0)
    mid = float(q.get("mid") or 0)
    spread_pct = round(((ask - bid) / mid) * 100.0, 1) if (mid > 0 and bid > 0 and ask > 0) else 0.0
    opt_str = f"Bid/Ask ${bid:.2f}/${ask:.2f} (Mid ${mid:.2f}, Spread {spread_pct}%)"

    closed_5m, closed_15m = extract_closed_5m_and_15m(pos["moomoo_code"], today_str, bar_t)
    if not closed_5m:
        log(f"{sym}: waiting for closed 5m bars...")
        return

    t1, c1 = closed_5m[-1]
    c2 = closed_5m[-2][1] if len(closed_5m) >= 2 else None
    t15, c15 = closed_15m[-1] if closed_15m else ("n/a", None)

    # 1. HARD PROFIT-PROTECT CUT (2 consecutive closed 5m OR 1 closed 15m below Kill-Price)
    two_5m_kill = (c1 < pos["kill_below"]) and (c2 is not None and c2 < pos["kill_below"])
    one_15m_kill = (c15 is not None) and (c15 < pos["kill_below"])
    if (two_5m_kill or one_15m_kill) and not alerts.get(f"{sym}_kill_fired"):
        alerts[f"{sym}_kill_fired"] = t15 if one_15m_kill else t1
        save_state(state)
        why = (
            f"15m closed ${c15:.2f} < ${pos['kill_below']:.2f}"
            if one_15m_kill
            else f"2x 5m closed ${c2:.2f}, ${c1:.2f} < ${pos['kill_below']:.2f}"
        )
        fire_alert(
            f"HARD CUT: SELL {label} (Protect Profits!)",
            (
                f"{sym} broke Kill-Price ${pos['kill_below']:.2f} ({why}).\n"
                f"Spot: ${spot:.2f} | VWAP: ${vwap}\n"
                f"Option: {opt_str}\n"
                f"ACTION: Lock profits & exit! {pos['exec_note']}"
            ),
            priority="urgent",
            tags="rotating_light,money_with_wings",
        )
        return

    # 2. YELLOW WARNING (1 closed 5m bar below Warning / Gamma Flip)
    # 2. YELLOW WARNING (fires ONCE per dip until reclaimed — zero 5m spam!)
    if c1 < pos["warn_below"]:
        if not alerts.get(f"{sym}_warn_active"):
            alerts[f"{sym}_warn_active"] = True
            alerts[f"{sym}_warn_bar"] = t1
            save_state(state)
            fire_alert(
                f"WARNING: {label} 5m closed < ${pos['warn_below']:.2f}",
                (
                    f"{sym} closed 5m at ${c1:.2f} (< ${pos['warn_below']:.2f} support).\n"
                    f"Spot: ${spot:.2f} | VWAP: ${vwap}\n"
                    f"Option: {opt_str}\n"
                    f"RULE: Don't panic on 1 bar. HARD CUT = 2 closed 5m OR 1 closed 15m < ${pos['kill_below']:.2f}."
                ),
                priority="high",
                tags="warning",
            )
    elif alerts.get(f"{sym}_warn_active"):
        alerts[f"{sym}_warn_active"] = False
        save_state(state)

    # 3. GREEN BREAKOUT CONFIRMATION
    if c1 > pos["breakout_above"] and not alerts.get(f"{sym}_breakout_fired"):
        alerts[f"{sym}_breakout_fired"] = t1
        save_state(state)
        fire_alert(
            f"BREAKOUT: {label} > ${pos['breakout_above']:.2f}!",
            (
                f"{sym} 5m closed ${c1:.2f} (> ${pos['breakout_above']:.2f})!\n"
                f"Spot: ${spot:.2f} | VWAP: ${vwap}\n"
                f"Option: {opt_str}\n"
                f"PLAN: Let winner run toward ${pos['trim_above']:.2f} trim target; trail floor higher."
            ),
            priority="default",
            tags="chart_with_upwards_trend",
        )

    # 4. GREEN TRIM / TAKE-PROFIT ZONE
    if c1 >= pos["trim_above"] and not alerts.get(f"{sym}_trim_fired"):
        alerts[f"{sym}_trim_fired"] = t1
        save_state(state)
        fire_alert(
            f"TRIM PROFITS: {label} hit ${pos['trim_above']:.2f}+!",
            (
                f"{sym} 5m closed ${c1:.2f} (>= ${pos['trim_above']:.2f} GEX target)!\n"
                f"Spot: ${spot:.2f} | VWAP: ${vwap}\n"
                f"Option: {opt_str}\n"
                f"ACTION: Scale/lock gains here! {pos['exec_note']}"
            ),
            priority="high",
            tags="moneybag,white_check_mark",
        )

    log(
        f"{sym} BODYGUARD spot=${spot:.2f} | 5m=${c1:.2f} | "
        f"15m={f'${c15:.2f}' if c15 is not None else 'n/a'} | "
        f"VWAP=${vwap} | optMid=${mid:.2f} ({spread_pct}% spd) | "
        f"warn<${pos['warn_below']:.2f} KILL<${pos['kill_below']:.2f}"
    )


def scan_aplus_unusual_whales(state: Dict[str, Any]) -> None:
    """
    A+ Unusual Whales Monster-Flow Radar:
    ONLY alerts if ALL strict Playbook gates pass:
      1. Single-leg (no multi-leg spread/hedge)
      2. Premium >= $500,000 AND aggressive ASK-side (>=75% ask prem)
      3. Opening activity: Volume > OI and Volume >= 200
      4. Sweet-spot expiry: 2 <= DTE <= 30
      5. Earnings >= 5 days away (or none)
      6. Moomoo Price & VWAP Confirmation (CALL > VWAP; PUT < VWAP)
    """
    raw = uw_client._uw_get(
        "/option-trades/flow-alerts",
        params={"limit": 100, "min_premium": 500000, "single_leg": "true"},
    )
    if not raw or "data" not in raw or not isinstance(raw["data"], list):
        log(f"UW Radar: skipped/error ({raw.get('_error') if isinstance(raw, dict) else 'empty'})")
        return

    seen = set(state.get("seen_whales", []))
    today = date.today()
    hits = 0

    for a in raw["data"]:
        if a.get("has_multileg") or a.get("is_multileg"):
            continue
        tk = str(a.get("ticker") or a.get("ticker_symbol") or "").upper().strip()
        if not tk or len(tk) > 5 or not tk.isalpha():
            continue
        if tk in {"SPY", "QQQ", "IWM", "SPX", "SPXW", "VIX", "UVXY", "SQQQ", "TQQQ"}:
            continue

        prem = float(a.get("total_premium") or a.get("premium") or 0)
        if prem < 500000:
            continue

        ask_p = float(a.get("total_ask_side_prem") or 0)
        if prem > 0 and (ask_p / prem) < 0.75:
            continue

        vol = int(a.get("volume") or 0)
        oi = int(a.get("open_interest") or 0)
        if vol < 200 or vol <= oi:
            continue

        exp_s = str(a.get("expiry") or "")[:10]
        try:
            dte = (date.fromisoformat(exp_s) - today).days
        except Exception:
            continue
        if dte < 2 or dte > 30:
            continue

        er_s = str(a.get("next_earnings_date") or "")[:10]
        if er_s:
            try:
                er_days = (date.fromisoformat(er_s) - today).days
                if 0 <= er_days <= 5:
                    continue
            except Exception:
                pass

        otype = str(a.get("type") or a.get("option_type") or "").upper()
        strike = str(a.get("strike") or "")
        uid = f"{tk}_{exp_s}_{strike}_{otype}"
        if uid in seen:
            continue

        # Gate 6: Moomoo Price & VWAP Confirmation (Price > Flow!)
        try:
            chk = engine.analyze_ticker(tk, include_news=False, include_uw=False)
            spot = float(chk.get("spot") or 0)
            vwap = float((chk.get("tier1") or {}).get("session_vwap") or 0)
            last_c = float((chk.get("last_closed_5m") or {}).get("close") or 0)
        except Exception:
            continue
        if spot <= 0 or vwap <= 0 or last_c <= 0:
            continue
        if otype == "CALL" and not (last_c > vwap and spot > vwap):
            continue
        if otype == "PUT" and not (last_c < vwap and spot < vwap):
            continue

        # News sanity check (skip halts/offerings)
        try:
            news = news_feed.fetch_live_news(tk)
            if isinstance(news, dict):
                if news.get("halt_flag"):
                    continue
                raw_headlines = news.get("headlines") or []
            else:
                raw_headlines = []
            headlines = " ".join(str(n.get("title", "")).lower() for n in raw_headlines[:3] if isinstance(n, dict))
            if any(bad in headlines for bad in ("halted", "secondary offering", "bankruptcy", "delist")):
                continue
        except Exception:
            pass

        seen.add(uid)
        state["seen_whales"] = list(seen)[-200:]
        save_state(state)
        hits += 1

        sweep_tag = "SWEEP" if (a.get("has_sweep") or a.get("is_sweep")) else "BLOCK"
        ask_pct = int(round((ask_p / prem) * 100)) if prem > 0 else 0
        fire_alert(
            f"A+ WHALE {sweep_tag}: {tk} {exp_s} ${strike}{otype[:1]} (${prem/1e6:.2f}M)",
            (
                f"FRESH OPENING ASK-SIDE WHALE CONFIRMED BY VWAP!\n"
                f"{tk} Spot: ${spot:.2f} | VWAP: ${vwap:.2f} ({'ABOVE' if last_c > vwap else 'BELOW'})\n"
                f"Contract: {exp_s} ${strike} {otype} ({dte} DTE)\n"
                f"Flow: ${prem/1e3:.0f}K ({ask_pct}% Ask) | Vol {vol:,} > OI {oi:,}\n"
                f"Verify deterministic Kill-Price & liquidity ceiling locally in Virtuoso before any manual decision. (Research filter alert only; OI unconfirmed until tomorrow.)"
            ),
            priority="urgent",
            tags="whale,fire",
        )

    log(f"UW Radar scan complete: {hits} new A+ whale alert(s) triggered.")


def main() -> None:
    today_str = market_calendar.trading_day_et()
    state = load_state()
    positions = load_bodyguard_positions()

    log(f"=== VIRTUOSO BODYGUARD ({len(positions)} tracked position(s)) + WHALE RADAR STARTED ===")

    last_whale_scan = 0.0
    while True:
        if market_calendar.is_past_market_close(grace_minutes_after_close=5):
            log("US regular market closed (America/New_York calendar). Stopping watcher cleanly.")
            break

        for pos in positions:
            try:
                check_position(pos, today_str, state)
            except Exception as e:
                log(f"{pos['sym']} poll error: {e}")

        now_ts = time.time()
        if now_ts - last_whale_scan >= WHALE_SCAN_EVERY_SEC:
            last_whale_scan = now_ts
            try:
                scan_aplus_unusual_whales(state)
            except Exception as e:
                log(f"UW Radar error: {e}")

        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()

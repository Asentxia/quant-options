#!/usr/bin/env python3
"""
Deterministic Zero-Lookahead End-of-Day Options Audit Replay & Scorecard Engine.

Reads:
  - A frozen calls JSON file (each call keyed by session, assistant, call_id, delivery_utc,
    ticker, direction, timeframe, trigger, target, invalidation, deadline_utc, setup, etc.)
  - Post-delivery 1m / 5m / 15m underlying CSV bar files (timestamp in America/New_York or UTC)
  - Optional executable-side option quote CSVs (never substitutes marks/last trades for quotes)

Outputs:
  - Deterministic per-call replay JSON (strictly excluding bar segments prior to delivery)
  - Idempotent updates to scorecard.json (rolling 20-session stats grouped by setup, ticker,
    timeframe, and time-of-day, flagging thin samples)
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
from typing import Any

import pandas as pd

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None  # type: ignore


NY_TZ = ZoneInfo("America/New_York") if ZoneInfo else dt.timezone(dt.timedelta(hours=-5))
PHX_TZ = dt.timezone(dt.timedelta(hours=-7))  # America/Phoenix (no DST)
UTC_TZ = dt.timezone.utc


def parse_utc(ts_str: str) -> dt.datetime:
    s = ts_str.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    d = dt.datetime.fromisoformat(s)
    if d.tzinfo is None:
        d = d.replace(tzinfo=UTC_TZ)
    return d.astimezone(UTC_TZ)


def load_bars_utc(csv_path: pathlib.Path, bar_tz_name: str = "America/New_York") -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    if df.empty:
        return df
    tz = ZoneInfo(bar_tz_name) if ZoneInfo else dt.timezone(dt.timedelta(hours=-5))
    times_utc = []
    for raw in df["time"].astype(str):
        naive = dt.datetime.strptime(raw[:19], "%Y-%m-%d %H:%M:%S")
        local_dt = naive.replace(tzinfo=tz)
        times_utc.append(local_dt.astimezone(UTC_TZ))
    df = df.copy()
    df["ts_utc"] = times_utc
    df = df.sort_values("ts_utc").reset_index(drop=True)
    return df


def replay_underlying_call(call: dict[str, Any], df_1m: pd.DataFrame, df_5m: pd.DataFrame | None = None) -> dict[str, Any]:
    """
    Replay a single call strictly AFTER delivery_utc using 1m bars for exact sequence
    and optional 5m bars for close-confirmation invalidation checks.
    """
    delivery_utc = parse_utc(call["delivery_utc"])
    deadline_utc = parse_utc(call["deadline_utc"]) if call.get("deadline_utc") else None

    # Exclude any 1m bar whose start is strictly before the next whole minute after delivery
    # so zero pre-delivery intra-bar price action leaks into the replay.
    cutoff = delivery_utc.replace(second=0, microsecond=0) + dt.timedelta(minutes=1)
    post_1m = df_1m[df_1m["ts_utc"] >= cutoff]
    if deadline_utc:
        post_1m = post_1m[post_1m["ts_utc"] <= deadline_utc]

    if post_1m.empty:
        return {
            "replay_status": "no_post_delivery_bars",
            "bars_checked_1m": 0,
            "first_event": "Inconclusive",
            "post_high": None,
            "post_low": None,
            "post_close": None,
        }

    direction = (call.get("direction") or "bull").lower()
    target = call.get("target")
    invalidation = call.get("invalidation")
    invalidation_mode = call.get("invalidation_mode", "touch")  # 'touch' | 'close_5m' | 'two_close_5m'

    post_high = float(post_1m["high"].max())
    post_low = float(post_1m["low"].min())
    post_close = float(post_1m.iloc[-1]["close"])
    high_ts = post_1m.loc[post_1m["high"].idxmax(), "ts_utc"]
    low_ts = post_1m.loc[post_1m["low"].idxmin(), "ts_utc"]

    # Determine first breach time for target and invalidation
    target_hit_ts = None
    inv_hit_ts = None

    if target is not None:
        for _, row in post_1m.iterrows():
            if direction in ("bull", "long", "call") and float(row["high"]) >= float(target):
                target_hit_ts = row["ts_utc"]
                break
            if direction in ("bear", "short", "put") and float(row["low"]) <= float(target):
                target_hit_ts = row["ts_utc"]
                break

    if invalidation is not None:
        if invalidation_mode in ("close_5m", "two_close_5m") and df_5m is not None and not df_5m.empty:
            post_5m = df_5m[df_5m["ts_utc"] >= cutoff]
            if deadline_utc:
                post_5m = post_5m[post_5m["ts_utc"] <= deadline_utc]
            streak = 0
            needed = 2 if invalidation_mode == "two_close_5m" else 1
            for _, row in post_5m.iterrows():
                c = float(row["close"])
                breached = (c < float(invalidation)) if direction in ("bull", "long", "call") else (c > float(invalidation))
                if breached:
                    streak += 1
                    if streak >= needed:
                        inv_hit_ts = row["ts_utc"]
                        break
                else:
                    streak = 0
        else:
            for _, row in post_1m.iterrows():
                if direction in ("bull", "long", "call") and float(row["low"]) <= float(invalidation):
                    inv_hit_ts = row["ts_utc"]
                    break
                if direction in ("bear", "short", "put") and float(row["high"]) >= float(invalidation):
                    inv_hit_ts = row["ts_utc"]
                    break

    if target_hit_ts and inv_hit_ts:
        if target_hit_ts < inv_hit_ts:
            first_event = "target_first"
        elif inv_hit_ts < target_hit_ts:
            first_event = "invalidation_first"
        else:
            first_event = "Inconclusive_same_bar"
    elif target_hit_ts:
        first_event = "target_only"
    elif inv_hit_ts:
        first_event = "invalidation_only"
    else:
        first_event = "neither_hit"

    def fmt_ts(t: dt.datetime | None) -> str | None:
        if t is None:
            return None
        return f"{t.astimezone(PHX_TZ).strftime('%H:%M MST')} ({t.strftime('%H:%MZ')})"

    return {
        "replay_status": "ok",
        "bars_checked_1m": int(len(post_1m)),
        "delivery_mst": delivery_utc.astimezone(PHX_TZ).strftime("%Y-%m-%d %H:%M:%S MST"),
        "post_open": round(float(post_1m.iloc[0]["open"]), 2),
        "post_high": round(post_high, 2),
        "post_high_ts": fmt_ts(high_ts),
        "post_low": round(post_low, 2),
        "post_low_ts": fmt_ts(low_ts),
        "post_close": round(post_close, 2),
        "target_hit_ts": fmt_ts(target_hit_ts),
        "invalidation_hit_ts": fmt_ts(inv_hit_ts),
        "first_event": first_event,
    }


def update_scorecard(scorecard_path: pathlib.Path, session_date: str, graded_calls: list[dict[str, Any]], max_sessions: int = 20) -> dict[str, Any]:
    """
    Idempotently merge a session's graded calls into the rolling 20-session scorecard,
    keyed by (session_date, assistant, call_id).
    """
    if scorecard_path.exists():
        sc = json.loads(scorecard_path.read_text(encoding="utf-8"))
    else:
        sc = {"sessions": {}}

    dedup: dict[str, dict[str, Any]] = {}
    for c in graded_calls:
        key = f"{session_date}::{c.get('assistant', 'manus')}::{c['call_id']}"
        dedup[key] = c
    sc["sessions"][session_date] = list(dedup.values())

    # Keep rolling window of most recent 20 sessions
    sorted_dates = sorted(sc["sessions"].keys())[-max_sessions:]
    rolling_calls = [c for d in sorted_dates for c in sc["sessions"][d]]

    outcomes = ["Right", "Wrong", "Too late", "No trigger", "Not actionable", "Inconclusive"]
    counts = {o: 0 for o in outcomes}
    proc_counts = {"Pass": 0, "Fail": 0, "Unknown": 0}
    by_setup: dict[str, dict[str, int]] = {}
    by_ticker: dict[str, dict[str, int]] = {}
    by_tf: dict[str, dict[str, int]] = {}
    by_tod: dict[str, dict[str, int]] = {}

    for c in rolling_calls:
        o = c.get("outcome", "Inconclusive")
        counts[o] = counts.get(o, 0) + 1
        p = c.get("process", "Unknown")
        proc_counts[p] = proc_counts.get(p, 0) + 1
        for bucket_map, field in [
            (by_setup, "setup"),
            (by_ticker, "ticker"),
            (by_tf, "timeframe"),
            (by_tod, "tod_bucket"),
        ]:
            k = str(c.get(field, "unknown"))
            bucket_map.setdefault(k, {"total": 0, "Right": 0, "Wrong": 0, "Fail": 0})
            bucket_map[k]["total"] += 1
            if o in ("Right", "Wrong"):
                bucket_map[k][o] += 1
            if p == "Fail":
                bucket_map[k]["Fail"] += 1

    gradable = counts["Right"] + counts["Wrong"]
    sc["rolling_summary"] = {
        "window_sessions": len(sorted_dates),
        "dates": sorted_dates,
        "total_calls": len(rolling_calls),
        "gradable_calls": gradable,
        "outcome_counts": counts,
        "win_rate_gradable": round(counts["Right"] / gradable, 4) if gradable else None,
        "process_counts": proc_counts,
        "rule_fail_rate": round(proc_counts["Fail"] / len(rolling_calls), 4) if rolling_calls else None,
        "thin_sample_warning": len(sorted_dates) < 10 or gradable < 15,
        "by_setup": by_setup,
        "by_ticker": by_ticker,
        "by_timeframe": by_tf,
        "by_tod_bucket": by_tod,
    }
    scorecard_path.write_text(json.dumps(sc, indent=2), encoding="utf-8")
    return sc["rolling_summary"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Deterministic zero-lookahead EOD options audit replay engine")
    parser.add_argument("--calls", required=True, help="Path to frozen calls JSON file")
    parser.add_argument("--bars-dir", required=True, help="Directory with {TICKER}_1m_{DATE}.csv and {TICKER}_5m_{DATE}.csv")
    parser.add_argument("--date", required=True, help="Session date YYYY-MM-DD")
    parser.add_argument("--out", required=True, help="Path to write replay JSON results")
    parser.add_argument("--scorecard", help="Optional path to scorecard.json to update idempotently")
    args = parser.parse_args()

    calls = json.loads(pathlib.Path(args.calls).read_text(encoding="utf-8"))
    bars_dir = pathlib.Path(args.bars_dir)
    cache_1m: dict[str, pd.DataFrame] = {}
    cache_5m: dict[str, pd.DataFrame] = {}

    results = []
    for c in calls:
        sym = c["ticker"]
        if sym not in cache_1m:
            p1 = bars_dir / f"{sym}_1m_{args.date}.csv"
            cache_1m[sym] = load_bars_utc(p1) if p1.exists() else pd.DataFrame()
        if sym not in cache_5m:
            p5 = bars_dir / f"{sym}_5m_{args.date}.csv"
            cache_5m[sym] = load_bars_utc(p5) if p5.exists() else pd.DataFrame()
        rep = replay_underlying_call(c, cache_1m[sym], cache_5m[sym])
        merged = dict(c)
        merged["replay"] = rep
        results.append(merged)

    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")

    if args.scorecard:
        sc_sum = update_scorecard(pathlib.Path(args.scorecard), args.date, results)
        print("SCORECARD_UPDATED:", json.dumps(sc_sum))
    print(f"REPLAYED {len(results)} calls -> {out_path}")


if __name__ == "__main__":
    main()

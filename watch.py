from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from broker_snaptrade import get_positions_file_path
from engine import analyze_ticker
from live_check import print_eli5_card
from risk_memory import check_tilt_guardrails, log_decision

POS_FILE = get_positions_file_path()


def _scan(item: dict) -> tuple[dict, dict | None, str | None]:
    try:
        s = analyze_ticker(item["ticker"], contract_spec=item.get("contract"), include_candles=False, include_news=True, include_uw=True)
        return item, s, None
    except Exception as e:
        return item, None, str(e)


def main() -> None:
    positions = json.loads(POS_FILE.read_text(encoding="utf-8")) if POS_FILE.exists() else []
    tilt = check_tilt_guardrails()
    status = "OPEN" if tilt["trading_allowed"] else "HALTED"
    print(f"Risk Status: {status} | Trades Today: {tilt['entries_today']}/{tilt['max_daily_trades']} | Daily PnL: ${tilt['realized_pnl_usd']:+.2f}")
    for b in tilt["blocks"]:
        print(f"  [BLOCK] {b}")
    print(f"Scanning {len(positions)} live positions (Moomoo + Free Live News + Unusual Whales)...")
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(_scan, positions))
    for item, snap, err in results:
        if err or not snap:
            print(f"\n[ERR] {item['ticker']} {item.get('contract', '')}: {err}")
            continue
        v = dict(snap["verdict_deterministic"], news_catalyst_summary=snap["news"]["summary"])
        log_decision("watch", snap["ticker"], item.get("contract"), snap["spot"], snap["tier1"]["session_vwap"], v["state"], snap["health_score"], v["kill_price"], v["why"], snap["guardrail_warnings"])
        print_eli5_card(snap, v, f"{item.get('contract', '')} (x{item.get('qty', 1)})")


if __name__ == "__main__":
    main()

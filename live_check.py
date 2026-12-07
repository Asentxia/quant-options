from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv

from ai_router import get_smart_verdict
from engine import analyze_ticker
from risk_memory import calculate_position_size, check_tilt_guardrails, log_decision

load_dotenv(Path(__file__).resolve().parent / ".env", override=False)


def _gcp_logging_enabled(cli_enable: bool) -> bool:
    if cli_enable:
        return True
    return os.getenv("VIRTUOSO_ENABLE_GCP_LOGGING", "").strip().lower() in ("1", "true", "yes")


def log_to_gcp(snapshot: Dict[str, Any], final_verdict: Dict[str, Any], contract_spec: Optional[str]) -> Dict[str, str]:
    """Opt-in GCP telemetry export. Requires explicit GOOGLE_CLOUD_PROJECT (no hardcoded project ID)."""
    status = {"firestore": "off", "bigquery": "off"}
    project = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
    if not project:
        return {"firestore": "disabled_no_project", "bigquery": "disabled_no_project"}
    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "timestamp_utc": now_iso,
        "timestamp_mst": snapshot["timestamp_mst"],
        "ticker": snapshot["ticker"],
        "contract": contract_spec or "",
        "spot": snapshot["spot"],
        "health_score": snapshot["health_score"],
        "session_vwap": snapshot["tier1"]["session_vwap"],
        "verdict": final_verdict["state"],
        "kill_price": final_verdict["kill_price"],
        "why": final_verdict["why"],
        "what_flips_it": final_verdict["what_flips_it"],
    }
    try:
        from google.cloud import firestore

        fs = firestore.Client(project=project)
        fs.collection("live_verdicts").document(snapshot["ticker"]).set(payload)
        status["firestore"] = "ok"
    except Exception:
        pass
    try:
        from google.cloud import bigquery

        bq = bigquery.Client(project=project)
        errs = bq.insert_rows_json(f"{project}.options_market_data.decision_diary", [payload])
        status["bigquery"] = "ok" if not errs else "schema_err"
    except Exception:
        pass
    return status


def print_eli5_card(s: Dict[str, Any], v: Dict[str, Any], contract_spec: Optional[str]) -> None:
    t1, ind, ca, uw = s["tier1"], s["indicators"], s.get("contract_audit"), s.get("unusual_whales") or {}
    label = f"{s['ticker']} {contract_spec}" if contract_spec else s["ticker"]
    kp_str = f"${v['kill_price']:.2f}" if isinstance(v.get("kill_price"), (int, float)) else "UNKNOWN"
    print(f"\n[{v['state'].upper()}] {label}  |  Health: {s['health_score']}/100  |  Now: ${s['spot']:.2f} ({s['day_change_pct']:+.2f}%)  |  KILL: {kp_str}")
    print(f"  News  : {v.get('news_catalyst_summary') or s['news'].get('summary')}")
    print(f"  Why   : {v['why']}")
    print(f"  Flip  : {v['what_flips_it']}")
    print(f"  Levels: VWAP ${t1['session_vwap']} ({t1['vwap_slope']}) | +/-1SD ${t1['vwap_lower_1s']}-${t1['vwap_upper_1s']} | GEX C-Wall ${t1['gex_call_wall']} / P-Wall ${t1['gex_put_wall']} | MTF {ind['mtf_alignment']} | RSI5 {ind['rsi5']} | {s['rs_label']}")
    if uw.get("available"):
        mt = uw.get("market_tide") or {}
        np_d = uw.get("net_premium") or {}
        wa = uw.get("whale_alerts") or {}
        print(f"  Whales: NetPrem {np_d.get('bias', 'N/A')} | Alerts Bull ${wa.get('bull_prem_k', 0)}k vs Bear ${wa.get('bear_prem_k', 0)}k | Market Tide: {mt.get('bias', 'N/A')}")
    if ca:
        q = ca.get("quote")
        if q:
            sz = calculate_position_size(q["mid"])
            size_label = f"{sz['recommended_contracts']}x" if sz.get("sizing_allowed") else f"BLOCKED ({sz.get('equity_status', 'unknown')})"
            print(f"  Option: Mid ${q['mid']:.2f} (Spread {q['spread_pct']}%) | Delta {q['delta']} | Theta {q['theta']} | Reach: {ca['reachability']} | Ref Limit: ${q['rh_limit_start']:.2f} (max ${q['rh_max_slip_ceiling']:.2f}) | Advisory Size: {size_label}")
        else:
            print(f"  Option: Dist {ca['distance_to_strike']:+.2f} ({ca['distance_in_atr15']} ATR) | Reach: {ca['reachability']}")
    for w in s["guardrail_warnings"]:
        print(f"  [!] {w}")
    tilt = check_tilt_guardrails()
    for b in tilt["blocks"]:
        print(f"  [BLOCK] {b}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ultra-short ELI5 Options Live Check (Standalone Read-Only Research)")
    parser.add_argument("ticker")
    parser.add_argument("contract", nargs="*")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--use-llm", action="store_true", help="Enable optional LLM explanation tier (default: deterministic)")
    parser.add_argument("--enable-gcp", action="store_true", help="Explicitly enable opt-in GCP Firestore/BigQuery logging")
    parser.add_argument("--no-gcp", action="store_true", help="Legacy flag; GCP logging is already disabled by default")
    args = parser.parse_args()

    spec = " ".join(args.contract).strip() or None
    snap = analyze_ticker(args.ticker, contract_spec=spec, include_candles=False, include_news=True, include_uw=True)
    verdict = get_smart_verdict(snap, allow_llm=bool(args.use_llm))
    log_decision(
        "live_check",
        snap["ticker"],
        spec,
        snap["spot"],
        snap["tier1"]["session_vwap"],
        verdict["state"],
        snap["health_score"],
        verdict["kill_price"],
        verdict["why"],
        snap["guardrail_warnings"],
    )
    if _gcp_logging_enabled(args.enable_gcp) and not args.no_gcp:
        log_to_gcp(snap, verdict, spec)

    if args.json:
        print(json.dumps({"snapshot": snap, "verdict": verdict}, indent=2))
    else:
        print_eli5_card(snap, verdict, spec)


if __name__ == "__main__":
    main()

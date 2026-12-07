# ADR-0001: Virtuoso Phase 00/01 Foundation Hardening & Governance

**Date:** 2026-12-07  
**Status:** Accepted (Local Branch `manus/virtuoso-foundation`, pending owner review)  
**Scope:** Phase 00 (Isolation & Baseline) and Phase 01 (Adversarial Audit & Bounded Remediation)

---

## Context
Baseline repository `Asentxia/quant-options` at `main` (`d9b3a7527c671bfa47711b97393a35c70a8d8197`) contains a working local options monitoring/analysis prototype (`engine.py`, `risk_memory.py`, `ai_router.py`, `broker_snaptrade.py`, `cockpit_server.py`, `cockpit.html`, `uw_client.py`, `news_feed.py`, `notifier.py`, `alert_daemon.py`, `live_trigger_watch.py`, `live_check.py`, `watch.py`, `causal_moves.py`), but direct source audit reproduced critical authority, fail-closed data, calendar, state-safety, and policy conflicts.

## Decisions

1. **Preserve Working Modules via Minimal, Compatible Fixes (No Rewrite)**
   - Keep existing module layout and function contracts intact while closing P0/P1 defects.
   - Defer DuckDB/Parquet data lake, QuantLib pricing, replay engine expansion, and ML baselines to Phase 02+ per `04_END_TO_END_ROADMAP.md`.

2. **Enforce Read-Only Authority in Code**
   - Wrap `snaptrade_client.SnapTrade` in `ReadOnlySnapTradeClient` (`broker_snaptrade.py`) because `snaptrade-python-sdk==13.4.20` exposes `.trading: TradingApi` on every client instance.
   - Restrict `engine.run_moomoo()` to an explicit `READ_ONLY_MOOMOO_COMMANDS` allowlist.
   - Enforce deterministic verdict authority (`state`, `kill_price`) across all LLM providers in `ai_router.validate_and_enforce_verdict()`, separating model dissent into `ai_disagreement`, and defaulting `get_smart_verdict(..., allow_llm=False)`.

3. **Fail Closed on Missing or Unverified Required Inputs**
   - Remove silent `$10,000` default equity in `risk_memory.py`. Return explicit `equity_status` (`verified_live`, `cached_live`, `explicit_input`, `hypothetical_env`, `unknown`, `partial_broker_failure`, `invalid_input`).
   - Block live position sizing (`recommended_contracts=0`, `status="DATA_UNAVAILABLE"`) and daily drawdown clearance (`trading_allowed=False`) whenever verified equity or finite numeric inputs are absent.
   - Preserve `None` vs. `0.0` in `uw_client.py` and tag dealer GEX/flow explicitly as estimates (`is_estimate=True`).

4. **Centralize Exchange Calendar in `market_calendar.py`**
   - Anchor regular trading hours, NYSE full holidays, `13:00 ET` early closes, lunch lull (`11:30–13:30 ET`), expiry pin window (final 60m before actual close), macro release windows, and daily drawdown date boundaries to `America/New_York`.
   - Convert display outputs explicitly to `America/Phoenix` (MST, UTC-7, no DST).

5. **Isolate Mutable Private State & Atomic Persistence**
   - Move default live positions state path to ignored `data/positions.json` (overridable via `VIRTUOSO_POSITIONS_FILE`), add sanitized `positions.example.json`, and remove hardcoded live positions from `live_trigger_watch.py`.
   - Use temp-file + `fsync` + `os.replace` for JSON state writes and preserve failed-broker positions tagged `stale_partial_failure` during partial SnapTrade syncs.
   - Enable SQLite `WAL` mode + `busy_timeout=5000` in `risk_memory.py` with additive `day_et` column migration.
   - Do **not** rewrite Git history for commit `2c2dcf2` (`positions.json`) without explicit owner approval.

6. **Reproducible Dependency Lock Without Expanding Stack**
   - Keep `requirements.txt` compatible while adding `requirements.lock.txt` frozen from the clean Python 3.12.3 `uv` venv (38 packages). Note that `google-genai` and `google-cloud-*` remain optional runtime extras not installed in the base offline environment.

## Consequences
- All 6 original baseline tests remain green alongside 24 new offline regression/security tests (30/30 passing under `env -i`).
- Callers that previously relied on silent `$10,000` default equity or implicit LLM/GCP calls must now pass explicit verified equity or explicit opt-in flags (`--use-llm`, `--enable-gcp`, `ALLOW_HYPOTHETICAL_EQUITY=1`).
- Historical commit `2c2dcf2` remains in Git history until owner approves whether to scrub/rotate or leave private.

# Virtuoso Phase 01 Adversarial Audit Findings Register

**Baseline Audited:** `Asentxia/quant-options` branch `main` at `d9b3a7527c671bfa47711b97393a35c70a8d8197`  
**Remediation Branch:** `manus/virtuoso-foundation` (local only; `main` untouched)  
**Audit Method:** Direct line-by-line source inspection, offline `env -i` reproduction tests, official API documentation verification (SnapTrade, Moomoo OpenAPI, Unusual Whales), and automated regression verification.  
**Independent Review Status:** DeepSeek Harness reported independent validation on 2026-12-07 (29/30 Windows tests passing; one SQLite connection lifecycle defect). The validation branch and `FINDINGS.md` were not visible in the remote repository at remediation time; the reported finding, direct source reproduction and fix are recorded below. Windows retest is requested after this remediation.

---

## Summary Table

| ID | Severity | Category | Title | Baseline Status | Phase 01 Status |
| --- | --- | --- | --- | --- | --- |
| **A** | **P0** | Authority / AI | Gemini LLM path can override deterministic `state` and `kill_price` without final validator | Confirmed & Reproduced | **FIXED** |
| **B** | **P0** | Risk / Data | Silent `$10,000` default equity & non-finite input crashes in `risk_memory.py` | Confirmed & Reproduced | **FIXED** |
| **C** | **P0** | Policy / Authority | Repo skills & Cursor rules instruct automated limit order submission/walking/cancellation | Confirmed in Source | **FIXED** (quarantined & amended) |
| **P** | **P0** | Authority / Security | `engine.run_moomoo()` lacks read-only CLI allowlist & SnapTrade SDK exposes `.trading` | Confirmed & Reproduced | **FIXED** |
| **D** | **P1** | Calendar / Correctness | Hardcoded Arizona MST session/lunch/pin/macro/chart logic breaks on EDT DST & early closes | Confirmed & Reproduced | **FIXED** |
| **E** | **P1** | Authority / API | `cockpit_server.py` calls LLM unconditionally (`allow_llm=True`) even when `use_gemini=False` | Confirmed & Reproduced | **FIXED** |
| **F** | **P1** | Reliability / State | Non-atomic state writes & partial SnapTrade sync drops failed broker's positions | Confirmed & Reproduced | **FIXED** |
| **G** | **P1** | Privacy / Egress | Live positions in Git history (`2c2dcf2`) & `live_trigger_watch.py`; opt-out GCP writes in `live_check.py` | Confirmed in Source | **FIXED** (runtime/source) / **OPEN (owner approval)** for git history |
| **J** | **P1** | Security / UI | Unauthenticated `/api/accounts`, raw HTTP 500 exception leak, and `cockpit.html` `innerHTML` XSS | Confirmed & Reproduced | **FIXED** |
| **M** | **P1** | Risk / State | `check_tilt_guardrails` fails open on unknown/zero equity, uses MST day, omits unrealized MTM | Confirmed & Reproduced | **FIXED** (fail-closed + ET day; unrealized MTM documented for Phase 02/06) |
| **N** | **P1** | Bug / Safety | `live_trigger_watch.py` calls `news_feed.fetch_live_news(tk, limit=3)` (`TypeError` breaks halt filter) | Confirmed & Reproduced | **FIXED** |
| **O** | **P1** | Security | PowerShell command injection risk in `live_trigger_watch.desktop_alert()` via string interpolation | Confirmed in Source | **FIXED** |
| **K** | **P1** | Privacy / Egress | `notifier.py` lacks egress kill-switch for test/offline runs and uses `override=True` dotenv | Confirmed in Source | **FIXED** (public `ntfy.sh` risk documented) |
| **L** | **P1** | Data Integrity | `uw_client.py` coerces missing fields to `0`, flips `put_gamma` silently, lacks timestamps/estimate flags, leaks HTTP error body | Confirmed & Reproduced | **FIXED** |
| **H** | **P1** | Verification | Only 1 test file (6 tests); zero tests for core risk, AI router, calendar, engine, cockpit, or security | Confirmed in Source | **FIXED** (30 passing tests) |
| **I** | **P1** | Reproducibility | Unpinned `requirements.txt` (`>=` ranges), no lockfile, undeclared optional deps (`google-genai`, `google-cloud-*`), no CI | Confirmed in Source | **PARTIAL** (`requirements.lock.txt` added; CI deferred to owner approval) |
| **Q** | **P2** | Portability / Provenance | Hardcoded Windows user paths (`C:\Users\Benna\...`, `C:\dev\options-copilot\.env`), `Ask Manus` runtime string, and 30 Solana/crypto-contaminated skills + mislabeled Project Knowledge `DEEPSEEK-AUDIT.md` | Confirmed in Source | **FIXED** (code/strings) / **QUARANTINED** (skills) |
| **FINDING-261207-01** | **P1** | Reliability / State | SQLite `with con:` commits but never closes; every diary call leaks 3 descriptors (db/WAL/SHM) | Reported by DeepSeek (29/30 Windows) & Reproduced | **FIXED** (6 lifecycle tests) |
| **FINDING-261207-02** | **P2** | Quant / Pricing | Claimed arbitrary expiration clamping and incorrect European pricing | Investigated: not reproduced in runtime code | **REGISTERED** (Phase 03 acceptance requirements) |

---

## Detailed Findings

### Finding A — P0 (Authority / AI Validation)
- **File / Line (baseline `d9b3a75`):** `ai_router.py:25-64`, `ai_router.py:93-97`
- **Observation:** `_try_gemini()` parsed `resp.text` directly and returned the LLM JSON without enforcing deterministic `state` or `kill_price`, and without finite numeric validation. `_try_local_ollama()` overwrote `state` and `kill_price` locally but did not share a final validator or surface AI disagreement separately.
- **Before Reproduction:** Mocked Gemini returned `{"state": "Intact", "kill_price": 123.45}` against deterministic `{"state": "Invalidated", "kill_price": 495.5}` -> baseline returned `state="Intact", kill_price=123.45` (authoritative stop overridden).
- **Remediation:** Added shared `validate_and_enforce_verdict()` in `ai_router.py` applied to both Gemini and Ollama. Deterministic `state` and `kill_price` are unconditionally preserved, non-finite numbers (`NaN`/`Inf`) reject the LLM payload with deterministic fallback, disagreements are recorded separately in `ai_disagreement`, and `get_smart_verdict(..., allow_llm=False)` defaults to strictly deterministic execution.
- **Verification:** `TestAIRouterAuthority` (3 tests) PASS.
- **Remaining Risk:** Prompt injection in external RSS headlines can still influence free-text `why` / `what_flips_it` when `allow_llm=True`; deterministic `state` and `kill_price` remain immune.

### Finding B — P0 (Risk / Equity Fail-Closed)
- **File / Line (baseline `d9b3a75`):** `risk_memory.py:22-43`, `risk_memory.py:207-236`
- **Observation:** When SnapTrade was unconfigured or errored, `get_effective_account_equity()` silently fell back to `float(os.getenv("ACCOUNT_EQUITY", "10000"))`, causing `calculate_position_size(1.50)` to recommend `2` contracts on fabricated `$10,000` equity. Passing `NaN` raised unhandled `ValueError('cannot convert float NaN to integer')`.
- **Before Reproduction:** With `env -i` and SnapTrade unconfigured, `get_effective_account_equity()` returned `10000.0` and `calculate_position_size(1.50)` returned `recommended_contracts=2`; `calculate_position_size(float("nan"), 10000.0)` crashed.
- **Remediation:** Implemented `get_account_equity_status()` with explicit provenance (`verified_live`, `cached_live`, `explicit_input`, `hypothetical_env`, `partial_broker_failure`, `unknown`, `invalid_input`). Removed silent `$10,000` fallback (`get_effective_account_equity()` returns `None` when unavailable). `calculate_position_size()` validates finite positive inputs and fails closed (`sizing_allowed=False`, `status="DATA_UNAVAILABLE"`, `recommended_contracts=0`). Hypothetical env sizing requires both `ALLOW_HYPOTHETICAL_EQUITY=1` and `allow_hypothetical=True`.
- **Verification:** `TestRiskMemoryFailClosed` (4 tests) PASS.

### Finding C — P0 (Policy & Skill Authority Conflict)
- **File / Line (baseline `d9b3a75`):** `QUANT_SUITE_SKILL.md:19-24,93-97,123-126`; `skills/options-and-systematic-trading-suite/SKILL.md` (byte-identical); `.cursor/rules/quant-skills.mdc:12-20`; `causal_moves.py:219-245`; `skills/rl-execution/`; `skills/stable-baselines3/`.
- **Observation:** Skill and rule files explicitly instructed "Submit initial limit order at the exact NBBO Mid-Price... walk limit order... cancel and walk away", directly conflicting with Human-Only Research Authority.
- **Remediation:** Updated `QUANT_SUITE_SKILL.md`, `skills/options-and-systematic-trading-suite/SKILL.md`, and `.cursor/rules/quant-skills.mdc` to mandate Human Execution Authority Only and convert limit-walking copy into Manual Liquidity Reference Only; tagged `causal_moves.compute_robinhood_execution_guidance()` with `advisory_only=True, execution_authority="human_only"`; quarantined `rl-execution`, `stable-baselines3`, `birdeye-api`, and all 37 nested duplicate skills in `docs/SKILLS_INVENTORY.md`.
- **Verification:** `TestAuthorityAndSecurity.test_policy_and_skill_files_remove_automated_order_submission` PASS.

### Finding P — P0 (Code-Level Broker Read-Only Boundary)
- **File / Line (baseline `d9b3a75`):** `engine.py:33-51`, `broker_snaptrade.py:114-130`
- **Observation:** `engine.run_moomoo()` accepted any CLI verb without allowlisting (reproduced with `["place-order", "--symbol", "US.SPY"]`). Inspecting installed `snaptrade-python-sdk==13.4.20` confirmed `SnapTrade` attaches `self.trading: TradingApi` on every instance; official SnapTrade docs confirm trading depends on connection type (`trade-if-available` vs `read`), so SDK-level defense-in-depth was absent.
- **Before Reproduction:** `engine.run_moomoo(["place-order", "--symbol", "US.SPY"])` executed `subprocess.run([..., "place-order", "--symbol", "US.SPY"])`.
- **Remediation:** Added `READ_ONLY_MOOMOO_COMMANDS` allowlist in `engine.run_moomoo()` and `ReadOnlySnapTradeClient` proxy in `broker_snaptrade.build_client()`, raising `PermissionError` on any non-read-only verb or namespace (`.trading`, `.authentication`, etc.).
- **Verification:** `TestAuthorityAndSecurity.test_moomoo_cli_readonly_allowlist_blocks_order_verbs` and `test_snaptrade_readonly_proxy_blocks_trading_and_mutations` PASS.

### Finding D — P1 (Timezone, DST & US Exchange Calendar)
- **File / Line (baseline `d9b3a75`):** `alert_daemon.py:220-225`, `engine.py:690,742-747,990,1000`, `news_feed.py:120-127`, `live_trigger_watch.py:428`, `causal_moves.py:182-186`, `.cursor/rules/playbook.mdc`.
- **Observation:** Hardcoded Arizona MST hours (`7:30-14:05 MST`, lunch `9:30-11:30 MST`, pin `>=13:00 MST`, macro `6:30/8:00/12:00/12:30 MST`, `16:00 ET` close with no holiday or `13:00 ET` early-close awareness, and `- 7 * 3600` chart offsets) fail during EDT (when RTH is `06:30-13:00 MST`) and on holidays/half-days.
- **Before Reproduction:** `alert_daemon.is_market_hours_mst()` returned `False` at `2026-07-15 09:45 EDT` (`06:45 MST`), missing the first 60 minutes of summer RTH.
- **Remediation:** Created `market_calendar.py` anchored to `America/New_York` (handling EST/EDT DST, NYSE full holidays, and `13:00 ET` early closes) with explicit `America/Phoenix` display helpers, and wired it into `engine.py`, `news_feed.py`, `alert_daemon.py`, `live_trigger_watch.py`, `causal_moves.py`, and `risk_memory.py`.
- **Verification:** `TestMarketCalendarET` (3 tests covering summer EDT, winter EST, Good Friday, observed July 3, Black Friday 13:00 ET early close, and DST macro windows) PASS.
- **Remaining Risk:** Unusual unscheduled exchange closures (e.g., national day of mourning) are not in algorithmic holiday rules; Phase 02 should cross-check against `exchange_calendars` or Moomoo `get-market-state`.

### Finding E — P1 (Cockpit Unconditional LLM Execution)
- **File / Line (baseline `d9b3a75`):** `cockpit_server.py:40`
- **Observation:** `/api/analyze` called `get_smart_verdict(data, allow_llm=True)` regardless of `use_gemini=False`.
- **Before Reproduction:** Calling `api_analyze(ticker="SPY", use_gemini=False)` passed `allow_llm=True`.
- **Remediation:** Changed to `get_smart_verdict(data, allow_llm=bool(use_gemini))`.
- **Verification:** `TestCockpitAndUI.test_analyze_defaults_to_deterministic_and_redacts_500_errors` PASS.

### Finding F — P1 (Non-Atomic Persistence & Partial Sync Data Loss)
- **File / Line (baseline `d9b3a75`):** `broker_snaptrade.py:479-496`, `live_trigger_watch.py:100-104`, `risk_memory.py:46-97`
- **Observation:** `sync_positions_file()` wrote directly via `path.write_text(...)` and only skipped write if `partial_failure and option_count == 0`. When Robinhood succeeded with 1 option and Schwab timed out, Schwab's existing `QQQ` position was silently deleted. `risk_memory.py` SQLite lacked `WAL` / `busy_timeout`.
- **Before Reproduction:** Partial sync with Robinhood (`SPY`) succeeding and Schwab (`QQQ`) failing overwrote `positions.json` with only `["SPY"]`.
- **Remediation:** Implemented temp-file + `fsync` + `os.replace` atomic JSON writes in `broker_snaptrade.py` and `live_trigger_watch.py`; preserved failed-broker positions tagged `sync_status="stale_partial_failure"` during partial syncs; enabled SQLite `WAL` + `busy_timeout=5000` in `risk_memory.py`.
- **Verification:** `TestBrokerSyncAndDataIntegrity.test_partial_failure_preserves_failed_broker_positions_atomically` and `TestRiskMemoryFailClosed` WAL check PASS.

### Finding G — P1 (Private State Hygiene & Unapproved Cloud Egress)
- **File / Line (baseline `d9b3a75`):** `positions.json` (git commit `2c2dcf2`), `live_trigger_watch.py:43-77`, `live_check.py:19-50,92-93`.
- **Observation:** Tracked `positions.json` contained real-looking option holdings in commit `2c2dcf2`; `live_trigger_watch.py` hardcoded `ANT`, `SPOT`, `BE` live positions in source; `live_check.py` attempted Firestore/BigQuery writes to hardcoded project `continuum-510401` unless `--no-gcp` was passed.
- **Remediation:** Moved default live positions state path to ignored `data/positions.json` (`VIRTUOSO_POSITIONS_FILE`), added sanitized `positions.example.json`, removed hardcoded positions from `live_trigger_watch.py`, and made GCP logging strictly opt-in (`--enable-gcp` / `VIRTUOSO_ENABLE_GCP_LOGGING=1` + explicit `GOOGLE_CLOUD_PROJECT`, no hardcoded project ID).
- **Remaining Risk / Owner Decision Needed:** Commit `2c2dcf2` remains in private Git history because history rewriting is a destructive operation requiring explicit owner approval.

### Finding J — P1 (Cockpit Endpoint Exposure, Error Leakage & XSS)
- **File / Line (baseline `d9b3a75`):** `cockpit_server.py:45-55`, `cockpit.html:593,616,628,643,662,676`
- **Observation:** `/api/accounts` exposed Moomoo account lists without opt-in/auth; HTTP 500 returned raw `str(e)` (reproduced leaking internal paths/tokens); `cockpit.html` interpolated untrusted strings directly into `innerHTML`.
- **Remediation:** Disabled `/api/accounts` by default (HTTP 403 unless `COCKPIT_ALLOW_ACCOUNTS_ENDPOINT=1`), redacted HTTP 500 responses, added ticker regex validation, and added `escapeHtml()` across all `innerHTML` templates in `cockpit.html`.
- **Verification:** `TestCockpitAndUI` (3 tests) PASS.

### Finding K — P1 (Notification Egress Control)
- **File / Line (baseline `d9b3a75`):** `notifier.py:20-62`
- **Observation:** `send_alert()` reloaded `.env` with `override=True` and posted directly to public unauthenticated `ntfy.sh/{topic}` / Telegram with no test/offline kill-switch or topic validation.
- **Remediation:** Added `VIRTUOSO_DISABLE_EXTERNAL_ALERTS=1` egress gate, strict `NTFY_TOPIC` regex validation, and `override=False` dotenv loading.
- **Verification:** `TestBrokerSyncAndDataIntegrity.test_notifier_respects_external_egress_kill_switch` PASS.
- **Remaining Risk:** Public `ntfy.sh` remains unauthenticated by design; owner should prefer authenticated private self-hosted ntfy or Telegram for any sensitive alerts.

### Finding L — P1 (Unusual Whales Missing-Data Coercion & Sign Assumptions)
- **File / Line (baseline `d9b3a75`):** `uw_client.py:40,69-74,106-112,179-180`
- **Observation:** Missing `None` values were silently converted to `0.0` (fabricating neutral net premium / zero gamma); `put_gamma` was silently negated without metadata; outputs lacked `retrieved_at_utc` and estimate labels; HTTP errors exposed raw `r.text[:160]`.
- **Remediation:** Preserved `None` vs. `0.0` (marking missing `net_premium`/`market_tide` as `DATA_UNAVAILABLE`), added `retrieved_at_utc`, `is_estimate=True`, `put_gamma_sign_normalized`, `partial_missing_side_rows`, and sanitized error strings.
- **Verification:** `TestBrokerSyncAndDataIntegrity.test_uw_client_preserves_missing_fields_and_tags_estimates` PASS.

### Finding M — P1 (Drawdown Guardrail Fail-Open & Incomplete Scope)
- **File / Line (baseline `d9b3a75`):** `risk_memory.py:161-204`
- **Observation:** When equity was `0`/unknown, `dd_pct` became `0.0`, failing open on the `-3.0%` daily drawdown stop once the 10-minute cooldown expired; day filter used MST instead of ET; ledger only tracked realized `pnl_usd` in `diary.db`.
- **Remediation:** `check_tilt_guardrails()` now fails closed (`status="DATA_UNAVAILABLE"`, `trading_allowed=False`, `realized_dd_pct=None`) when verified equity is absent, anchors trade-day aggregation to `America/New_York` (`day_et`), and explicitly exposes `drawdown_scope="realized_diary_only"`, `unrealized_mtm_included=False`.
- **Remaining Risk:** Unrealized intraday MTM drawdown reconciliation against live broker positions is deferred to Phase 02/06.

### Finding N — P1 (Broken Halt/Offering Filter in Whale Radar)
- **File / Line (baseline `d9b3a75`):** `live_trigger_watch.py:377-382`
- **Observation:** Called `news_feed.fetch_live_news(tk, limit=3)` (invalid `limit` kwarg -> `TypeError`) and iterated over the returned `dict` as a list, silently swallowed by `except Exception: pass` — disabling the halt/offering/bankruptcy safety filter completely.
- **Remediation:** Fixed call to `news_feed.fetch_live_news(tk)`, checking `news.get("halt_flag")` and `news.get("headlines", [])[:3]`.
- **Verification:** `TestBrokerSyncAndDataIntegrity.test_live_trigger_watch_news_filter_handles_halted_ticker_without_typeerror` PASS.

### Finding O — P1 (PowerShell Command Injection Risk)
- **File / Line (baseline `d9b3a75`):** `live_trigger_watch.py:118-135`
- **Observation:** String-interpolated alert title/body directly into a PowerShell `-Command` string without neutralizing `$()`, backticks, or expressions.
- **Remediation:** Passed alert text via environment variables (`VIRTUOSO_TOAST_TITLE`, `VIRTUOSO_TOAST_BODY`) referenced inside static PowerShell code.
- **Verification:** `TestAuthorityAndSecurity.test_desktop_alert_blocks_powershell_command_injection` PASS.

### Finding H & I — P1 (Test Coverage & Reproducible Dependencies)
- **Baseline:** 1 test file (6 tests); unpinned `requirements.txt`; `google-genai` and `google-cloud-*` imported conditionally without being listed in `requirements.txt`; no CI workflow.
- **Remediation:** Added 24 new offline regression/security tests (`tests/test_phase01_foundation.py`, total 30/30 passing under `env -i`) and froze exact 38-package `requirements.lock.txt`. CI workflow creation deferred for owner approval on repository automation.

### Finding Q — P2 (Portability, Standalone Hygiene, Skill Contamination & Provenance)
- **Observation:**
  1. Hardcoded Windows paths (`C:\Users\Benna\...`, `C:\dev\options-copilot\.env`) across `engine.py`, `broker_snaptrade.py`, `uw_client.py`, `.cursor/mcp.json`. Fixed in Python modules; `.cursor/mcp.json` left documented as user IDE template.
  2. `live_trigger_watch.py:398` contained runtime prompt `"Ask Manus for Kill-Price..."` (violating standalone architecture). Fixed.
  3. 30 of 54 top-level skills under `skills/` contain Solana/Birdeye/Raydium/AMM crypto code/references, 37 nested directories under `skills/options-and-systematic-trading-suite/skills/` are byte-identical duplicates, and 0 of 54 include a `LICENSE` file. Documented & quarantined in `docs/SKILLS_INVENTORY.md`.
  4. Project Knowledge file `DEEPSEEK-AUDIT.md` actually contains an unrelated Solana MEV / Pump.fun / Jito article rather than an options repository audit; no claims from it were relied upon.
  5. `engine.py` bar causality & quote quality: added finite checks, crossed-quote warning, `vwap_source` transparency (flagging `unavailable_spot_fallback`), and `bar_duration_seconds`/`timestamp_mode` support in `split_closed_and_forming()`. Note: Moomoo OpenD `09:35` RTH bar convention indicates close-timestamped bars; Phase 02 must empirically confirm against recorded raw Moomoo payloads across multiple timeframes.

---

## Independent Validation Findings (Phase 01 Final Remediation)

### FINDING-261207-01 — P1 (SQLite Connection Lifecycle / Windows)

- **Reported by:** DeepSeek Harness independent validation (owner-reported: 29/30 Windows tests passing, one SQLite connection lifecycle defect). The validation branch and `FINDINGS.md` were not present on the remote at remediation time; this entry is based on the reported defect description and direct source reproduction.
- **File / Line (pre-fix `a4b8c8c`):** `risk_memory.py:144-206` (`_conn()` returned an open connection); call sites at `risk_memory.py:224,265,308,451,460` used `with _conn() as con:`. Python's SQLite connection context manager commits or rolls back but **does not close** the connection.
- **Before reproduction (detached worktree at `a4b8c8c`, Linux `/proc/self/fd`):** `log_decision(...)` left **3 open `diary.db` descriptors** (database, `-wal`, `-shm`). On Windows, leaked handles can retain WAL/SHM locks and cause cleanup or subsequent-open failures.
- **Remediation:**
  - Added `_ClosingConnection(sqlite3.Connection)` whose `__exit__` preserves base commit/rollback semantics and closes in `finally`.
  - Added `_connection()` context manager that commits on success, rolls back on any exception, and always closes.
  - `_conn()` now closes the connection if schema initialization fails.
  - All five internal call sites use `_connection()`; direct `_conn()` callers remain responsible for closing.
  - Durability is preserved: `PRAGMA synchronous=NORMAL` is unchanged and asserted by test (no silent downgrade).
- **After reproduction:** same probe leaves **0 open `diary.db` descriptors**.
- **Verification:** `tests/test_phase01_sqlite_lifecycle.py` (6 tests) PASS; full suite 36/36 PASS under `env -i` on Linux.
- **Remaining risk:** Windows retest requested from DeepSeek. The original DeepSeek regression test was not available in this workspace; an equivalent lifecycle suite was added and should be cross-checked against the independent test.

### FINDING-261207-02 — P2 (Expiration Clamping / European Pricing Investigation)

- **Claimed by:** DeepSeek Harness validation (as described by the owner).
- **Investigation result: NOT REPRODUCED as a current runtime defect.** Exact evidence:
  1. No runtime module imports `skills/options-pricing` or `black_scholes` (`grep` over all Python files: no runtime imports).
  2. No `max(dte, 1)`, `max(days, 1)`, `max(expiry, 1)` or one-day clamp exists in `engine.py`, `broker_snaptrade.py`, `risk_memory.py`, `live_trigger_watch.py`, `causal_moves.py`, `watch.py`, `alert_daemon.py`, or `live_check.py`.
  3. `engine.py:734` floors **remaining session minutes** at 5 for the 0DTE reachability display (`max(5.0, remaining_session_minutes(...))`), not the expiration timestamp; `engine.py:737` scales the expected move by `sqrt(rem_frac)`.
  4. `engine.py:428-431` derives `implied_move` from the ATM call/put mid straddle; no Black-Scholes/European pricing model is used in runtime.
  5. `skills/options-pricing/scripts/black_scholes.py` is explicitly European (line 142) and is a quarantined, non-imported skill; `skills/market-microstructure-traditional/scripts/market_maker_sim.py:150` uses `T = max(time_remaining, 0.001)` but is also quarantined/non-imported.
  6. `broker_snaptrade.py:167` computes DTE with local `date.today()`; this is a timezone/session-date issue (already listed as a Phase 02 migration item), not an expiration clamp.
- **Disposition:** Registered as **Phase 03 quantitative acceptance requirements**, not a Phase 01 code change:
  - Instrument-specific exercise style (American for equity/ETF options; European for index options only where the product specification says so), sourced from `OptionContractReferenceV1`, never inferred from OCC symbols.
  - Exact contract-specific expiration timestamps (including AM/PM settlement and early-close rules), with no arbitrary 0DTE one-day clamp.
  - One documented year-fraction convention per model (e.g., ACT/365F calendar time vs trading-time), consistently applied and tested across DST, holidays and early closes.
  - QuantLib reference cases for European and American pricing/Greeks, with predeclared tolerances and finite-difference cross-checks.
  - Explicit test that a 0DTE contract uses the actual remaining session time and that expiration boundaries (last trading day, settlement time) are never rounded to a full day.
- **Minor observation:** `engine.py:734`'s 5-minute floor should become explicit session-closed handling in Phase 03/06; it is a display/reachability concern, not a confirmed pricing defect.

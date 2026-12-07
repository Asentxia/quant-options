# Virtuoso Authority, Security & Data-Access Specification

**Version:** 1.0 (Phase 01 Foundation)  
**Status:** Active on `manus/virtuoso-foundation`  
**Final Authority:** Human Owner (`Cael`)

---

## 1. Execution Authority Boundary
1. **Zero Brokerage Order Capability:** Virtuoso MUST NEVER place, stage, route, modify, walk, cancel, sign, or settle any live or paper brokerage order.
2. **Offline Simulation Only:** Any simulated fill, slippage, or portfolio backtest MUST execute strictly offline against historical/fixture datasets and be clearly labeled `SIMULATION` / `HYPOTHETICAL`.
3. **Standalone Runtime:** Virtuoso executes locally without requiring Manus or any cloud orchestrator in the runtime path. All critical market math, calendar checks, and risk guardrails operate deterministically with zero LLM dependency.

## 2. Technical Controls (Defense in Depth)
Prompts and markdown rules are insufficient on their own; Virtuoso enforces authority in code:

| Layer | Module | Control Implemented | Verified By |
| --- | --- | --- | --- |
| SnapTrade SDK | `broker_snaptrade.py` | `ReadOnlySnapTradeClient` wraps `SnapTrade` with explicit read-only method allowlists (`account_information`, `connections.list_brokerage_authorizations`, `api_status.check`) and raises `PermissionError` on `.trading`, `.authentication`, or any unlisted method. | `TestAuthorityAndSecurity.test_snaptrade_readonly_proxy_blocks_trading_and_mutations` |
| Moomoo CLI | `engine.py` | `run_moomoo()` checks `args[0] in READ_ONLY_MOOMOO_COMMANDS` before `subprocess.run()` and raises `PermissionError` on order/mutation verbs (`place-order`, `cancel-order`, `modify-order`, empty args). | `TestAuthorityAndSecurity.test_moomoo_cli_readonly_allowlist_blocks_order_verbs` |
| LLM Router | `ai_router.py` | `validate_and_enforce_verdict()` runs on ALL LLM providers (Gemini and Ollama), unconditionally preserving deterministic `state` and `kill_price`, rejecting non-finite outputs, and isolating any model dissent into `ai_disagreement`. Default `allow_llm=False`. | `TestAIRouterAuthority.*` |
| Risk & Sizing | `risk_memory.py` | Live equity never falls back silently to `$10,000`. Missing/unverified equity fails closed (`status="DATA_UNAVAILABLE"`, `recommended_contracts=0`, `trading_allowed=False`). Hypothetical sizing requires explicit `ALLOW_HYPOTHETICAL_EQUITY=1` AND `allow_hypothetical=True`. | `TestRiskMemoryFailClosed.*` |
| Cockpit HTTP API | `cockpit_server.py` & `cockpit.html` | `/api/analyze` defaults to deterministic (`allow_llm=bool(use_gemini)`), validates ticker regex, and redacts raw HTTP 500 stack/exception messages. `/api/accounts` returns HTTP 403 unless `COCKPIT_ALLOW_ACCOUNTS_ENDPOINT=1`. `cockpit.html` escapes server strings via `escapeHtml()`. | `TestCockpitAndUI.*` |
| External Egress | `live_check.py`, `notifier.py` | GCP Firestore/BigQuery logging is disabled by default (`--enable-gcp` + `GOOGLE_CLOUD_PROJECT` required; hardcoded project ID removed). `notifier.py` honors `VIRTUOSO_DISABLE_EXTERNAL_ALERTS=1` and validates `NTFY_TOPIC`. | `TestBrokerSyncAndDataIntegrity.*` |
| OS Command Safety | `live_trigger_watch.py` | Windows toast notifications pass alert text strictly through environment variables (`VIRTUOSO_TOAST_TITLE`, `VIRTUOSO_TOAST_BODY`), never interpolating untrusted strings into PowerShell `-Command`. | `TestAuthorityAndSecurity.test_desktop_alert_blocks_powershell_command_injection` |

## 3. Credential & Connector Governance
- **SnapTrade Personal API Key:** Must be provisioned with default `connection_type="read"` (NEVER `trade-if-available`), per official SnapTrade Personal API documentation (`https://docs.snaptrade.com/docs/personal-api-key`).
- **Unusual Whales / Moomoo / Gemini / Telegram / ntfy:** Stored only in local untracked `.env` or OS secret store; never committed to Git, never echoed in logs or HTTP 500 responses.
- **Public `ntfy.sh` Warning:** Public `ntfy.sh` topics are unauthenticated if guessed; avoid transmitting sensitive balances or account numbers over public `ntfy.sh`.
- **Phase 00/01 Data-Access Posture:** Zero production credentials, zero live brokerage tokens, zero licensed feeds, zero My Computer access, and zero new Manus connectors were used or enabled during Phase 00/01. All tests run offline under `env -i`.

## 4. Explicit Owner-Approval Gates
No agent or automated process may perform the following without explicit approval from the owner:
1. `git push`, branch merge into `main`, force-push, or Git history rewriting (e.g., scrubbing historical commit `2c2dcf2` for `positions.json`).
2. Changing repository visibility (repo MUST remain private).
3. Modifying owner risk-policy thresholds (`MAX_DAILY_DRAWDOWN_PCT`, `MAX_DAILY_TRADES`, `0.5%–2.0%` risk clamp, `5%` premium cap).
4. Activating Manus Project Skills or third-party MCP/API connectors.
5. Deploying services, enabling cloud infrastructure/billing, or promoting ML models.
6. Any destructive file deletion or production database migration.

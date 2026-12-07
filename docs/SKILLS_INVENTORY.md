# Virtuoso Skills, Rules & Connectors Audit Inventory

**Audited Commit:** `d9b3a7527c671bfa47711b97393a35c70a8d8197` (`main`)  
**Scope:** All 91 `SKILL.md` paths under `skills/`, root `QUANT_SUITE_SKILL.md`, `.cursor/rules/*`, `.cursor/mcp.json`, and Manus Project Skills / Connector posture.  
**Standing Rule:** Manus Project Skills remain **EMPTY**; no external connectors were activated; no ZIPs were imported.

---

## 1. Executive Summary of Repository Skills (91 Total `SKILL.md` Files)

Direct filesystem and content inspection of `skills/` revealed four critical structural facts:

1. **Exact Duplication (37/91 files):** `skills/` contains **54 top-level skill directories** plus **37 nested subdirectories** under `skills/options-and-systematic-trading-suite/skills/`. SHA-256 verification confirmed all **37/37 nested copies are byte-identical** to their top-level counterparts. Additionally, root `QUANT_SUITE_SKILL.md` was byte-identical to `skills/options-and-systematic-trading-suite/SKILL.md`.
2. **Solana / DeFi / Crypto Contamination (30/54 top-level skills):** Automated keyword and script inspection confirmed that **30 of the 54 top-level skills** (almost the entire 37-skill quant bundle) embed Solana, Birdeye, Raydium, Jupiter, Jito, or DeFi AMM pool references and helper scripts (e.g., `custom-indicators/scripts/compute_crypto_indicators.py`, `liquidity-analysis/scripts/pool_comparison.py`, `birdeye-api/`).
3. **Missing License Provenance (0/54 LICENSE files):** **Zero** of the 54 skill directories contain a `LICENSE` file or explicit upstream redistribution notice. No third-party skill code may be copied into Virtuoso production modules without verifying license compatibility or performing a clean-room rewrite.
4. **Execution-Authority Conflicts:** `QUANT_SUITE_SKILL.md`, `skills/options-and-systematic-trading-suite/SKILL.md`, `.cursor/rules/quant-skills.mdc`, `skills/rl-execution/`, and `skills/stable-baselines3/` contained automated order-submission, limit-walking, or RL order-routing guidance conflicting with `docs/AUTHORITY.md`. Policy/rule files were amended in Phase 01; execution and crypto skills are quarantined below.

---

## 2. Disposition Matrix (All 54 Top-Level Skills + 37 Nested Duplicates)

### A. Approved Clean Repository Skill (1)

| Skill Path | Lines | Bundled Scripts | License | Crypto / Exec Flags | Disposition & Rationale |
| --- | --- | --- | --- | --- | --- |
| `skills/end-of-day-options-audit` | 69 | `scripts/replay_audit.py` (audited line-by-line) | Repo-authored (no separate LICENSE) | Clean (0 crypto, 0 exec, 0 network) | **KEEP / CANDIDATE REUSE (Phase 03/04):** Deterministic zero-lookahead EOD options replay & rolling scorecard. Uses `America/New_York` -> UTC and `America/Phoenix` display. |

### B. Quarantined — Off-Scope Crypto / DeFi / Execution / Duplicate / Stub (46 paths: 9 top-level + 37 nested)

| Skill Path(s) | Category | Evidence / Findings | Disposition |
| --- | --- | --- | --- |
| `skills/options-and-systematic-trading-suite/skills/*` (37 dirs) | Nested Duplicates | 37/37 byte-identical SHA-256 copies of top-level skills | **QUARANTINE (Duplicate):** Ignore permanently; candidate for owner-approved deletion in later cleanup. |
| `skills/birdeye-api` | Off-Scope Crypto | Solana/Birdeye token & wallet API | **QUARANTINE (Off-Scope):** Barred from Virtuoso US options workflows. |
| `skills/rl-execution` | Execution Policy | RL order execution & routing (`almgren_chriss.py`, `execution_simulator.py`) + Solana/Jupiter refs | **QUARANTINE (Authority Conflict):** Barred from live/paper execution by `docs/AUTHORITY.md`. |
| `skills/stable-baselines3` | Execution / Future ML | RL trading agent scripts (`train_rl_agent.py`, `custom_env_template.py`) | **QUARANTINE (Authority + Premature ML):** Out of scope for Phases 01–07. |
| `skills/custom-indicators` | Off-Scope Crypto | `scripts/compute_crypto_indicators.py`, `holder_momentum.py`, Birdeye/Solana refs | **QUARANTINE (Crypto Contamination):** Do not execute scripts. |
| `skills/liquidity-analysis` | Off-Scope DeFi | `scripts/pool_comparison.py`, AMM/Raydium/Jupiter/Birdeye refs | **QUARANTINE (DeFi Contamination):** US options liquidity requires NBBO/OPRA depth, not AMM pools. |
| `skills/yield-analysis` | Off-Scope DeFi | AMM/Jito/Raydium/Solana liquidity pool yield scripts | **QUARANTINE (DeFi Contamination):** Off-scope for US options. |
| `skills/day-trading-investor-pro` | Stub | 27-line stub with no scripts or verified math | **QUARANTINE (Stub):** Unverified prose only. |
| `skills/data-analysis` | Stub / Generic | 29-line generic Manus mirror stub | **QUARANTINE (Stub/Generic):** Not Virtuoso-specific. |
| `skills/options-and-systematic-trading-suite` | Master Bundle | Amended in Phase 01 to enforce Human-Only Authority; references quarantined sub-skills | **RESTRICTED REFERENCE:** Root policy conflicts fixed; sub-skill scripts remain quarantined unless individually audited. |

### C. Hold / Quarantine Until Clean-Room Audit (24 top-level skills with Solana/DEX contamination and unverified license)

The following 24 top-level skills cover relevant quantitative concepts, **but every one contains Solana/Birdeye/DEX/AMM references and lacks a `LICENSE` file**. Their bundled Python scripts MUST NOT be executed or copied into Virtuoso without a dedicated license check and clean-room rewrite in later phases:

`backtrader`, `cointegration-analysis`, `correlation-analysis`, `cost-basis-engine`, `exit-strategies`, `feature-engineering`, `fixed-income`, `market-microstructure`, `market-microstructure-traditional`, `mean-reversion`, `ohlcv-processing`, `options-pricing`, `pandas-ta`, `position-sizing`, `regime-detection`, `risk-management`, `sentiment-analysis`, `slippage-modeling`, `strategy-framework`, `ta-lib`, `tax-liability-tracking`, `trade-accounting`, `vectorbt`, `volatility-modeling`, `wash-sale-detection`.

### D. Reference-Only Generic / Manus-Synced Skills (19 top-level skills, no crypto/exec hits, no `LICENSE` file)

These skills showed zero crypto or order-execution hits in static scans, but remain untrusted external/synced reference material (not operational authority, not installed into Manus Project Skills):

- **Finance / Research Reference (7):** `finance-pro-playbooks`, `financial-analysis` (contains Quartr fetch scripts—do not execute without review), `stock-analysis`, `usfiscaldata`, `cash-flow-snapshot`, `variance-analysis`, `data-api`.
- **Quant / Portfolio / Journal / Tax / Viz (9):** `kelly-criterion`, `portfolio-analytics`, `regulatory-reporting`, `signal-classification`, `tax-loss-harvesting`, `trade-journal`, `trading-visualization`, `walk-forward-validation`.
- **Large Data / ML Tooling (3):** `huggingface-datasets`, `umap-learn`, `vaex`, plus `excel-generator`.

---

## 3. Proposed Minimal Virtuoso Skill Drafts (NOT Activated)

Per `06_SKILLS_AGENTS_CONNECTORS.md` and Phase 01 scope, Manus Project Skills remain **empty**. Three minimal, audited draft skills are proposed under `docs/proposed_skills/` for owner review only (no automatic installation or activation):

| Proposed Skill | Draft Path | Purpose | Status |
| --- | --- | --- | --- |
| `virtuoso-source-audit` | `docs/proposed_skills/virtuoso-source-audit/SKILL.md` | Repeatable line-by-line source, secret, dependency, and offline reproduction audit checklist | Draft only (NOT activated) |
| `virtuoso-authority-security` | `docs/proposed_skills/virtuoso-authority-security/SKILL.md` | Enforce read-only brokerage boundaries, deterministic LLM authority, fail-closed equity, and egress controls | Draft only (NOT activated) |
| `virtuoso-checkpoint` | `docs/proposed_skills/virtuoso-checkpoint/SKILL.md` | Generate evidence-backed `CHECKPOINT.md` with exact SHAs, test logs, rollback plan, and stop-gate checks | Draft only (NOT activated) |

### Planned Skills for Later Phases (Not Drafted in Phase 01)
- Phase 02: `virtuoso-data-integrity` (point-in-time schemas, DuckDB/Parquet provenance, OPRA/feed quality checks)
- Phase 03: `virtuoso-quant-verification` (QuantLib Black-Scholes/American pricing & Greeks cross-checks)
- Phase 04: `virtuoso-replay-backtest` (executable bid/ask fills, 5/15/30/60s delay stress tests, assignment/expiry)
- Phase 08+: `virtuoso-model-benchmark`, `virtuoso-fault-testing`, `virtuoso-release-audit`

---

## 4. Connector & MCP Governance Posture

| Connector / Integration | Repo Config Location | Phase 00/01 Access Used | Production Authority Posture |
| --- | --- | --- | --- |
| GitHub (`Asentxia/quant-options`) | Sandbox `gh` CLI (`Adaptive-Liquidity`) | Read-only clone & repo metadata check only; zero push/merge | Owner approval required for any remote write/push/PR/visibility change |
| SnapTrade Personal API | `broker_snaptrade.py` | None (offline mocks only) | Strictly read-only (`connection_type="read"` + `ReadOnlySnapTradeClient` proxy) |
| Moomoo OpenAPI CLI | `engine.py`, `.cursor/mcp.json` | None (offline mocks only) | Strictly read-only via `READ_ONLY_MOOMOO_COMMANDS` allowlist |
| Unusual Whales API | `uw_client.py` | None (offline mocks only; public docs fetched) | Read-only market data; outputs tagged `is_estimate=True` |
| Yahoo / Google News RSS | `news_feed.py` | None (offline mocks only) | Untrusted public text; read-only |
| Gemini / Local Ollama | `ai_router.py` | None (offline mocks only) | Opt-in explanation only (`allow_llm=False` default); cannot alter `state` or `kill_price` |
| GCP Firestore / BigQuery | `live_check.py` | None | Disabled by default (`--enable-gcp` + `GOOGLE_CLOUD_PROJECT` required) |
| ntfy.sh / Telegram | `notifier.py` | None | Outbound notifications only; suppressible via `VIRTUOSO_DISABLE_EXTERNAL_ALERTS=1` |
| Manus Platform Connectors / Project Skills | N/A | Zero added/activated | Manus Project Skills kept empty; no new connectors requested in Phase 00/01 |

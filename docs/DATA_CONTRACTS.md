# Virtuoso — Phase 02 Data Contracts & Storage Implementation Specification

**Status:** PROPOSED — Phase 02 Step 1 (typed contracts and tests) is authorized. Storage and ingestion implementation remain gated on successful contract validation and resolution of the material decisions in §16. This document is a specification, not a claim of implemented capability.  
**Version:** 0.2 (2026-12-07), reconciled with the owner-approved architecture decisions and DeepSeek Harness validation findings.  
**Baseline:** `main` at `d9b3a7527c671bfa47711b97393a35c70a8d8197`; development branch `manus/virtuoso-foundation`.

---

## 1. Scope and Non-Goals

**In scope (specified here):** versioned typed market-data contracts; instrument and options contract reference metadata; quote validation, freshness and synchronization; point-in-time timestamps and provenance; DuckDB/Parquet historical research storage; SQLite transactional state ownership; provider adapter interfaces; synthetic fixtures and acceptance tests; missing-data and failure-recovery behavior.

**Out of scope for Phase 02:** live vendor connections, live broker reads, LLM/cloud integration, strategy or risk-policy changes, execution of any kind, and economic profitability claims. Phase 02 must not weaken existing tests or risk thresholds.

**Dependency policy:** use the existing Pydantic v2 (`pydantic>=2.7.0`), NumPy and Pandas. The only proposed new runtime dependency is `duckdb` for Parquet I/O and local analytical queries; avoid `pyarrow` unless a measured need appears. Packaging migration to `pyproject.toml` + `uv.lock` is part of Phase 02 implementation, not this specification.

---

## 2. Normative Rules

| ID | Rule |
| --- | --- |
| R-1 | All contracts are versioned Pydantic v2 models with `schema_version: Literal[...]`; unknown versions are rejected, never coerced. |
| R-2 | Prices and money are signed 64-bit integers in **micro-USD** (`1 USD = 1_000_000`); no floats in ledger or quote fields. |
| R-3 | Multipliers, exercise style, settlement and deliverables are **reference metadata**, never inferred from an OCC symbol or vendor display string. Unknown remains `null`/`unknown` and fails closed for sizing and valuation. |
| R-4 | All timestamps are timezone-aware UTC; naive datetimes are rejected. `source_event_utc`, `publication_utc`, `received_utc` and `ingested_utc` are distinct fields; receipt time never substitutes for unknown event time. |
| R-5 | Point-in-time joins use only observations known at `as_of_utc`: `received_utc <= as_of_utc` and, when known, `publication_utc <= as_of_utc`. Future or impossible timestamps are quarantined as `invalid`. |
| R-6 | A crossed, locked-inconsistent, negative, non-finite or otherwise invalid quote is `invalid`; it is never silently repaired or forward-filled. |
| R-7 | Missing, stale, partial, delayed and estimated data carry explicit quality flags; required inputs that are unavailable produce `DATA_UNAVAILABLE`, never a fabricated default. |
| R-8 | The research store is write-once partitioned Parquet with manifests; corrections create new records that supersede prior event IDs. Existing partitions are never overwritten in place. |
| R-9 | SQLite state has exactly one writer process per database file; no network-shared database files. WAL mode and `busy_timeout` are validated on the actual filesystem. |
| R-10 | Every adapter exposes read-only capabilities only. No order, cancel, exercise or transfer method exists in any interface, including broker adapters. |
| R-11 | Adapter failures return typed degraded/unavailable results, never an empty collection that is indistinguishable from "no data". |
| R-12 | Fixtures are synthetic, deterministic and sanitized; no licensed or live market data is committed to Git. |

---

## 3. Proposed Module Layout

```
virtuoso/
  contracts/
    v1/
      common.py          # envelope, IDs, units, quality enums, timestamps
      instruments.py     # InstrumentDefinitionV1, OptionContractReferenceV1
      observations.py    # QuoteV1, TradeV1, BarV1, OptionChainSnapshotV1
      broker.py          # BrokerBalanceV1, BrokerPositionV1, BrokerFillV1
      decisions.py       # RiskVerdictV1, DecisionV1, ExplanationV1
      health.py          # ProviderHealthV1, DataQualityReportV1
  data/
    reference.py         # reference metadata registry + OCC parse/join
    validation.py        # numeric, quote, freshness, synchronization checks
    store_parquet.py     # immutable partitions + manifests (DuckDB)
    state_sqlite.py      # single-writer state, migrations, backup/restore
    adapters/
      base.py            # read-only Protocol definitions
      synthetic.py       # deterministic fixture adapter
tests/
  fixtures/phase02/      # sanitized JSON fixtures
  test_phase02_*.py      # contract, storage and failure tests
```

Implementation is additive: existing modules (`engine.py`, `risk_memory.py`, `broker_snaptrade.py`) keep working until their call sites are migrated behind tests. No module rewrite is authorized by this specification.

---

## 4. Contract Catalog (V1)

### 4.1 Common envelope

| Field | Type | Rules |
| --- | --- | --- |
| `event_id` | `str` | Stable unique ID; deduplication key. |
| `instrument_id` | `str` | Opaque stable ID; never parsed for semantics. |
| `provider_id` | `str` | Adapter/vendor identity. |
| `source_event_utc` | `datetime \| None` | Exchange/event time if supplied; `None` means unknown. |
| `publication_utc` | `datetime \| None` | Vendor publication/availability time if supplied. |
| `received_utc` | `datetime` | Local receipt time; required, timezone-aware. |
| `ingested_utc` | `datetime` | Store write time; set by the writer. |
| `sequence` | `int \| None` | Provider sequence when available. |
| `schema_version` | `Literal["1"]` | Reject unknown versions. |
| `quality` | `Literal["verified","delayed","stale","partial","estimated","invalid","unknown"]` | Set by validation, not trusted from input. |
| `flags` | `list[str]` | Machine-readable reasons (`publication_time_unknown`, `crossed`, `future_timestamp`, ...). |
| `raw_payload_sha256` | `str \| None` | Hash of the retained raw record when permitted. |

### 4.2 Instrument definition and option reference

`InstrumentDefinitionV1` fields: `instrument_id`, `underlying_id`, `product_type` (`equity|etf|index|option|future|vol_index`), `symbol`, `vendor_ids: dict[str,str]`, `currency`, `expiry_utc: datetime | None`, `strike_microusd: int | None`, `right: Literal["call","put"] | None`, `multiplier: Decimal | None`, `exercise_style: Literal["american","european","other","unknown"]`, `settlement: Literal["physical","cash","other","unknown"]`, `deliverable: DeliverableV1 | Unknown`, `valid_from_utc`, `valid_to_utc: datetime | None`, `metadata_source`, `metadata_version`, `metadata_sha256`.

`OptionContractReferenceV1` is the authoritative join target for option semantics: `occ_symbol`, `instrument_id`, `multiplier`, `exercise_style`, `settlement`, `deliverable`, `expiry_utc`, `strike_microusd`, `right`, `standard_or_adjusted`, `reference_source` (OCC/exchange product specification or licensed vendor), `reference_as_of_utc`, `reference_sha256`.

### 4.3 Observations

- `QuoteV1`: `bid_microusd`, `ask_microusd`, `bid_size_contracts`, `ask_size_contracts`, `venue_or_nbbo`, `condition`, `scope` (`consolidated|venue|indicative|unknown`), `quote_time_utc` (source quote time if known), plus envelope.
- `TradeV1`: `price_microusd`, `size_units`, `venue`, `conditions`, `trade_time_utc`, plus envelope.
- `BarV1`: `interval_start_utc`, `interval_end_utc`, `open/high/low/close_microusd`, `volume_units: int | None`, `finality` (`provisional|closed|corrected`), `adjustment` (`raw|split_adjusted|other`), `source_revision`.
- `OptionChainSnapshotV1`: `underlying_instrument_id`, `snapshot_id`, `as_of_utc`, `watermark_utc`, `contracts: list[QuoteV1]`, `definition_version`, `complete: bool`, `missing_contracts: list[str]`.

### 4.4 Broker observations (read-only)

`BrokerBalanceV1` (`account_id`, `currency`, `cash_microusd`, `equity_microusd | None`, `buying_power_microusd | None`, `source_utc`, `received_utc`, `coverage: complete|partial`, `provider`), `BrokerPositionV1` (`account_id`, `instrument_id`, `quantity: Decimal`, `average_cost_microusd | None`, `market_value_microusd | None`, `source_utc`, `received_utc`, `stale: bool`, `owner_thesis: str | None`), `BrokerFillV1` (`fill_id`, `account_id`, `instrument_id`, `side`, `quantity`, `price_microusd`, `fees_microusd`, `executed_utc`, `source_utc`).

### 4.5 Decisions and health

`RiskVerdictV1`: `decision_id`, `policy_version`, `eligibility` (`candidate|no_trade|data_unavailable|risk_blocked|unknown`), `reason_codes`, `inputs_hash`, `evaluated_at_utc`, `data_quality`. `DecisionV1` and `ExplanationV1` follow the approved architecture sketch (03_ARCHITECTURE_STACK §3) and keep AI disagreement separate from authoritative fields.

`ProviderHealthV1`: `provider_id`, `state` (`healthy|degraded|unavailable|unknown`), `checked_at_utc`, `last_success_utc | None`, `consecutive_failures`, `latency_ms_p50/p95 | None`, `reason_codes`. `DataQualityReportV1`: row counts, time ranges, missing intervals, duplicate rate, invalid/crossed quote rate, quote age percentiles, metadata coverage, revisions.

---

## 5. Units and Serialization

- Micro-USD integer prices: `731.00 USD -> 731_000_000`. Strike `150.000 -> 150_000_000`.
- Option premium is **per underlying share**; contract cash value = `premium_microusd × multiplier × contracts`. Never conflate premium per share with total contract amount.
- `multiplier: Decimal` serialized as a string (e.g., `"100"`, `"105"`); never defaulted. Fractional or non-standard deliverables are explicit structures, not assumed.
- Quantities: `Decimal` serialized as string, finite, bounded scale (≤ 9 dp); options quantities are integer contracts.
- JSON serialization uses RFC 3339 UTC with `Z`; no epoch floats. Decimal values are strings, not floats.
- Fixed-point overflow is checked; out-of-range values fail validation rather than wrap.

---

## 6. Instrument and Options Contract Reference Metadata

### 6.1 OCC symbol is a symbol, not a contract definition

The existing `parse_occ_symbol()` in `broker_snaptrade.py` extracts only symbol-encoded fields: root, expiry (YYMMDD), right (C/P), and strike (8 digits, 3 implied decimals), plus derived display labels. It does **not** and must not return multiplier, exercise style, settlement or deliverable.

**Normative rule (R-3):** no code path may assign `multiplier=100`, `exercise_style="american"`, `settlement="physical"` or a deliverable solely because an OCC symbol parsed successfully. Those values are joined from `OptionContractReferenceV1` records sourced from official OCC/exchange product specifications or a licensed instrument-definition feed, with `reference_source`, `reference_as_of_utc` and hash retained.

If the reference record is missing, stale beyond policy, or conflicts with the symbol-derived fields, the contract is `reference_status="unknown"` and any sizing/valuation path returns `DATA_UNAVAILABLE` (or `RISK_BLOCKED` where policy requires). Adjusted contracts (special dividends, splits, mergers) may have multipliers such as 105 or 110 and non-standard deliverables; these must be represented explicitly.

### 6.2 Reference registry

`data/reference.py` provides an immutable, versioned registry (initially a JSON/Parquet fixture file) with lookup by `occ_symbol` and `instrument_id`. Lookups are point-in-time: the record with the latest `reference_as_of_utc <= as_of_utc` wins; expired records do not silently carry forward. Registry writes are append-only version files; existing versions are never edited.

### 6.3 Session and expiry time semantics

Expiry dates are calendar dates in America/New_York; expiration/settlement timing (AM/PM, last trading day, exercise cutoffs) is product-specific reference metadata, not derived from the symbol. DTE is computed from the exchange session date in America/New_York, never from local `date.today()`; the existing parser's local-date DTE is a Phase 02 migration item.

**Approved pricing/time requirements (Phase 03 acceptance):** use exact contract-specific expiration timestamps, not a date rounded to a session close; use instrument-specific exercise style (American for equity/ETF options; European for index options only where the product specification says so) from `OptionContractReferenceV1`; apply one documented year-fraction convention per model (e.g., ACT/365F calendar time or trading time) consistently and test it across DST, holidays and early closes. **Never arbitrarily clamp a 0DTE expiration to one day.** QuantLib reference cases and finite-difference cross-checks must validate European and American prices/Greeks within predeclared tolerances. The `engine.py:734` five-minute remaining-session floor is a display/reachability concern to replace with explicit session-closed handling; it is not an expiration timestamp and is not a one-day clamp.

---

## 7. Quote Validation, Freshness and Synchronization

### 7.1 Validation

A quote is `invalid` when any of the following holds: bid/ask missing where required, negative, non-finite, bid > ask, sizes negative, currency mismatch, timestamp naive/impossible, or condition indicates a non-executable/indicative quote used as if executable. Zero bid is valid (recorded as zero) but is not an executable sale price; zero ask with nonzero bid is invalid. Invalid quotes are retained for audit with `quality="invalid"` and are never used for fills, marks or candidate eligibility.

### 7.2 Freshness policy

`FreshnessPolicyV1` is a versioned configuration (not hard-coded): `max_quote_age_ms` per asset class and session state, `max_bar_age_ms` for closed bars, `clock_skew_tolerance_ms`, and `stale_action` (`reject|mark_partial`). Proposed starting values for tests only — owner approval required before live use:

| Input | Regular session (proposed) | Outside session |
| --- | --- | --- |
| Underlying quote | 5,000 ms | snapshot mode only |
| Option quote | 10,000 ms | snapshot mode only |
| Closed bar | interval end + 60,000 ms | same |

Age is `received_utc - source_event_utc` when source time is known; otherwise the quote is `stale`/`unknown` and cannot satisfy a required-input check. Staleness is evaluated at the decision's `as_of_utc` using an injected clock; tests use a fixed clock.

### 7.3 Synchronization

Cross-leg and underlying/option comparisons require the same `snapshot_id` or a max skew ≤ `max_cross_leg_skew_ms` (proposed 1,000 ms), compatible scopes, and no invalid leg. Otherwise the snapshot is `synchronized=false`, and any net mark or multi-leg scenario is marked `unpriced`/`partial` rather than computed from mismatched times. No assumption of complex net-order fills is permitted.

---

## 8. Point-in-Time Timestamps and Provenance

Every observation records `source_event_utc`, `publication_utc`, `received_utc`, `ingested_utc` (nullable only where genuinely unknown, with flags). The PIT query predicate is:

```sql
eligible = (received_utc <= :as_of_utc)
       AND (publication_utc IS NULL OR publication_utc <= :as_of_utc)
       AND quality NOT IN ('invalid')
```

Rows with `source_event_utc > received_utc + clock_skew_tolerance` are quarantined as `future_timestamp`; rows with `publication_utc < source_event_utc` are flagged as suspicious. Revisions use `supersedes_event_id`; the resolver returns the latest eligible revision and never mutates the original row.

Provenance per stored record/batch: provider, endpoint/feed, request parameter hash, schema version, raw payload SHA-256, license scope tag (`internal_research`, `vendor_restricted`, ...), retrieval time, and ingestion code version. Raw and normalized forms are retained where the license permits; otherwise only the normalized record plus hash is kept, and the manifest records the restriction.

---

## 9. DuckDB/Parquet Research Store

**Layout (write-once):**

```
research_store/v1/
  dataset=quotes/product=SPY/year=2026/month=12/day=07/part-<batch>.parquet
  dataset=bars/product=SPY/...
  dataset=option_quotes/root=SPY/...
  dataset=instrument_definitions/version=<sha>/part.parquet
  _manifests/<batch_id>.json
  _corrections/<batch_id>.parquet
```

**Manifest fields:** `batch_id`, `dataset`, `schema_version`, `provider`, `source_time_min/max_utc`, `received_time_min/max_utc`, `row_count`, `partition_paths`, `file_sha256`, `instrument_definition_version`, `license_scope`, `created_at_utc`, `code_version`, `duplicate_count`, `invalid_count`.

**Rules:** existing `part-*.parquet` files are never overwritten; a new ingestion batch creates new files. Deduplication is by `event_id` (latest eligible revision wins), with duplicate counts recorded. Queries run through DuckDB in read-only mode against the local store; no cloud upload. Retention and deletion require owner approval and a manifest record; backup is a verified copy with hashes. File hashes detect change relative to a trusted manifest anchor; they are not a claim of immutability or tamper-proofing.

---

## 10. SQLite Transactional State Ownership

- One writer process per database file, enforced by a lock file/`BEGIN IMMEDIATE`; readers use separate connections. WAL mode and `busy_timeout=5000` validated on the actual filesystem (Windows and Linux).
- Tables: `schema_migrations(version, applied_at_utc, checksum)`, `positions`, `balances`, `fills`, `decisions`, `alerts`, `owner_theses`, `sync_runs`. Position rows keep broker/account identity, source timestamp, `stale`/`partial` coverage flags and owner thesis; a missing account is never treated as empty/closed.
- Migrations are additive, idempotent and checksummed; each migration is tested on a copy of a fixture database before use. No destructive migration without owner approval.
- Backup uses SQLite's supported backup API or `VACUUM INTO` to a separate file, followed by `PRAGMA integrity_check` on the backup and a restore drill into a temporary database. An arbitrary copy of a live database is not an accepted backup.
- Decision and alert records are immutable (new version on correction); alert delivery attempts are recorded separately and are idempotent by stable decision ID.
- **Connection lifecycle (Phase 01 correction `FINDING-261207-01`):** `_conn()` opens and initializes a connection and closes it if initialization fails; `_connection()` commits on success, rolls back on any exception, and closes in `finally`; `_ClosingConnection.__exit__` preserves base commit/rollback semantics and closes after context exit. `PRAGMA synchronous=NORMAL` is preserved and asserted, not downgraded. Direct `_conn()` callers remain responsible for closing; internal call sites use `_connection()`.

---

## 11. Data-Provider Adapter Interfaces

```python
class MarketDataAdapter(Protocol):
    provider_id: str
    capabilities: AdapterCapabilities  # declared, validated at startup
    def health(self) -> ProviderHealthV1: ...
    def fetch_quotes(self, request: QuoteRequestV1) -> ObservationBatchV1[QuoteV1]: ...
    def fetch_bars(self, request: BarRequestV1) -> ObservationBatchV1[BarV1]: ...
    def fetch_option_chain(self, request: ChainRequestV1) -> OptionChainSnapshotV1: ...
    def fetch_instrument_definitions(self, request: DefinitionRequestV1) -> ObservationBatchV1[InstrumentDefinitionV1]: ...

class BrokerReadAdapter(Protocol):
    provider_id: str
    def fetch_balances(self) -> ObservationBatchV1[BrokerBalanceV1]: ...
    def fetch_positions(self) -> ObservationBatchV1[BrokerPositionV1]: ...
    def fetch_fills(self, since_utc: datetime) -> ObservationBatchV1[BrokerFillV1]: ...
```

No order, cancel, exercise, transfer or account-mutation method appears in any interface. Capability declarations are checked at startup; a requested capability the adapter does not declare raises a typed error. Adapters own timeouts (bounded), bounded retries with exponential backoff and jitter, rate-limit awareness, and a circuit-breaker state surfaced through `health()`. Empty results and failures are distinct: `ObservationBatchV1` carries `status` (`ok|partial|unavailable`) and `reason_codes`.

---

## 12. Synthetic Fixtures and Acceptance Tests

Fixtures live under `tests/fixtures/phase02/`, are hand-written JSON with a fixed clock, and contain no real holdings or licensed data. Planned cases:

| ID | Fixture / test | Acceptance criterion |
| --- | --- | --- |
| T1 | Contract round-trip and unknown version | Valid payload round-trips byte-stable; `schema_version="2"` rejected. |
| T2 | OCC parse + reference join | Parser returns no multiplier/style/settlement; adjusted contract `multiplier="105"` comes only from reference; missing reference blocks sizing with `DATA_UNAVAILABLE`. |
| T3 | Quote validation | Crossed, negative, NaN/Inf, zero-ask, naive timestamps are `invalid`; zero bid retained as valid but non-executable. |
| T4 | Freshness | Fresh/stale boundary at exactly the threshold; unknown source time cannot satisfy required-input check. |
| T5 | Cross-leg sync | Skew above threshold sets `synchronized=false`; no net mark computed. |
| T6 | PIT join | Future `publication_utc` excluded; `source_event_utc` in the future quarantined; unknown publication flagged. |
| T7 | Duplicate/reorder/correction | Duplicate `event_id` idempotent; out-of-order revision resolves to latest eligible; original row unchanged. |
| T8 | Parquet round-trip | DuckDB read equals written rows; manifest hash matches; existing partition is never overwritten; correction batch supersedes. |
| T9 | SQLite state | Migration idempotency; single-writer contention fails fast; backup + `integrity_check` + restore drill pass; partial account preserved as stale. |
| T10 | Adapter failure | Timeout, retry exhaustion and rate-limit produce typed `unavailable/degraded`, never silent empty; circuit breaker recovers after success. |
| T11 | Session/timezone | DST transition and 13:00 ET early close assign correct session; local `date.today()` DTE is replaced by ET session date. |
| T12 | Leakage scan | CI secret scan and fixture check find no credentials, real holdings or licensed data. |
| T13 | Cross-platform | Windows and Linux path/DB tests pass in CI (workflow activation requires owner approval). |

Tests use the existing `unittest` baseline initially; Pytest/Hypothesis are adoption candidates only if they add measured value. Every test asserts failure behavior as well as success, and no test replaces a failing assertion with a weaker one.

---

## 13. Missing-Data and Failure-Recovery Behavior

- **State machine:** `observed -> validated | rejected`; `validated -> snapshot -> scored`; degraded transitions (`degraded`, `resync_required`) are explicit and logged.
- **Gaps/disconnects:** mark affected feeds stale, invalidate dependent new candidates, retain last-known values visibly stale, reconnect with bounded backoff, resynchronize, and resume only after required observations are fresh and reconciled.
- **Partial broker data:** preserve prior positions marked `stale`/`partial`; never infer an account is empty or closed.
- **Crash recovery:** SQLite WAL + integrity check on startup; Parquet batches are only visible after their manifest is fully written (write manifest last, atomically); incomplete batches are quarantined, not queried.
- **Clock skew/DST:** injected clock, UTC storage, exchange-calendar session attribution; invalid timestamps quarantined.
- **Bounded resources:** finite retries, deadlines, queue limits and backpressure; overload returns typed `degraded` rather than unbounded waiting.
- **No silent fallback:** missing required inputs produce `DATA_UNAVAILABLE`/`UNKNOWN`; no fabricated equity, quote, multiplier or fill.

---

## 14. Packaging, Dependencies and CI Plan

1. Migrate to `pyproject.toml` + `uv.lock` with documented Python version and Windows/Linux support matrix; keep `requirements.lock.txt` as the Phase 00/01 reproducibility artifact until the migration is verified.
2. Add `duckdb` pinned in the lockfile (proposed; verify version/license and Parquet behavior in tests). Do not add `pyarrow`, cloud SDKs, ML frameworks or new vendor SDKs in Phase 02.
3. CI (committed only after owner approval to activate remote workflows): offline fixtures, Ruff/type checks, unit tests, secret scan, dependency audit; no credentials, no network, no broker access.
4. Compare baseline vs migrated test results; hard-coded `sys.path` hacks are not an accepted final structure.

---

## 15. Implementation Sequence and Rollback

1. Add `contracts/v1` models + round-trip/version tests (no behavior change).
2. Add reference registry + OCC join tests (T2), including adjusted multipliers and unknown blocking.
3. Add validation/freshness/synchronization functions with injected clock (T3–T5).
4. Add PIT resolver and correction handling (T6–T7).
5. Add Parquet writer/manifest + DuckDB read tests (T8).
6. Add SQLite migrations, backup/restore and single-writer tests (T9).
7. Add adapter Protocol + synthetic adapter failure tests (T10–T11).
8. Add `pyproject.toml`/`uv.lock` and offline CI config; activate only with approval.

Each step is a separate reviewable commit; existing modules remain the runtime path until their call sites are migrated behind tests. Rollback is `git revert` of the additive commits or keeping the feature flag/call-site switch off; no destructive migration is performed. Production/live data migration requires a backup-tested plan and owner approval.

---

## 16. Decision Reconciliation (Approved vs Outstanding)

### 16.1 Approved architectural decisions (2026-12-07)

| Decision | Approved direction | Specification impact |
| --- | --- | --- |
| Storage | SQLite WAL + embedded DuckDB + partitioned Parquet | §9 and §10; DuckDB is the only proposed new runtime dependency; no cloud store. |
| Pricing | Instrument-specific European/American models with QuantLib reference validation | §6.3; Phase 03 acceptance; no single European model applied to all US options. |
| Market data | Provider-neutral modular ingestion | §11 adapter Protocols; no vendor SDK in the contract layer. |
| Execution | Absolute prohibition on live and paper brokerage orders | R-10 and §11; no order method exists in any interface. |
| Database lifecycle | Explicit connection ownership, closure and recovery | §10; Phase 01 `FINDING-261207-01` fix and lifecycle tests. |

These decisions resolve the corresponding architecture direction; they do **not** approve freshness thresholds, licensing, retention, reference-data sources, CI activation or the initial universe.

### 16.2 Outstanding decisions — owner approval required

1. Approve the proposed freshness thresholds (underlying 5 s, options 10 s, cross-leg 1 s) or provide policy values before live use.
2. Confirm research-store retention and the license scope for any future vendor data; no upload to cloud/LLM is approved.
3. Confirm the authoritative source/licensing for `OptionContractReferenceV1` records (OCC/exchange product specs vs licensed vendor feed) before real metadata is imported.
4. Confirm whether CI workflow activation (GitHub Actions) is approved; until then CI config remains uncommitted/disabled.
5. Confirm the initial universe (SPY/QQQ first) and whether Pytest/Hypothesis adoption is desired.
6. Confirm the exact expiration/settlement timestamp convention per product family (including AM/PM settlement and early closes) before real pricing data is used; Phase 03 will encode and test the approved convention.

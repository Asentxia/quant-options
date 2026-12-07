# ADVERSARIAL QUANTITATIVE, SECURITY & STRUCTURAL FINDINGS

## Status Overview

- **Active Findings**: 2
- **Under Investigation**: 0
- **Resolved**: 0
- **Audit Target**: `manus/virtuoso-foundation` (PR #1 @ `a4b8c8c159bd0c943b233b43eb6dea99bcb5dc8d`)
- **Reviewer**: DeepSeek (Independent Quantitative Engineering & Validation Specialist)

---

## Registered Findings

### [FINDING-261207-01] Windows SQLite Connection Handle Leak During In-Process Operations & Test Teardown
- **Severity**: MEDIUM (Blocks clean test runs and teardown on Windows; causes process file lock contention)
- **Affected Files & Lines**:
  - `risk_memory.py#L144-L150` (`_conn()` helper)
  - `tests/test_phase01_foundation.py#L190-L200` (`TestRiskMemoryFailClosed.tearDown`)
- **Category**: Concurrency & Resource Leak / OS File Locking
- **Reproducible Evidence**:
  - Executed command in PR #1 worktree:
    ```cmd
    set PYTHONPATH=D:\virtuoso-deepseek\review-pr1
    D:\virtuoso-deepseek\venv\Scripts\pytest.exe -v D:\virtuoso-deepseek\review-pr1\tests\test_phase01_foundation.py -k test_tilt_guardrails
    ```
  - Observed traceback:
    ```
    PermissionError: [WinError 32] The process cannot access the file because it is being used by another process: 'D:\\virtuoso-deepseek\\tmp...\\diary.db'
    During handling of the above exception, another exception occurred:
    ...
    self._tmp.cleanup()
    ```
- **Root Cause**:
  In `risk_memory.py`, `with _conn() as con:` is used across `log_decision`, `log_trade`, and `check_tilt_guardrails`. In standard Python `sqlite3`, using a connection as a context manager (`with con:`) only manages **transactions** (`commit`/`rollback`); it **never closes** the connection or releases the OS file handle. On Windows (unlike POSIX), unclosed file handles hold mandatory file locks, preventing file deletion, directory cleanup, or concurrent process file replacements.
- **Expected Behavior**:
  SQLite connections must be cleanly closed (`con.close()`) upon exiting context, ensuring deterministic file handle release on all platforms.
- **Impact**:
  - `test_phase01_foundation.py` fails on Windows during `self._tmp.cleanup()`.
  - In production, running multiple long-lived threads or daemons with unclosed connections leads to file handle accumulation, Windows file locking errors, and potential database corruption during atomic backup or file rotations.
- **Proposed Correction**:
  Update `_conn()` in `risk_memory.py` to yield a connection and guarantee closure using `contextlib.contextmanager`:
  ```python
  import contextlib

  @contextlib.contextmanager
  def _conn():
      DB_PATH.parent.mkdir(parents=True, exist_ok=True)
      con = sqlite3.connect(DB_PATH, timeout=5.0)
      con.row_factory = sqlite3.Row
      con.execute("PRAGMA journal_mode=WAL")
      con.execute("PRAGMA busy_timeout=5000")
      con.execute("PRAGMA synchronous=NORMAL")
      try:
          with con:  # transaction context
              yield con
      finally:
          con.close()
  ```
- **Reference Regression Test**:
  `validation/deepseek/tests/test_risk_memory_sqlite_cleanup.py`

---

### [FINDING-261207-02] Options Pricing Calibration Defect: Arbitrary 1-Day Expiration Clamping & Uniform European Pricing on American Equity Options
- **Severity**: HIGH (Quantitative Model Inaccuracy / 0DTE Boundary Distortion)
- **Affected Files & Lines**:
  - `engine.py` (Derivative pricing routines and implied volatility solver)
  - `docs/DATA_CONTRACTS.md#L45-L68` (Section 16 Owner Decision #2)
- **Category**: Mathematical Defect / 0DTE Boundary Distortion
- **Observed Behavior**:
  1. Time to expiration ($T$) for zero-DTE options was historically clamped to an arbitrary floor (e.g. $T = 1/365$ or $0.5/365$), creating artificial volatility spikes and mispricing intraday decay in the final hours/minutes before the 16:00 ET close.
  2. European Black-Scholes / Black-76 formulas are applied uniformly across SPY, QQQ, and single-stock equity options without accounting for early exercise premiums (American exercise style), discrete dividend drops, or cost of carry nuances.
- **Expected Behavior**:
  1. Use exact intraday fraction-of-day time-to-expiration ($T = \text{seconds\_to\_close} / (365.25 \times 86400)$ or trading-hours normalized $T_{\text{trading}} = \text{minutes\_to\_close} / (252 \times 390)$).
  2. Maintain strict separation between European index contracts (e.g. SPX/NDX priced via Black-76) and American equity/ETF contracts (e.g. SPY/QQQ/AAPL priced via Barone-Adesi-Whaley, Bjerksund-Stensland, or Binomial/QuantLib references).
  3. Validate implied volatility inversion against non-arbitrage bounds (Call price $\ge \max(0, S_t - K e^{-rT})$).
- **Impact**:
  Severe misestimation of Gamma ($\Gamma$) and Delta ($\Delta$) near expiration (0DTE), skew distortion during final 60m pin risk windows, and incorrect hedging or kill-price calculations.
- **Proposed Correction**:
  Adopt instrument-specific pricing with QuantLib as the independent numerical reference; validate closed-form approximations against QuantLib American pricing engines; forbid arbitrary $T$ clamping.
- **Reference Validation Suite**:
  `validation/deepseek/tests/test_quantitative_greeks_reference.py`

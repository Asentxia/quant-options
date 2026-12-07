# TEST EXECUTION & EMPIRICAL EVIDENCE

- **Test Framework**: `pytest 9.2.0` (Python 3.12.14)
- **Virtual Environment**: `D:\virtuoso-deepseek\venv`
- **Execution Date**: `2026-12-07`

---

## 1. Baseline Test Suite Execution

### Command
```cmd
set PYTHONPATH=D:\virtuoso-deepseek\repo
D:\virtuoso-deepseek\venv\Scripts\pytest.exe -v D:\virtuoso-deepseek\repo\tests
```

### Execution Output & Evidence
```
============================= test session starts =============================
platform win32 -- Python 3.12.14, pytest-9.2.0, pluggy-1.7.0 -- D:\virtuoso-deepseek\venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: D:\virtuoso-deepseek
plugins: anyio-4.16.0
collecting ... collected 6 items

repo/tests/test_broker_snaptrade.py::TestBrokerSnaptrade::test_merge_positions_preserves_kill_price_and_thesis PASSED [ 16%]
repo/tests/test_broker_snaptrade.py::TestBrokerSnaptrade::test_normalize_balance_v2_live_robinhood_shape PASSED [ 33%]
repo/tests/test_broker_snaptrade.py::TestBrokerSnaptrade::test_normalize_balance_v2_nullable_fields_and_multicurrency PASSED [ 50%]
repo/tests/test_broker_snaptrade.py::TestBrokerSnaptrade::test_parse_occ_symbol_fractional_strike PASSED [ 66%]
repo/tests/test_broker_snaptrade.py::TestBrokerSnaptrade::test_parse_occ_symbol_standard PASSED [ 83%]
repo/tests/test_broker_snaptrade.py::TestBrokerSnaptrade::test_partial_failure_retains_working_account PASSED [100%]

============================== 6 passed in 0.03s ==============================
```

### Verdict: PASS
All 6 baseline tests in `tests/test_broker_snaptrade.py` pass cleanly within the isolated virtual environment without warnings or skips.

---

## 2. Environment Isolation Verification

### Original Reference Workspace Check
- Command: `git -C C:\DEV\options-copilot status`
- Output: `On branch main. Your branch is up to date with 'origin/main'. nothing to commit, working tree clean.`
- Integrity: Verified read-only preservation.

### Dedicated Workspace Check
- Command: `git -C D:\virtuoso-deepseek\repo status`
- Output: `On branch deepseek/virtuoso-validation. Untracked files: validation/`
- Current Commit: `d9b3a7527c671bfa47711b97393a35c70a8d8197`

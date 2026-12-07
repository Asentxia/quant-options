"""Phase 01 correction: SQLite connection lifecycle regression tests.

Covers FINDING-261207-01: connections must close on success, exceptions,
commit/rollback failures and initialization failures, while preserving
transaction semantics and the existing durability setting.
"""
from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import risk_memory


class TestSqliteConnectionLifecycle(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_db_path = risk_memory.DB_PATH
        risk_memory.DB_PATH = Path(self._tmp.name) / "diary.db"

    def tearDown(self) -> None:
        risk_memory.DB_PATH = self._old_db_path
        self._tmp.cleanup()

    def _count_open_db_descriptors(self) -> int:
        fd_dir = "/proc/self/fd"
        if not os.path.isdir(fd_dir):
            self.skipTest("/proc/self/fd is unavailable on this platform")
        count = 0
        for name in os.listdir(fd_dir):
            try:
                target = os.readlink(os.path.join(fd_dir, name))
            except OSError:
                continue
            if "diary.db" in target:
                count += 1
        return count

    def _insert_trade(self, con: sqlite3.Connection) -> None:
        con.execute(
            "INSERT INTO trades (ts_utc, day_mst, day_et, ticker, contract, action, qty, price, pnl_usd, notes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("2026-12-07T15:00:00+00:00", "2026-12-07", "2026-12-07", "SPY", "TEST", "BUY", 1, 1.0, 0.0, "fixture"),
        )

    def test_context_exit_commits_then_closes(self) -> None:
        con = risk_memory._conn()
        with con:
            self._insert_trade(con)
            self.assertTrue(con.in_transaction)
        with self.assertRaises(sqlite3.ProgrammingError):
            con.execute("SELECT 1")

        with risk_memory._connection() as check:
            count = check.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
        self.assertEqual(count, 1)

    def test_connection_helper_rolls_back_and_closes_on_exception(self) -> None:
        with self.assertRaises(RuntimeError):
            with risk_memory._connection() as con:
                self._insert_trade(con)
                raise RuntimeError("forced failure after insert")

        with self.assertRaises(sqlite3.ProgrammingError):
            con.execute("SELECT 1")

        with risk_memory._connection() as check:
            count = check.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
        self.assertEqual(count, 0)

    def test_initialization_failure_closes_connection(self) -> None:
        fake = MagicMock()
        fake.execute.side_effect = sqlite3.OperationalError("initialization failed")
        with patch("risk_memory.sqlite3.connect", return_value=fake):
            with self.assertRaises(sqlite3.OperationalError):
                risk_memory._conn()
        fake.close.assert_called_once()

    def test_commit_failure_rolls_back_and_closes(self) -> None:
        fake = MagicMock()
        fake.commit.side_effect = sqlite3.OperationalError("commit failed")
        with patch("risk_memory._conn", return_value=fake):
            with self.assertRaises(sqlite3.OperationalError):
                with risk_memory._connection():
                    pass
        fake.rollback.assert_called_once()
        fake.close.assert_called_once()

    def test_existing_durability_setting_is_preserved(self) -> None:
        with risk_memory._connection() as con:
            synchronous = con.execute("PRAGMA synchronous").fetchone()[0]
            journal_mode = str(con.execute("PRAGMA journal_mode").fetchone()[0]).lower()
            busy_timeout = con.execute("PRAGMA busy_timeout").fetchone()[0]
        # SQLite: OFF=0, NORMAL=1, FULL=2, EXTRA=3. NORMAL must not be downgraded.
        self.assertEqual(synchronous, 1)
        self.assertEqual(journal_mode, "wal")
        self.assertEqual(busy_timeout, 5000)

    def test_all_call_sites_leave_no_open_database_descriptors(self) -> None:
        risk_memory.log_decision("test", "SPY", None, 600.0, 600.0, "NO_TRADE", 50, None, "fixture", [])
        risk_memory.log_trade("SPY", "TEST", "BUY", 1, 1.0, 0.0, "fixture")
        risk_memory.check_tilt_guardrails(account_equity=10_000.0)
        risk_memory.record_alert("test-key", "test", "fixture")
        risk_memory.was_alert_sent_recently("test-key")
        self.assertEqual(self._count_open_db_descriptors(), 0)


if __name__ == "__main__":
    unittest.main()

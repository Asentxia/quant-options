from __future__ import annotations
import contextlib
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

@contextlib.contextmanager
def managed_sqlite_conn(db_path: Path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path, timeout=5.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=5000")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("CREATE TABLE IF NOT EXISTS sample (id INTEGER PRIMARY KEY, val TEXT)")
    try:
        with con:
            yield con
    finally:
        con.close()

class TestSqliteWindowsCleanup(unittest.TestCase):
    def test_unclosed_connection_fails_cleanup_on_windows(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        db_path = Path(tmp.name) / "test.db"
        con = sqlite3.connect(db_path)
        con.execute("CREATE TABLE t (id INT)")
        con.commit()
        windows_locked = False
        try:
            tmp.cleanup()
        except PermissionError:
            windows_locked = True
        finally:
            con.close()
            try:
                tmp.cleanup()
            except Exception:
                pass
        if os.name == "nt":
            self.assertTrue(windows_locked)

    def test_managed_connection_releases_file_handle(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        db_path = Path(tmp.name) / "test.db"
        with managed_sqlite_conn(db_path) as con:
            con.execute("INSERT INTO sample (val) VALUES (?)", ("alpha",))
            res = con.execute("SELECT val FROM sample").fetchone()
            self.assertEqual(res["val"], "alpha")
        tmp.cleanup()
        self.assertFalse(db_path.exists())

if __name__ == "__main__":
    unittest.main()

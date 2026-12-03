import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


class DatabaseManager:
    def __init__(self, database_path: str | Path):
        self.database_path = Path(database_path).resolve()

    def status(self) -> dict:
        return {
            "connected": self.database_path.exists(),
            "path": str(self.database_path),
            "read_only": True,
            "is_temporary_fixture": self.database_path.name == "temp_university.db",
        }

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        if not self.database_path.exists():
            raise FileNotFoundError(f"SQLite database not found: {self.database_path}")

        uri = f"file:{self.database_path.as_posix()}?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only = ON")
        connection.set_authorizer(self._authorizer)
        try:
            yield connection
        finally:
            connection.close()

    @staticmethod
    def _authorizer(action: int, arg1: str, arg2: str, db_name: str, trigger: str) -> int:
        allowed = {
            sqlite3.SQLITE_SELECT,
            sqlite3.SQLITE_READ,
            sqlite3.SQLITE_FUNCTION,
            sqlite3.SQLITE_RECURSIVE,
            sqlite3.SQLITE_PRAGMA,
        }
        return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY

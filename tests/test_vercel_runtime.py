from pathlib import Path

from backend import main
from database.connection import DatabaseManager
from database.schema_inspector import SchemaInspector


def test_vercel_uses_writable_temp_database(tmp_path, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(main.tempfile, "gettempdir", lambda: str(tmp_path))

    database_path = main.initialize_database_path(tmp_path / "missing.db")

    assert database_path == tmp_path / "yantrix_temp_university.db"
    assert DatabaseManager(database_path).status()["connected"]
    tables = SchemaInspector(DatabaseManager(database_path)).tables()
    assert {table["name"] for table in tables} >= {"students", "enrollments"}
    assert next(table["row_count"] for table in tables if table["name"] == "enrollments") == 10

from config.settings import resolve_database_path
from database.connection import DatabaseManager
from database.schema_inspector import SchemaInspector


def test_supplied_database_is_discovered():
    path = resolve_database_path(r"C:\Users\vv519\Downloads\university_intelligence.db")
    assert path.exists()
    inspector = SchemaInspector(DatabaseManager(path))
    names = {table["name"] for table in inspector.tables()}
    assert {"students", "courses", "assessments", "attendance", "fee_payments", "enrollments"} <= names


def test_supplied_database_readonly_status():
    path = resolve_database_path(r"C:\Users\vv519\Downloads\university_intelligence.db")
    status = DatabaseManager(path).status()
    assert status["connected"]
    assert status["read_only"]

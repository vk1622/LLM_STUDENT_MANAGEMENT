import sqlite3
from pathlib import Path

from database.connection import DatabaseManager
from database.sql_validator import validate_readonly_sql
from database.query_executor import QueryExecutor


def create_test_db(tmp_path: Path) -> Path:
    path = tmp_path / "test.db"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE students (student_id INTEGER PRIMARY KEY, name TEXT)")
    connection.execute("INSERT INTO students VALUES (1, 'Test Student')")
    connection.commit()
    connection.close()
    return path


def test_readonly_validation_rejects_mutation():
    valid, _, _ = validate_readonly_sql("DELETE FROM students", {"students"})
    assert not valid


def test_readonly_validation_rejects_multiple_statements():
    valid, _, _ = validate_readonly_sql("SELECT * FROM students; DROP TABLE students", {"students"})
    assert not valid


def test_executor_rejects_mutation(tmp_path):
    path = create_test_db(tmp_path)
    executor = QueryExecutor(DatabaseManager(path), {"students"})
    result = executor.execute("UPDATE students SET name='Changed'")
    assert result["status"] == "rejected"


def test_executor_runs_readonly_query(tmp_path):
    path = create_test_db(tmp_path)
    executor = QueryExecutor(DatabaseManager(path), {"students"})
    result = executor.execute("SELECT * FROM students")
    assert result["status"] == "success"
    assert result["records"] == [{"student_id": 1, "name": "Test Student"}]

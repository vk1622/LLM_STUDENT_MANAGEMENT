import time
from database.connection import DatabaseManager
from database.sql_validator import validate_readonly_sql


class QueryExecutionError(RuntimeError):
    pass


class QueryExecutor:
    def __init__(self, database: DatabaseManager, allowed_tables: set[str], max_rows: int = 500):
        self.database = database
        self.allowed_tables = allowed_tables
        self.max_rows = max_rows

    def execute(self, sql: str) -> dict:
        valid, validation_message, validated_sql = validate_readonly_sql(sql, self.allowed_tables, self.max_rows)
        if not valid:
            return {"status": "rejected", "sql": sql, "validation": validation_message,
                    "records": [], "columns": [], "duration_ms": 0}
        start = time.perf_counter()
        try:
            with self.database.connect() as connection:
                cursor = connection.execute(validated_sql)
                rows = cursor.fetchall()
                columns = [description[0] for description in cursor.description] if cursor.description else []
                records = [dict(row) for row in rows]
        except Exception as exc:
            duration = round((time.perf_counter() - start) * 1000, 2)
            return {"status": "error", "sql": validated_sql, "validation": validation_message,
                    "records": [], "columns": [], "duration_ms": duration, "error": str(exc)}
        duration = round((time.perf_counter() - start) * 1000, 2)
        return {"status": "success", "sql": validated_sql, "validation": validation_message,
                "records": records, "columns": columns, "duration_ms": duration, "error": None}

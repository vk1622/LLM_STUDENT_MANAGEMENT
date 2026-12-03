import sqlite3
from database.connection import DatabaseManager


class SchemaInspector:
    def __init__(self, database: DatabaseManager):
        self.database = database

    def tables(self) -> list[dict]:
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
            return [{"name": row["name"], "row_count": self._count(connection, row["name"])} for row in rows]

    def inspect_table(self, table: str) -> dict:
        if not table.replace("_", "").replace("-", "").isalnum():
            raise ValueError("Invalid table name")
        with self.database.connect() as connection:
            columns = [
                {"name": row["name"], "type": row["type"], "nullable": not bool(row["notnull"]), "primary_key": bool(row["pk"])}
                for row in connection.execute(f'PRAGMA table_info("{table}")').fetchall()
            ]
            foreign_keys = [
                {"column": row["from"], "references_table": row["table"], "references_column": row["to"]}
                for row in connection.execute(f'PRAGMA foreign_key_list("{table}")').fetchall()
            ]
            if not columns:
                raise ValueError(f"Unknown table: {table}")
            preview = [dict(row) for row in connection.execute(f'SELECT * FROM "{table}" LIMIT 10').fetchall()]
            return {"name": table, "columns": columns, "foreign_keys": foreign_keys, "preview": preview,
                    "row_count": self._count(connection, table)}

    def schema(self) -> dict:
        table_names = [item["name"] for item in self.tables()]
        return {"database": str(self.database.database_path),
                "tables": [self.inspect_table(name) for name in table_names]}

    def llm_schema_summary(self) -> str:
        parts = []
        for table in self.schema()["tables"]:
            cols = ", ".join(f'{c["name"]} ({c["type"]})' for c in table["columns"])
            parts.append(f'TABLE {table["name"]}: {cols}')
            for fk in table["foreign_keys"]:
                parts.append(f'  FK {fk["column"]} -> {fk["references_table"]}.{fk["references_column"]}')
        return "\n".join(parts)

    @staticmethod
    def _count(connection: sqlite3.Connection, table: str) -> int:
        return connection.execute(f'Select count(*) FROM "{table}"').fetchone()[0]

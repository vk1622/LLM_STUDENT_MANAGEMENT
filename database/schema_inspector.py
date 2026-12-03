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
                for row in connection.execute(f"PRAGMA table_info({_quote_identifier(table)})").fetchall()
            ]
            foreign_keys = [
                {"column": row["from"], "references_table": row["table"], "references_column": row["to"]}
                for row in connection.execute(f"PRAGMA foreign_key_list({_quote_identifier(table)})").fetchall()
            ]
            if not columns:
                raise ValueError(f"Unknown table: {table}")
            preview = [
                dict(row)
                for row in connection.execute(f"SELECT * FROM {_quote_identifier(table)} LIMIT 10").fetchall()
            ]
            return {"name": table, "columns": columns, "foreign_keys": foreign_keys, "preview": preview,
                    "row_count": self._count(connection, table)}

    def schema(self) -> dict:
        table_names = [item["name"] for item in self.tables()]
        return {"database": str(self.database.database_path),
                "tables": [self.inspect_table(name) for name in table_names],
                "relationships": self.relationships()}

    def relationships(self) -> list[dict]:
        with self.database.connect() as connection:
            table_names = [
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                ).fetchall()
            ]
            columns = {
                table: connection.execute(f"PRAGMA table_info({_quote_identifier(table)})").fetchall()
                for table in table_names
            }
            primary_keys = [
                (table, row["name"])
                for table, rows in columns.items()
                for row in rows
                if row["pk"]
            ]
            primary_keys_by_table = {
                table: column
                for table, column in primary_keys
            }
            relationships = []
            declared_columns = set()

            for table in table_names:
                for row in connection.execute(
                    f"PRAGMA foreign_key_list({_quote_identifier(table)})"
                ).fetchall():
                    target_column = row["to"] or primary_keys_by_table.get(row["table"], "")
                    relationships.append({
                        "source_table": table,
                        "source_column": row["from"],
                        "target_table": row["table"],
                        "target_column": target_column,
                        "kind": "declared",
                        "confidence": "verified",
                        "reason": "Declared SQLite foreign key",
                    })
                    declared_columns.add((table, row["from"].lower()))

            for source_table, source_columns in columns.items():
                for source_column in source_columns:
                    column_name = source_column["name"]
                    if (source_table, column_name.lower()) in declared_columns:
                        continue

                    matches = [
                        (target_table, target_column)
                        for target_table, target_column in primary_keys
                        if target_table != source_table
                        and column_name.lower() == target_column.lower()
                    ]
                    if len(matches) == 1:
                        target_table, target_column = matches[0]
                        relationships.append({
                            "source_table": source_table,
                            "source_column": column_name,
                            "target_table": target_table,
                            "target_column": target_column,
                            "kind": "inferred",
                            "confidence": "high",
                            "reason": "Column name uniquely matches another table's primary key",
                        })
                        continue

                    if not column_name.lower().endswith("_id") or len(matches) > 1:
                        continue
                    target_hint = column_name[:-3].lower()
                    convention_matches = [
                        (target_table, target_column)
                        for target_table, target_column in primary_keys
                        if target_table != source_table
                        and target_column.lower() == "id"
                        and target_hint in {
                            target_table.lower(),
                            target_table.lower().rstrip("s"),
                        }
                    ]
                    if len(convention_matches) == 1:
                        target_table, target_column = convention_matches[0]
                        relationships.append({
                            "source_table": source_table,
                            "source_column": column_name,
                            "target_table": target_table,
                            "target_column": target_column,
                            "kind": "inferred",
                            "confidence": "medium",
                            "reason": "Column and table names follow an *_id relationship convention",
                        })

            return relationships

    def llm_schema_summary(self) -> str:
        parts = []
        schema = self.schema()
        for table in schema["tables"]:
            cols = ", ".join(f'{c["name"]} ({c["type"]})' for c in table["columns"])
            parts.append(f'TABLE {table["name"]}: {cols}')
        for relationship in schema["relationships"]:
            marker = "FK" if relationship["kind"] == "declared" else "CANDIDATE RELATIONSHIP"
            parts.append(
                f'  {marker} {relationship["source_table"]}.{relationship["source_column"]} '
                f'-> {relationship["target_table"]}.{relationship["target_column"]}'
            )
        return "\n".join(parts)

    @staticmethod
    def _count(connection: sqlite3.Connection, table: str) -> int:
        return connection.execute(f"SELECT count(*) FROM {_quote_identifier(table)}").fetchone()[0]


def _quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'

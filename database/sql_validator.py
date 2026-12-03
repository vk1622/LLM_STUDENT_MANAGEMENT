import re
import sqlglot
from sqlglot import exp

FORBIDDEN = ("insert", "update", "delete", "drop", "alter", "create", "replace", "attach", "detach",
             "pragma", "vacuum", "reindex")


def validate_readonly_sql(sql: str, allowed_tables: set[str], max_rows: int = 500) -> tuple[bool, str, str]:
    cleaned = sql.strip().rstrip(";")
    if not cleaned:
        return False, "SQL query is empty", ""
    if ";" in cleaned:
        return False, "Multiple SQL statements are not allowed", ""
    lower = cleaned.lower()
    if any(re.search(rf"\b{word}\b", lower) for word in FORBIDDEN):
        return False, "Only read-only SELECT queries are permitted", ""
    try:
        expressions = sqlglot.parse(cleaned, read="sqlite")
    except Exception as exc:
        return False, f"SQL parsing failed: {exc}", ""
    if len(expressions) != 1 or not isinstance(expressions[0], exp.Select):
        return False, "Only a single SELECT query is permitted", ""
    table_names = {node.name.lower() for node in expressions[0].find_all(exp.Table)}
    unknown = table_names - {name.lower() for name in allowed_tables}
    if unknown:
        return False, f"Unknown table reference: {', '.join(sorted(unknown))}", ""
    parsed = expressions[0]
    if not parsed.args.get("limit"):
        cleaned = f"{cleaned}\nLIMIT {max_rows}"
    return True, "Validated as a safe read-only SELECT", cleaned

import sqlite3
import sys


def main(path: str) -> None:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    tables = [
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]
    for table in tables:
        print(f"\nTABLE {table}")
        print("COLUMNS")
        for row in connection.execute(f'PRAGMA table_info("{table}")'):
            print(row)
        print("FOREIGN_KEYS")
        for row in connection.execute(f'PRAGMA foreign_key_list("{table}")'):
            print(row)
        print("ROW_COUNT")
        print(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
    connection.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python scripts/inspect_database.py <database_path>")
    main(sys.argv[1])

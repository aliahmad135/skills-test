import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class SQLToolError(RuntimeError):
    pass


@dataclass
class SQLResult:
    sql: str
    columns: list[str] = field(default_factory=list)
    rows: list[tuple[Any, ...]] = field(default_factory=list)
    truncated: bool = False

    @property
    def row_count(self) -> int:
        return len(self.rows)

    def to_markdown(self, max_rows: int = 50) -> str:
        if not self.columns:
            return "(no columns)"
        if not self.rows:
            return "(0 rows)"

        shown = self.rows[:max_rows]
        header = " | ".join(self.columns)
        divider = " | ".join("---" for _ in self.columns)
        body = "\n".join(
            " | ".join("" if v is None else str(v) for v in row) for row in shown
        )
        note = ""
        if len(self.rows) > max_rows:
            note = f"\n... ({len(self.rows) - max_rows} more rows)"
        return f"{header}\n{divider}\n{body}{note}"


_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|truncate|attach|"
    r"detach|pragma|vacuum|reindex)\b",
    re.IGNORECASE,
)


class SQLTool:
    def __init__(self, db_path: Path, row_limit: int = 200) -> None:
        self._db_path = Path(db_path)
        self._row_limit = row_limit
        if not self._db_path.exists():
            raise SQLToolError(
                f"No database at {self._db_path}. Run: python setup-test-database.py"
            )

    def _connect(self) -> sqlite3.Connection:
        uri = f"file:{self._db_path.as_posix()}?mode=ro"
        return sqlite3.connect(uri, uri=True)

    def describe_schema(self) -> str:
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
            tables = [r[0] for r in cur.fetchall()]
            sections = []
            for table in tables:
                cur.execute(f"PRAGMA table_info({table})")
                cols = [
                    f"  {row[1]} {row[2]}" + (" PRIMARY KEY" if row[5] else "")
                    for row in cur.fetchall()
                ]
                sections.append(f"TABLE {table} (\n" + ",\n".join(cols) + "\n)")
            return "\n\n".join(sections)
        finally:
            conn.close()

    def sample_values(self) -> str:
        hints = []
        try:
            conn = self._connect()
            cur = conn.cursor()
            cur.execute("SELECT DISTINCT brand FROM products ORDER BY brand")
            brands = [r[0] for r in cur.fetchall()]
            hints.append("Brands: " + ", ".join(f'"{b}"' for b in brands))

            cur.execute("SELECT MIN(date), MAX(date) FROM daily_sales")
            lo, hi = cur.fetchone()
            hints.append(f"daily_sales date range: {lo} to {hi}")

            cur.execute("SELECT asin, title FROM products ORDER BY brand, title")
            products = [f'{a} = "{t}"' for a, t in cur.fetchall()]
            hints.append("Products:\n  " + "\n  ".join(products))
            conn.close()
        except sqlite3.Error:
            pass
        return "\n".join(hints)

    def run(self, sql: str) -> SQLResult:
        cleaned = sql.strip().rstrip(";").strip()
        if not cleaned:
            raise SQLToolError("Empty query.")
        if not re.match(r"^(select|with)\b", cleaned, re.IGNORECASE):
            raise SQLToolError("Only SELECT/WITH allowed.")
        if _FORBIDDEN.search(cleaned):
            raise SQLToolError("Write/DDL keywords not allowed.")
        if ";" in cleaned:
            raise SQLToolError("One statement at a time.")

        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute(cleaned)
            columns = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchmany(self._row_limit + 1)
            truncated = len(rows) > self._row_limit
            return SQLResult(
                sql=cleaned,
                columns=columns,
                rows=rows[: self._row_limit],
                truncated=truncated,
            )
        except sqlite3.Error as exc:
            raise SQLToolError(f"SQL error: {exc}") from exc
        finally:
            conn.close()

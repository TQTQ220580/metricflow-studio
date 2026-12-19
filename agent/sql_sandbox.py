"""Read-only DuckDB SQL execution sandbox with safety checks."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import duckdb

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "warehouse.duckdb"
FORBIDDEN_PATTERN = re.compile(
    r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|COPY|EXPORT|IMPORT|PRAGMA|CALL|LOAD|INSTALL)\b",
    re.IGNORECASE,
)


@dataclass
class QueryResult:
    ok: bool
    sql: str
    columns: list[str] = field(default_factory=list)
    rows: list[tuple[Any, ...]] = field(default_factory=list)
    row_count: int = 0
    execution_ms: float = 0.0
    error: str | None = None


def extract_sql(raw_text: str) -> str:
    """Extract clean SQL statement from LLM response (handles ```sql blocks)."""
    text = raw_text.strip()
    m = re.search(r"```(?:sql)?\s*(.*?)```", text, re.IGNORECASE | re.DOTALL)
    if m:
        text = m.group(1).strip()
    # Strip leading explanations if any before SELECT/WITH
    m2 = re.search(r"\b(WITH|SELECT)\b.*", text, re.IGNORECASE | re.DOTALL)
    if m2:
        text = m2.group(0).strip()
    return text.rstrip(";").strip()


def validate_readonly_sql(sql: str) -> str | None:
    if not sql:
        return "生成的 SQL 为空。"
    cleaned = re.sub(r"--.*?$", "", sql, flags=re.MULTILINE)
    cleaned = re.sub(r"/\*.*?\*/", "", cleaned, flags=re.DOTALL).strip()
    if ";" in cleaned:
        return "只允许执行单条 SELECT/WITH 查询，禁止多语句。"
    if not re.match(r"^(WITH|SELECT)\b", cleaned, re.IGNORECASE):
        return "只允许 SELECT / WITH 只读查询。"
    bad = FORBIDDEN_PATTERN.search(cleaned)
    if bad:
        return f"检测到禁止的写/管理操作关键字：{bad.group(1).upper()}"
    return None


def execute_sql(sql: str, db_path: Path = DEFAULT_DB, max_rows: int | None = 200) -> QueryResult:
    cleaned_sql = extract_sql(sql)
    guard_err = validate_readonly_sql(cleaned_sql)
    if guard_err:
        return QueryResult(ok=False, sql=cleaned_sql, error=guard_err)

    t0 = time.perf_counter()
    con = None
    try:
        con = duckdb.connect(str(db_path), read_only=True)
        cur = con.execute(cleaned_sql)
        cols = [d[0] for d in (cur.description or [])]
        fetched = cur.fetchall() if max_rows is None else cur.fetchmany(max_rows)
        elapsed = (time.perf_counter() - t0) * 1000
        return QueryResult(
            ok=True,
            sql=cleaned_sql,
            columns=cols,
            rows=fetched,
            row_count=len(fetched),
            execution_ms=round(elapsed, 2),
        )
    except Exception as exc:
        elapsed = (time.perf_counter() - t0) * 1000
        return QueryResult(
            ok=False,
            sql=cleaned_sql,
            execution_ms=round(elapsed, 2),
            error=str(exc),
        )
    finally:
        if con is not None:
            con.close()

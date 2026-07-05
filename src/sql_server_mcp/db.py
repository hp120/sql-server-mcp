import re
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pyodbc
from dotenv import load_dotenv

from sql_server_mcp import config

load_dotenv()
pyodbc.pooling = True

MAX_ROWS = 100
QUERY_TIMEOUT = 30
LOGIN_TIMEOUT = 15


class QueryCancelledError(RuntimeError):
    """Raised when a query is cancelled by the MCP client."""


def connect(profile: str | None = None) -> pyodbc.Connection:
    resolved = config.get_profile(profile)
    return pyodbc.connect(resolved.connection_string, timeout=LOGIN_TIMEOUT)


def _jsonable(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (bytes, bytearray)):
        return f"<{len(value)} bytes>"
    return value


def _collect(cur: pyodbc.Cursor, started: float, limit: int | None = None) -> dict:
    columns = [col[0] for col in cur.description] if cur.description else []
    if limit is None:
        rows = cur.fetchall()
        truncated = False
    else:
        rows = cur.fetchmany(limit + 1)
        truncated = len(rows) > limit
        rows = rows[:limit]
    return {
        "columns": columns,
        "rows": [[_jsonable(v) for v in row] for row in rows],
        "row_count": len(rows),
        "truncated": truncated,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
    }


def execute_query(
    sql: str,
    limit: int = MAX_ROWS,
    timeout: int = QUERY_TIMEOUT,
    profile: str | None = None,
    cancel_event: threading.Event | None = None,
    on_cursor: Callable[[pyodbc.Cursor], None] | None = None,
) -> dict:
    conn = connect(profile)
    try:
        conn.timeout = timeout
        cur = conn.cursor()
        if on_cursor is not None:
            on_cursor(cur)
        if cancel_event is not None and cancel_event.is_set():
            raise QueryCancelledError("Query was cancelled before it started.")
        started = time.perf_counter()
        try:
            cur.execute(sql)
            return _collect(cur, started, limit)
        except pyodbc.Error as exc:
            if cancel_event is not None and cancel_event.is_set():
                raise QueryCancelledError("Query was cancelled.") from exc
            raise
    finally:
        conn.close()


def split_table_name(name: str) -> tuple[str, str]:
    name = name.strip().replace("[", "").replace("]", "")
    if "." in name:
        schema, table = name.split(".", 1)
        return schema.strip(), table.strip()
    return "dbo", name


def list_tables(profile: str | None = None) -> list[dict]:
    conn = connect(profile)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT TABLE_SCHEMA, TABLE_NAME, TABLE_TYPE "
            "FROM INFORMATION_SCHEMA.TABLES "
            "WHERE TABLE_TYPE IN ('BASE TABLE', 'VIEW') "
            "ORDER BY TABLE_SCHEMA, TABLE_NAME"
        )
        return [
            {"schema": schema, "table": table, "type": kind}
            for schema, table, kind in cur.fetchall()
        ]
    finally:
        conn.close()


def describe_table(name: str, profile: str | None = None) -> list[dict]:
    schema, table = split_table_name(name)
    sql = """
        SELECT c.COLUMN_NAME, c.DATA_TYPE, c.CHARACTER_MAXIMUM_LENGTH,
               c.IS_NULLABLE, c.COLUMN_DEFAULT,
               CASE WHEN pk.COLUMN_NAME IS NULL THEN 0 ELSE 1 END
        FROM INFORMATION_SCHEMA.COLUMNS c
        LEFT JOIN (
            SELECT kcu.TABLE_SCHEMA, kcu.TABLE_NAME, kcu.COLUMN_NAME
            FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
            JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE kcu
              ON kcu.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
             AND kcu.TABLE_SCHEMA = tc.TABLE_SCHEMA
            WHERE tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
        ) pk ON pk.TABLE_SCHEMA = c.TABLE_SCHEMA
            AND pk.TABLE_NAME = c.TABLE_NAME
            AND pk.COLUMN_NAME = c.COLUMN_NAME
        WHERE c.TABLE_SCHEMA = ? AND c.TABLE_NAME = ?
        ORDER BY c.ORDINAL_POSITION
    """
    conn = connect(profile)
    try:
        cur = conn.cursor()
        cur.execute(sql, schema, table)
        return [
            {
                "name": row[0],
                "data_type": row[1],
                "max_length": row[2],
                "nullable": row[3] == "YES",
                "default": row[4],
                "primary_key": bool(row[5]),
            }
            for row in cur.fetchall()
        ]
    finally:
        conn.close()


def _decode_plan(raw: Any) -> str:
    if isinstance(raw, str):
        return raw
    if isinstance(raw, (bytes, bytearray)):
        data = bytes(raw)
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            return data.decode("utf-16", errors="replace")
        return data.decode("utf-8", errors="replace")
    return str(raw)


def get_estimated_plan(
    sql: str, timeout: int = QUERY_TIMEOUT, profile: str | None = None
) -> str:
    conn = connect(profile)
    try:
        conn.autocommit = True
        conn.timeout = timeout
        cur = conn.cursor()
        cur.execute("SET SHOWPLAN_XML ON")
        try:
            cur.execute(sql)
            row = cur.fetchone()
        finally:
            # reset in case the connection is pooled
            with suppress(pyodbc.Error):
                conn.cursor().execute("SET SHOWPLAN_XML OFF")
        if row is None or row[0] is None:
            raise RuntimeError("SQL Server did not return an execution plan.")
        return _decode_plan(row[0])
    finally:
        conn.close()


def like_pattern(value: str) -> str:
    escaped = value.replace("[", "[[]").replace("%", "[%]").replace("_", "[_]")
    return f"%{escaped}%"


def _clamp_limit(limit: int, default: int = 50, maximum: int = 500) -> int:
    try:
        value = int(limit)
    except (TypeError, ValueError):
        return default
    return max(1, min(value, maximum))


FIND_COLUMN_SQL = """
SELECT TOP ({limit})
    c.TABLE_SCHEMA,
    c.TABLE_NAME,
    c.COLUMN_NAME,
    c.DATA_TYPE,
    c.IS_NULLABLE
FROM INFORMATION_SCHEMA.COLUMNS AS c
WHERE c.COLUMN_NAME LIKE ? OR c.TABLE_NAME LIKE ?
ORDER BY c.TABLE_SCHEMA, c.TABLE_NAME, c.ORDINAL_POSITION
"""

SEARCH_SCHEMA_SQL = """
SELECT TOP ({limit})
    m.object_type,
    m.schema_name,
    m.table_name,
    m.column_name,
    m.description
FROM (
    SELECT
        'TABLE' AS object_type,
        s.name AS schema_name,
        t.name AS table_name,
        CAST(NULL AS sysname) AS column_name,
        CAST(ep.value AS nvarchar(4000)) AS description
    FROM sys.tables AS t
    JOIN sys.schemas AS s ON s.schema_id = t.schema_id
    LEFT JOIN sys.extended_properties AS ep
      ON ep.class = 1 AND ep.major_id = t.object_id AND ep.minor_id = 0
     AND ep.name = 'MS_Description'
    UNION ALL
    SELECT
        'VIEW',
        s.name,
        v.name,
        CAST(NULL AS sysname),
        CAST(ep.value AS nvarchar(4000))
    FROM sys.views AS v
    JOIN sys.schemas AS s ON s.schema_id = v.schema_id
    LEFT JOIN sys.extended_properties AS ep
      ON ep.class = 1 AND ep.major_id = v.object_id AND ep.minor_id = 0
     AND ep.name = 'MS_Description'
    UNION ALL
    SELECT
        'COLUMN',
        s.name,
        t.name,
        c.name,
        CAST(ep.value AS nvarchar(4000))
    FROM sys.columns AS c
    JOIN sys.tables AS t ON t.object_id = c.object_id
    JOIN sys.schemas AS s ON s.schema_id = t.schema_id
    LEFT JOIN sys.extended_properties AS ep
      ON ep.class = 1 AND ep.major_id = c.object_id AND ep.minor_id = c.column_id
     AND ep.name = 'MS_Description'
) AS m
WHERE m.table_name LIKE ? OR m.column_name LIKE ? OR m.description LIKE ?
ORDER BY m.object_type, m.schema_name, m.table_name, m.column_name
"""


def find_column(pattern: str, limit: int = 50, profile: str | None = None) -> list[dict]:
    limit = _clamp_limit(limit)
    like = like_pattern(pattern)
    conn = connect(profile)
    try:
        cur = conn.cursor()
        cur.execute(FIND_COLUMN_SQL.format(limit=limit), like, like)
        return [
            {
                "schema": row[0],
                "table": row[1],
                "column": row[2],
                "data_type": row[3],
                "nullable": row[4] == "YES",
            }
            for row in cur.fetchall()
        ]
    finally:
        conn.close()


def search_schema(keyword: str, limit: int = 50, profile: str | None = None) -> list[dict]:
    limit = _clamp_limit(limit)
    like = like_pattern(keyword)
    conn = connect(profile)
    try:
        cur = conn.cursor()
        cur.execute(SEARCH_SCHEMA_SQL.format(limit=limit), like, like, like)
        return [
            {
                "object_type": row[0],
                "schema": row[1],
                "table": row[2],
                "column": row[3],
                "description": row[4],
            }
            for row in cur.fetchall()
        ]
    finally:
        conn.close()


RELATIONSHIPS_SQL = """
SELECT
    fk.name AS constraint_name,
    sch1.name AS from_schema,
    t1.name AS from_table,
    c1.name AS from_column,
    sch2.name AS to_schema,
    t2.name AS to_table,
    c2.name AS to_column
FROM sys.foreign_keys AS fk
JOIN sys.foreign_key_columns AS fkc ON fkc.constraint_object_id = fk.object_id
JOIN sys.tables AS t1 ON t1.object_id = fkc.parent_object_id
JOIN sys.schemas AS sch1 ON sch1.schema_id = t1.schema_id
JOIN sys.columns AS c1
  ON c1.object_id = fkc.parent_object_id AND c1.column_id = fkc.parent_column_id
JOIN sys.tables AS t2 ON t2.object_id = fkc.referenced_object_id
JOIN sys.schemas AS sch2 ON sch2.schema_id = t2.schema_id
JOIN sys.columns AS c2
  ON c2.object_id = fkc.referenced_object_id AND c2.column_id = fkc.referenced_column_id
{where}
ORDER BY sch1.name, t1.name, fk.name, fkc.constraint_column_id
"""


def get_relationships(table: str | None = None, profile: str | None = None) -> list[dict]:
    where = ""
    params: list[Any] = []
    if table:
        schema, name = split_table_name(table)
        where = "WHERE (sch1.name = ? AND t1.name = ?) OR (sch2.name = ? AND t2.name = ?)"
        params = [schema, name, schema, name]
    conn = connect(profile)
    try:
        cur = conn.cursor()
        cur.execute(RELATIONSHIPS_SQL.format(where=where), params)
        return [
            {
                "constraint": row[0],
                "from_schema": row[1],
                "from_table": row[2],
                "from_column": row[3],
                "to_schema": row[4],
                "to_table": row[5],
                "to_column": row[6],
            }
            for row in cur.fetchall()
        ]
    finally:
        conn.close()


def _mermaid_id(schema: str, table: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", f"{schema}_{table}")


def build_mermaid_er(relationships: list[dict]) -> str:
    lines = ["erDiagram"]
    edges: dict[tuple[str, str, str], list[str]] = {}
    for rel in relationships:
        source = _mermaid_id(rel["from_schema"], rel["from_table"])
        target = _mermaid_id(rel["to_schema"], rel["to_table"])
        edges.setdefault((source, target, rel["constraint"]), []).append(rel["from_column"])
    for (source, target, constraint), columns in edges.items():
        label = f"{constraint} ({', '.join(columns)})".replace('"', "'")
        lines.append(f'    {source} }}o--|| {target} : "{label}"')
    return "\n".join(lines)


def sample_rows(table_name: str, limit: int = 5, profile: str | None = None) -> dict:
    limit = _clamp_limit(limit, default=5, maximum=100)
    schema, table = split_table_name(table_name)
    conn = connect(profile)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES "
            "WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ? "
            "AND TABLE_TYPE IN ('BASE TABLE', 'VIEW')",
            schema,
            table,
        )
        found = cur.fetchone()
        if found is None:
            raise ValueError(f"Table or view '{table_name}' was not found.")
        quoted = f"[{schema.replace(']', ']]')}].[{found[0].replace(']', ']]')}]"
        started = time.perf_counter()
        cur.execute(f"SELECT TOP ({limit}) * FROM {quoted}")
        return _collect(cur, started)
    finally:
        conn.close()

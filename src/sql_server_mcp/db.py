import os
import time
from contextlib import suppress
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pyodbc
from dotenv import load_dotenv

load_dotenv()

MAX_ROWS = 100
QUERY_TIMEOUT = 30
LOGIN_TIMEOUT = 15


class ConfigError(RuntimeError):
    pass


def _connection_string() -> str:
    value = os.getenv("MSSQL_CONNECTION_STRING")
    if not value:
        raise ConfigError("MSSQL_CONNECTION_STRING is not set (see .env.example)")
    return value


def connect() -> pyodbc.Connection:
    return pyodbc.connect(_connection_string(), timeout=LOGIN_TIMEOUT)


def _jsonable(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (bytes, bytearray)):
        return f"<{len(value)} bytes>"
    return value


def execute_query(sql: str, limit: int = MAX_ROWS, timeout: int = QUERY_TIMEOUT) -> dict:
    conn = connect()
    try:
        conn.timeout = timeout
        cur = conn.cursor()
        started = time.perf_counter()
        cur.execute(sql)
        columns = [col[0] for col in cur.description] if cur.description else []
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
    finally:
        conn.close()


def split_table_name(name: str) -> tuple[str, str]:
    name = name.strip().replace("[", "").replace("]", "")
    if "." in name:
        schema, table = name.split(".", 1)
        return schema.strip(), table.strip()
    return "dbo", name


def list_tables() -> list[dict]:
    conn = connect()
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


def describe_table(name: str) -> list[dict]:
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
    conn = connect()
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


def get_estimated_plan(sql: str, timeout: int = QUERY_TIMEOUT) -> str:
    conn = connect()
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


def find_column(pattern: str, limit: int = 50) -> list[dict]:
    limit = _clamp_limit(limit)
    like = like_pattern(pattern)
    conn = connect()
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


def search_schema(keyword: str, limit: int = 50) -> list[dict]:
    limit = _clamp_limit(limit)
    like = like_pattern(keyword)
    conn = connect()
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

import os
import time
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


def execute_query(sql: str) -> dict:
    conn = connect()
    try:
        cur = conn.cursor()
        started = time.perf_counter()
        cur.execute(sql)
        columns = [col[0] for col in cur.description] if cur.description else []
        rows = cur.fetchall()
        return {
            "columns": columns,
            "rows": [[_jsonable(v) for v in row] for row in rows],
            "row_count": len(rows),
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
        }
    finally:
        conn.close()

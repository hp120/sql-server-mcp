"""Minimal SELECT-only check for incoming queries.

Just a guard rail - production deployments should also connect with a
read-only database user.
"""

import re

ALLOWED_START = ("SELECT", "WITH")

FORBIDDEN = {
    "insert",
    "update",
    "delete",
    "merge",
    "drop",
    "alter",
    "create",
    "truncate",
    "exec",
    "execute",
    "grant",
    "revoke",
    "deny",
    "backup",
    "restore",
    "dbcc",
    "into",
    "waitfor",
    "openrowset",
    "openquery",
    "opendatasource",
    "shutdown",
    "reconfigure",
    "bulk",
    "sp_executesql",
}

_STRIP = re.compile(r"'(?:''|[^'])*'|--[^\n]*|/\*.*?\*/", re.DOTALL)
_WORD = re.compile(r"\b[a-z_][a-z0-9_]*\b", re.IGNORECASE)


class QueryNotReadOnlyError(ValueError):
    pass


def validate_read_only(sql: str) -> None:
    if not sql or not sql.strip():
        raise QueryNotReadOnlyError("empty query")

    cleaned = _STRIP.sub(" ", sql).strip()
    body = cleaned.rstrip(";").strip()
    if not body:
        raise QueryNotReadOnlyError("empty query")
    if ";" in body:
        raise QueryNotReadOnlyError("only one statement per call")
    if body.split(None, 1)[0].upper() not in ALLOWED_START:
        raise QueryNotReadOnlyError("only SELECT queries are allowed")

    words = set(_WORD.findall(body.lower()))
    blocked = words & FORBIDDEN
    if blocked:
        raise QueryNotReadOnlyError(f"not allowed: {sorted(blocked)[0]}")
    if any(word.startswith("xp_") for word in words):
        raise QueryNotReadOnlyError("not allowed: xp_* procedure")

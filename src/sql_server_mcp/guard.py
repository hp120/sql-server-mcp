"""AST-based read-only check for T-SQL statements (sqlglot)."""

import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

DIALECT = "tsql"


class QueryNotReadOnlyError(ValueError):
    """Raised when a query is not a single read-only SELECT statement."""


_ALLOWED_ROOTS = (exp.Select, exp.SetOperation, exp.Subquery)

_FORBIDDEN_NODE_NAMES = (
    "Insert",
    "Update",
    "Delete",
    "Merge",
    "Create",
    "Drop",
    "Alter",
    "TruncateTable",
    "Command",
    "Execute",
    "ExecuteSql",
    "Grant",
    "Revoke",
    "Deny",
    "Into",
    "Use",
    "Set",
    "Transaction",
    "Commit",
    "Rollback",
    "Copy",
    "LoadData",
    "Pragma",
    "Attach",
    "Detach",
)
_FORBIDDEN_NODES = tuple(
    node for node in (getattr(exp, name, None) for name in _FORBIDDEN_NODE_NAMES) if node is not None
)

_BANNED_PREFIXES = ("xp_", "sp_")
_BANNED_FUNCTIONS = frozenset(
    {
        "openrowset",
        "openquery",
        "opendatasource",
        "openxml",
        "bulk",
        "writetext",
        "updatetext",
        "dbcc",
        "waitfor",
        "shutdown",
        "reconfigure",
        "backup",
        "restore",
    }
)
_BANNED_TOKEN_RE = re.compile(
    r"\b(?:xp_\w+|sp_\w+|openrowset|openquery|opendatasource|openxml|dbcc|waitfor|"
    r"shutdown|reconfigure|backup|restore|writetext|updatetext)\b",
    re.IGNORECASE,
)
_BATCH_SEPARATOR_RE = re.compile(r"^\s*GO(?:\s+\d+)?\s*;?\s*$", re.IGNORECASE | re.MULTILINE)
_COMMENT_RE = re.compile(r"/\*.*?\*/|--[^\n]*", re.DOTALL)
_STRING_LITERAL_RE = re.compile(r"'(?:''|[^'])*'")


def _is_banned_function(name: str) -> bool:
    lowered = name.lower()
    return lowered in _BANNED_FUNCTIONS or lowered.startswith(_BANNED_PREFIXES)


def _mask(sql: str) -> str:
    sql = _COMMENT_RE.sub(" ", sql)
    return _STRING_LITERAL_RE.sub("''", sql)


def validate_read_only(sql: str) -> str:
    if not sql or not sql.strip():
        raise QueryNotReadOnlyError("Query is empty.")

    if _BATCH_SEPARATOR_RE.search(sql):
        raise QueryNotReadOnlyError("Batch separators (GO) are not allowed; send a single query.")

    try:
        statements = [stmt for stmt in sqlglot.parse(sql, read=DIALECT) if stmt is not None]
    except ParseError as exc:
        raise QueryNotReadOnlyError(f"Could not parse query: {exc}") from exc

    if not statements:
        raise QueryNotReadOnlyError("Query is empty.")
    if len(statements) > 1:
        raise QueryNotReadOnlyError("Only one statement per query is allowed.")

    statement = statements[0]
    if not isinstance(statement, _ALLOWED_ROOTS):
        raise QueryNotReadOnlyError(
            f"Only read-only SELECT queries are allowed (got {type(statement).__name__})."
        )

    for node in statement.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            raise QueryNotReadOnlyError(f"Forbidden SQL construct: {type(node).__name__}.")
        if isinstance(node, exp.Anonymous) and _is_banned_function(node.name):
            raise QueryNotReadOnlyError(f"Forbidden SQL function: {node.name}.")

    banned = _BANNED_TOKEN_RE.search(_mask(sql))
    if banned:
        raise QueryNotReadOnlyError(f"Forbidden SQL token detected: {banned.group(0).upper()}.")

    return sql

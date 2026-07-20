import asyncio
import functools
import json
import logging
import os
import threading
from contextlib import suppress
from typing import Any

import anyio
from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations

from sql_server_mcp import __version__, config, db, guard, models, plan

logger = logging.getLogger("sql-server-mcp")
mcp = FastMCP("sql-server-mcp")
MAX_LIMIT = 1000

READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)


def _as_json(payload: object) -> str:
    return json.dumps(payload, indent=2, default=str)


def _query_result(result: dict) -> models.QueryResult:
    return models.QueryResult(
        columns=result["columns"],
        rows=result["rows"],
        row_count=result["row_count"],
        truncated=result["truncated"],
        elapsed_ms=result["elapsed_ms"],
    )


async def _report_progress(ctx: Context | None, progress: float, message: str) -> None:
    """Report progress if the client asked for it."""
    if ctx is None:
        return
    with suppress(ValueError):
        await ctx.report_progress(progress, 100, message)


async def _execute_query_cancellable(sql: str, limit: int, profile: str | None = None) -> dict:
    cancel_event = threading.Event()
    cursors: list[Any] = []

    def on_cursor(cursor: Any) -> None:
        cursors.append(cursor)

    def run() -> dict:
        return db.execute_query(
            sql,
            limit=limit,
            profile=profile,
            cancel_event=cancel_event,
            on_cursor=on_cursor,
        )

    try:
        return await anyio.to_thread.run_sync(run, abandon_on_cancel=True)
    except asyncio.CancelledError:
        cancel_event.set()
        for cursor in cursors:
            with suppress(Exception):
                cursor.cancel()
        raise


@mcp.tool(annotations=READ_ONLY)
async def read_query(
    sql: str,
    limit: int = db.MAX_ROWS,
    profile: str | None = None,
    ctx: Context | None = None,
) -> models.QueryResult:
    """Run a read-only SELECT query against SQL Server.

    Args:
        sql: A single T-SQL SELECT statement. INSERT/UPDATE/DELETE and DDL are rejected.
        limit: Maximum number of rows to return (1-1000, default 100).
        profile: Optional connection profile name. Defaults to the server's default profile.
    """
    guard.validate_read_only(sql)
    limit = max(1, min(int(limit), MAX_LIMIT))
    await _report_progress(ctx, 0, "Running query")
    result = await _execute_query_cancellable(sql, limit, profile)
    await _report_progress(ctx, 100, "Query finished")
    return _query_result(result)


@mcp.tool(annotations=READ_ONLY)
def list_tables(profile: str | None = None) -> models.TablesResult:
    """List the tables and views in the connected database.

    Args:
        profile: Optional connection profile name. Defaults to the server's default profile.
    """
    return models.TablesResult(
        tables=[
            models.TableInfo(
                schema_name=row["schema"],
                table_name=row["table"],
                table_type=row["type"],
            )
            for row in db.list_tables(profile=profile)
        ]
    )


@mcp.tool(annotations=READ_ONLY)
def describe_table(table_name: str, profile: str | None = None) -> models.TableDescription:
    """Describe the columns of a table or view.

    Args:
        table_name: Table or view name, e.g. 'orders' or 'sales.orders'.
        profile: Optional connection profile name. Defaults to the server's default profile.
    """
    columns = db.describe_table(table_name, profile=profile)
    if not columns:
        raise ValueError(f"table not found: {table_name}")
    return models.TableDescription(
        table=table_name,
        columns=[models.ColumnInfo(**column) for column in columns],
    )


@mcp.tool(annotations=READ_ONLY)
def find_column(
    pattern: str, limit: int = 50, profile: str | None = None
) -> models.ColumnMatches:
    """Find columns by column name or table name (case-insensitive substring match).

    Args:
        pattern: Text to look for in column names or table names, e.g. 'email' or 'order'.
        limit: Maximum number of matches to return (1-500, default 50).
        profile: Optional connection profile name. Defaults to the server's default profile.
    """
    return models.ColumnMatches(
        matches=[
            models.ColumnMatch(
                schema_name=row["schema"],
                table_name=row["table"],
                column_name=row["column"],
                data_type=row["data_type"],
                nullable=row["nullable"],
            )
            for row in db.find_column(pattern, limit=limit, profile=profile)
        ]
    )


@mcp.tool(annotations=READ_ONLY)
def search_schema(
    keyword: str, limit: int = 50, profile: str | None = None
) -> models.SchemaMatches:
    """Search tables, views, columns and their descriptions for a keyword.

    Args:
        keyword: Text to look for in object names, column names or MS_Description values.
        limit: Maximum number of matches to return (1-500, default 50).
        profile: Optional connection profile name. Defaults to the server's default profile.
    """
    return models.SchemaMatches(
        matches=[
            models.SchemaMatch(
                object_type=row["object_type"],
                schema_name=row["schema"],
                table_name=row["table"],
                column_name=row["column"],
                description=row["description"],
            )
            for row in db.search_schema(keyword, limit=limit, profile=profile)
        ]
    )


@mcp.tool(annotations=READ_ONLY)
def get_relationships(
    table: str | None = None, profile: str | None = None
) -> models.Relationships:
    """List foreign-key relationships and render them as a Mermaid erDiagram.

    Args:
        table: Optional table name (e.g. 'orders' or 'sales.orders') to limit the result
            to relationships touching that table.
        profile: Optional connection profile name. Defaults to the server's default profile.
    """
    relationships = db.get_relationships(table, profile=profile)
    return models.Relationships(
        relationships=[models.Relationship(**row) for row in relationships],
        mermaid=db.build_mermaid_er(relationships),
    )


@mcp.tool(annotations=READ_ONLY)
async def sample_rows(
    table: str, limit: int = 5, profile: str | None = None
) -> models.QueryResult:
    """Return a few sample rows from a table or view.

    Args:
        table: Table or view name, e.g. 'orders' or 'sales.orders'.
        limit: Number of rows to return (1-100, default 5).
        profile: Optional connection profile name. Defaults to the server's default profile.
    """
    result = await anyio.to_thread.run_sync(
        functools.partial(db.sample_rows, table, limit=limit, profile=profile)
    )
    return _query_result(result)


@mcp.tool(annotations=READ_ONLY)
async def validate_query(sql: str, profile: str | None = None) -> models.ValidationResult:
    """Validate a query and return its estimated cost without running it.

    Args:
        sql: A single T-SQL SELECT statement to validate.
        profile: Optional connection profile name. Defaults to the server's default profile.
    """
    guard.validate_read_only(sql)
    try:
        plan_xml = await anyio.to_thread.run_sync(
            functools.partial(db.get_estimated_plan, sql, profile=profile)
        )
    except config.ProfileConfigError:
        raise
    except Exception as exc:
        return models.ValidationResult(valid=False, error=str(exc))
    summary = plan.parse_plan_summary(plan_xml)
    return models.ValidationResult(
        valid=True,
        statement_type=summary.statement_type,
        statement_cost=summary.statement_cost,
        estimated_rows=summary.estimated_rows,
    )


@mcp.tool(annotations=READ_ONLY)
async def explain_query(sql: str, profile: str | None = None) -> models.ExplainPlan:
    """Explain how SQL Server would execute a query without running it.

    Args:
        sql: A single T-SQL SELECT statement to explain.
        profile: Optional connection profile name. Defaults to the server's default profile.
    """
    guard.validate_read_only(sql)
    try:
        plan_xml = await anyio.to_thread.run_sync(
            functools.partial(db.get_estimated_plan, sql, profile=profile)
        )
    except config.ProfileConfigError:
        raise
    except Exception as exc:
        return models.ExplainPlan(error=str(exc))
    details = plan.parse_plan_details(plan_xml)
    return models.ExplainPlan(
        statement_type=details.statement_type,
        statement_cost=details.statement_cost,
        estimated_rows=details.estimated_rows,
        operators=[
            models.PlanOperator(
                node_id=op.node_id,
                physical_op=op.physical_op,
                logical_op=op.logical_op,
                estimated_rows=op.estimated_rows,
                estimated_cpu=op.estimated_cpu,
                estimated_io=op.estimated_io,
                object=op.object_name,
            )
            for op in details.operators
        ],
        missing_indexes=[
            models.MissingIndex(
                impact=index.impact,
                schema_name=index.schema,
                table_name=index.table,
                columns=[
                    models.MissingIndexColumn(usage=column.usage, name=column.name)
                    for column in index.columns
                ],
            )
            for index in details.missing_indexes
        ],
        warnings=details.warnings,
    )


@mcp.resource("mssql://schema/tables", mime_type="application/json")
def schema_tables_resource() -> str:
    """All tables and views in the connected database."""
    return _as_json(db.list_tables())


@mcp.resource("mssql://schema/tables/{table_name}", mime_type="application/json")
def schema_table_resource(table_name: str) -> str:
    """Column metadata for a table or view, e.g. mssql://schema/tables/dbo.orders."""
    columns = db.describe_table(table_name)
    if not columns:
        return _as_json({"error": f"table not found: {table_name}"})
    return _as_json({"table": table_name, "columns": columns})


@mcp.resource("mssql://schema/relationships", mime_type="application/json")
def schema_relationships_resource() -> str:
    """Foreign-key relationships and a Mermaid erDiagram of the database."""
    relationships = db.get_relationships()
    return _as_json(
        {"relationships": relationships, "mermaid": db.build_mermaid_er(relationships)}
    )


@mcp.prompt(name="explore_database")
def explore_database_prompt(question: str) -> str:
    """Plan how to answer a data question by exploring the schema first."""
    return (
        "You are answering a question against a read-only Microsoft SQL Server database.\n"
        f"Question: {question}\n\n"
        "Work in this order:\n"
        "1. Call list_tables or search_schema to find relevant objects.\n"
        "2. Call describe_table for each candidate table, or read the "
        "mssql://schema/tables/{table} resource.\n"
        "3. Call get_relationships to confirm join paths and sample_rows to see real values.\n"
        "4. Write a single T-SQL SELECT query (CTEs, window functions and PIVOT are allowed).\n"
        "5. Call validate_query to check the estimated cost, then read_query to run it.\n"
        "If a query fails or a result looks wrong, fix the SQL and retry."
    )


@mcp.prompt(name="explain_query")
def explain_query_prompt(sql: str) -> str:
    """Walk through what a query does and how SQL Server plans to execute it."""
    return (
        "Explain the following T-SQL query for a developer:\n\n"
        f"```sql\n{sql}\n```\n\n"
        "1. Call explain_query with the SQL.\n"
        "2. Summarise what the query returns, clause by clause.\n"
        "3. Describe the operators in execution order, the estimated cost and row counts.\n"
        "4. If missing index hints or warnings are present, explain what they mean and "
        "which index or rewrite would help."
    )


@mcp.prompt(name="investigate_slow_query")
def investigate_slow_query_prompt(sql: str) -> str:
    """Diagnose why a query might be slow and suggest read-only improvements."""
    return (
        "Investigate the performance of this T-SQL query:\n\n"
        f"```sql\n{sql}\n```\n\n"
        "1. Call explain_query and identify the most expensive operators.\n"
        "2. Check cardinality estimates and look for scans where a seek would be expected.\n"
        "3. Review any missing index hints; draft the CREATE INDEX statement for the DBA "
        "as text only (this server is read-only and will not run it).\n"
        "4. Suggest a rewritten SELECT if a CTE, window function or better sargable "
        "predicate would help.\n"
        "5. Validate the rewritten query with validate_query before presenting it."
    )


def _transport_settings() -> tuple[str, str, int]:
    transport = os.getenv("MCP_TRANSPORT", "stdio").strip().lower() or "stdio"
    if transport in {"http", "streamable-http"}:
        host = os.getenv("MCP_HOST", "127.0.0.1").strip() or "127.0.0.1"
        try:
            port = int(os.getenv("MCP_PORT", "8000"))
        except ValueError:
            port = 8000
        return "streamable-http", host, port
    return "stdio", "", 0


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    transport, host, port = _transport_settings()
    if transport == "streamable-http":
        mcp.settings.host = host
        mcp.settings.port = port
        logger.info(
            "sql-server-mcp %s (streamable HTTP on http://%s:%s%s)",
            __version__,
            host,
            port,
            mcp.settings.streamable_http_path,
        )
        mcp.run(transport="streamable-http")
        return
    logger.info("sql-server-mcp %s (stdio)", __version__)
    mcp.run()


if __name__ == "__main__":
    main()

import json
import logging

from mcp.server.fastmcp import FastMCP

from sql_server_mcp import __version__, db, guard, plan

logger = logging.getLogger("sql-server-mcp")
mcp = FastMCP("sql-server-mcp")
MAX_LIMIT = 1000


def _as_json(payload: object) -> str:
    return json.dumps(payload, indent=2, default=str)


@mcp.tool()
def read_query(sql: str, limit: int = db.MAX_ROWS) -> str:
    """Run a read-only SELECT query against SQL Server.

    Args:
        sql: A single T-SQL SELECT statement. INSERT/UPDATE/DELETE and DDL are rejected.
        limit: Maximum number of rows to return (1-1000, default 100).
    """
    guard.validate_read_only(sql)
    limit = max(1, min(int(limit), MAX_LIMIT))
    return _as_json(db.execute_query(sql, limit=limit))


@mcp.tool()
def list_tables() -> str:
    """List the tables and views in the connected database."""
    return _as_json(db.list_tables())


@mcp.tool()
def describe_table(table_name: str) -> str:
    """Describe the columns of a table or view.

    Args:
        table_name: Table or view name, e.g. 'orders' or 'sales.orders'.
    """
    columns = db.describe_table(table_name)
    if not columns:
        return _as_json({"error": f"table not found: {table_name}"})
    return _as_json({"table": table_name, "columns": columns})


@mcp.tool()
def find_column(pattern: str, limit: int = 50) -> str:
    """Find columns by column name or table name (case-insensitive substring match).

    Args:
        pattern: Text to look for in column names or table names, e.g. 'email' or 'order'.
        limit: Maximum number of matches to return (1-500, default 50).
    """
    return _as_json({"matches": db.find_column(pattern, limit=limit)})


@mcp.tool()
def search_schema(keyword: str, limit: int = 50) -> str:
    """Search tables, views, columns and their descriptions for a keyword.

    Args:
        keyword: Text to look for in object names, column names or MS_Description values.
        limit: Maximum number of matches to return (1-500, default 50).
    """
    return _as_json({"matches": db.search_schema(keyword, limit=limit)})


@mcp.tool()
def get_relationships(table: str | None = None) -> str:
    """List foreign-key relationships and render them as a Mermaid erDiagram.

    Args:
        table: Optional table name (e.g. 'orders' or 'sales.orders') to limit the result
            to relationships touching that table.
    """
    relationships = db.get_relationships(table)
    return _as_json(
        {
            "relationships": relationships,
            "mermaid": db.build_mermaid_er(relationships),
        }
    )


@mcp.tool()
def sample_rows(table: str, limit: int = 5) -> str:
    """Return a few sample rows from a table or view.

    Args:
        table: Table or view name, e.g. 'orders' or 'sales.orders'.
        limit: Number of rows to return (1-100, default 5).
    """
    return _as_json(db.sample_rows(table, limit=limit))


@mcp.tool()
def validate_query(sql: str) -> str:
    """Validate a query and return its estimated cost without running it.

    Args:
        sql: A single T-SQL SELECT statement to validate.
    """
    guard.validate_read_only(sql)
    try:
        plan_xml = db.get_estimated_plan(sql)
    except db.ConfigError:
        raise
    except Exception as exc:
        return _as_json({"valid": False, "error": str(exc)})
    summary = plan.parse_plan_summary(plan_xml)
    return _as_json(
        {
            "valid": True,
            "statement_type": summary.statement_type,
            "statement_cost": summary.statement_cost,
            "estimated_rows": summary.estimated_rows,
        }
    )


@mcp.tool()
def explain_query(sql: str) -> str:
    """Explain how SQL Server would execute a query without running it.

    Args:
        sql: A single T-SQL SELECT statement to explain.
    """
    guard.validate_read_only(sql)
    try:
        plan_xml = db.get_estimated_plan(sql)
    except db.ConfigError:
        raise
    except Exception as exc:
        return _as_json({"error": str(exc)})
    details = plan.parse_plan_details(plan_xml)
    return _as_json(
        {
            "statement_type": details.statement_type,
            "statement_cost": details.statement_cost,
            "estimated_rows": details.estimated_rows,
            "operators": [
                {
                    "node_id": op.node_id,
                    "physical_op": op.physical_op,
                    "logical_op": op.logical_op,
                    "estimated_rows": op.estimated_rows,
                    "estimated_cpu": op.estimated_cpu,
                    "estimated_io": op.estimated_io,
                    "object": op.object_name,
                }
                for op in details.operators
            ],
            "missing_indexes": [
                {
                    "impact": idx.impact,
                    "schema": idx.schema,
                    "table": idx.table,
                    "columns": [
                        {"usage": column.usage, "name": column.name} for column in idx.columns
                    ],
                }
                for idx in details.missing_indexes
            ],
            "warnings": details.warnings,
        }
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


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logger.info("sql-server-mcp %s", __version__)
    mcp.run()


if __name__ == "__main__":
    main()

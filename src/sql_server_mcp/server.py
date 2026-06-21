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


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logger.info("sql-server-mcp %s", __version__)
    mcp.run()


if __name__ == "__main__":
    main()

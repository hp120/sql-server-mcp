# Runs against a real SQL Server seeded with tests/seed.sql.
# Skipped unless MSSQL_TEST_CONNECTION_STRING is set.
# Start the bundled database with `docker compose up -d`; see the README for the full command.

import os

import pyodbc
import pytest

from sql_server_mcp import db, guard, plan

TEST_CONNECTION_STRING = os.getenv("MSSQL_TEST_CONNECTION_STRING")

pytestmark = pytest.mark.skipif(
    not TEST_CONNECTION_STRING,
    reason="MSSQL_TEST_CONNECTION_STRING is not set",
)


@pytest.fixture(autouse=True)
def connection_env(monkeypatch):
    monkeypatch.setenv("MSSQL_CONNECTION_STRING", TEST_CONNECTION_STRING or "")
    monkeypatch.delenv("SQL_MCP_PROFILES", raising=False)
    monkeypatch.delenv("SQL_MCP_DEFAULT_PROFILE", raising=False)


def test_list_tables_returns_seeded_tables():
    tables = {row["table"] for row in db.list_tables()}
    expected = {"departments", "employees", "customers", "products", "orders", "order_items"}
    assert expected <= tables


def test_describe_table_reports_columns_and_primary_key():
    columns = db.describe_table("dbo.orders")
    by_name = {column["name"]: column for column in columns}
    assert by_name["id"]["primary_key"] is True
    assert by_name["customer_id"]["primary_key"] is False
    assert by_name["status"]["data_type"] == "nvarchar"


def test_read_query_applies_limit_and_truncation_flag():
    result = db.execute_query("SELECT id, total FROM dbo.orders ORDER BY id", limit=5)
    assert result["columns"] == ["id", "total"]
    assert result["row_count"] == 5
    assert result["truncated"] is True
    assert [row[0] for row in result["rows"]] == [1, 2, 3, 4, 5]
    assert result["elapsed_ms"] >= 0


def test_complex_window_function_query():
    sql = """
        WITH ranked AS (
            SELECT
                customer_id,
                id AS order_id,
                total,
                ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY total DESC) AS rn,
                SUM(total) OVER (PARTITION BY customer_id ORDER BY id
                                 ROWS UNBOUNDED PRECEDING) AS running_total
            FROM dbo.orders
            WHERE status = 'paid'
        )
        SELECT customer_id, order_id, total, running_total
        FROM ranked
        WHERE rn = 1
        ORDER BY customer_id
    """
    guard.validate_read_only(sql)
    result = db.execute_query(sql)
    assert result["row_count"] > 0
    assert result["columns"] == ["customer_id", "order_id", "total", "running_total"]


def test_recursive_cte_builds_org_chart():
    sql = """
        WITH org AS (
            SELECT id, name, manager_id, 0 AS depth
            FROM dbo.employees
            WHERE manager_id IS NULL
            UNION ALL
            SELECT e.id, e.name, e.manager_id, org.depth + 1
            FROM dbo.employees AS e
            JOIN org ON e.manager_id = org.id
        )
        SELECT name, depth FROM org ORDER BY depth, id
    """
    result = db.execute_query(sql)
    assert result["rows"][0][0] == "Meera Shah"
    assert max(row[1] for row in result["rows"]) >= 3


def test_validate_query_accepts_valid_and_reports_invalid_sql():
    plan_xml = db.get_estimated_plan("SELECT id, total FROM dbo.orders WHERE customer_id = 1")
    summary = plan.parse_plan_summary(plan_xml)
    assert summary.statement_type == "SELECT"
    assert summary.statement_cost > 0

    with pytest.raises(pyodbc.Error):
        db.get_estimated_plan("SELECT missing_column FROM dbo.orders")


def test_explain_query_returns_operators():
    sql = (
        "SELECT c.name, SUM(o.total) AS spent "
        "FROM dbo.customers AS c JOIN dbo.orders AS o ON o.customer_id = c.id "
        "GROUP BY c.name"
    )
    details = plan.parse_plan_details(db.get_estimated_plan(sql))
    assert details.operators
    assert any(op.object_name for op in details.operators)


def test_find_column_and_search_schema():
    matches = db.find_column("customer_id", limit=10)
    assert any(row["table"] == "orders" and row["column"] == "customer_id" for row in matches)

    schema_matches = db.search_schema("orders", limit=20)
    assert any(row["object_type"] == "TABLE" and row["table"] == "orders" for row in schema_matches)

    description_matches = db.search_schema("Line items", limit=20)
    assert any(row["table"] == "order_items" for row in description_matches)


def test_get_relationships_and_mermaid():
    relationships = db.get_relationships()
    pairs = {(row["from_table"], row["to_table"]) for row in relationships}
    assert ("orders", "customers") in pairs
    assert ("order_items", "products") in pairs
    assert ("employees", "employees") in pairs

    mermaid = db.build_mermaid_er(relationships)
    assert mermaid.startswith("erDiagram")
    assert "dbo_orders }o--|| dbo_customers" in mermaid


def test_sample_rows_validates_table_name():
    result = db.sample_rows("orders", limit=3)
    assert result["row_count"] == 3
    assert "total" in result["columns"]

    with pytest.raises(ValueError, match="not found"):
        db.sample_rows("not_a_table")


def test_guard_blocks_writes_before_they_reach_the_database():
    with pytest.raises(guard.QueryNotReadOnlyError):
        guard.validate_read_only("DELETE FROM dbo.orders")

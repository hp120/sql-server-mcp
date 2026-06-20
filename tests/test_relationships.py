from sql_server_mcp.db import build_mermaid_er


def _rel(constraint, from_table, from_column, to_table):
    return {
        "constraint": constraint,
        "from_schema": "dbo",
        "from_table": from_table,
        "from_column": from_column,
        "to_schema": "dbo",
        "to_table": to_table,
        "to_column": "id",
    }


def test_build_mermaid_er_groups_columns_per_constraint():
    relationships = [
        _rel("FK_order_items_order", "order_items", "order_id", "orders"),
        _rel("FK_order_items_product", "order_items", "product_id", "products"),
    ]
    mermaid = build_mermaid_er(relationships)
    assert mermaid.splitlines()[0] == "erDiagram"
    assert 'dbo_order_items }o--|| dbo_orders : "FK_order_items_order (order_id)"' in mermaid
    assert 'dbo_order_items }o--|| dbo_products : "FK_order_items_product (product_id)"' in mermaid


def test_build_mermaid_er_merges_composite_foreign_keys():
    relationships = [
        _rel("FK_items", "order_items", "order_id", "orders"),
        _rel("FK_items", "order_items", "product_id", "orders"),
    ]
    mermaid = build_mermaid_er(relationships)
    assert 'dbo_order_items }o--|| dbo_orders : "FK_items (order_id, product_id)"' in mermaid


def test_build_mermaid_er_sanitizes_identifiers():
    relationships = [
        {
            **_rel("FK odd name", "line-items", "order id", "order headers"),
            "from_schema": "sales-eu",
        }
    ]
    mermaid = build_mermaid_er(relationships)
    assert 'sales_eu_line_items }o--|| dbo_order_headers : "FK odd name (order id)"' in mermaid


def test_build_mermaid_er_handles_empty_input():
    assert build_mermaid_er([]) == "erDiagram"

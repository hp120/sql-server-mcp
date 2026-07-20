from pathlib import Path

import pytest

from sql_server_mcp.plan import PlanParseError, parse_plan_details, parse_plan_summary

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_PLAN_XML = (FIXTURES / "plan_basic.xml").read_text(encoding="utf-8")
FULL_PLAN_XML = (FIXTURES / "plan_full.xml").read_text(encoding="utf-8")


def test_parse_plan_summary():
    summary = parse_plan_summary(SAMPLE_PLAN_XML)
    assert summary.statement_type == "SELECT"
    assert summary.statement_cost == pytest.approx(1.23456)
    assert summary.estimated_rows == pytest.approx(250.0)


@pytest.mark.parametrize(
    "xml_text",
    [
        "",
        "   ",
        "<not-valid",
        "<ShowPlanXML></ShowPlanXML>",
    ],
)
def test_parse_plan_summary_rejects_invalid_xml(xml_text):
    with pytest.raises(PlanParseError):
        parse_plan_summary(xml_text)


def test_parse_plan_details_extracts_operators_indexes_and_warnings():
    details = parse_plan_details(FULL_PLAN_XML)
    assert details.statement_type == "SELECT"
    assert details.statement_cost == pytest.approx(4.5678)
    assert details.estimated_rows == pytest.approx(1200.0)

    assert [op.node_id for op in details.operators] == ["0", "1", "2"]
    assert details.operators[0].physical_op == "Hash Match"
    assert details.operators[0].logical_op == "Inner Join"
    assert details.operators[0].object_name is None
    assert details.operators[1].object_name == "dbo.customers.PK_customers"
    assert details.operators[2].object_name == "dbo.orders.PK_orders"
    assert details.operators[2].estimated_cpu == pytest.approx(0.2)

    assert details.warnings == ["SpillToTempDb"]

    assert len(details.missing_indexes) == 1
    hint = details.missing_indexes[0]
    assert hint.impact == pytest.approx(87.42)
    assert (hint.schema, hint.table) == ("dbo", "orders")
    assert [(column.usage, column.name) for column in hint.columns] == [
        ("EQUALITY", "customer_id"),
        ("EQUALITY", "status"),
        ("INEQUALITY", "ordered_at"),
        ("INCLUDE", "total"),
    ]

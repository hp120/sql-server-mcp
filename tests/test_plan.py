from pathlib import Path

import pytest

from sql_server_mcp.plan import PlanParseError, parse_plan_summary

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_PLAN_XML = (FIXTURES / "plan_basic.xml").read_text(encoding="utf-8")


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

"""ShowPlan XML parsing helpers."""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass


class PlanParseError(ValueError):
    """Raised when ShowPlan XML cannot be parsed."""


@dataclass
class PlanSummary:
    statement_type: str
    statement_cost: float
    estimated_rows: float


_XML_DECL_RE = re.compile(r"^\s*<\?xml[^>]*\?>", re.IGNORECASE)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find_first(root: ET.Element, name: str) -> ET.Element | None:
    for element in root.iter():
        if _local_name(element.tag) == name:
            return element
    return None


def _to_float(value: str | None, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except ValueError:
        return default


def parse_xml(xml_text: str) -> ET.Element:
    # SQL Server sends an encoding declaration that ElementTree rejects on str input
    if not xml_text or not xml_text.strip():
        raise PlanParseError("SQL Server returned an empty ShowPlan document.")
    cleaned = _XML_DECL_RE.sub("", xml_text, count=1)
    try:
        return ET.fromstring(cleaned)
    except ET.ParseError as exc:
        raise PlanParseError(f"Invalid ShowPlan XML: {exc}") from exc


def parse_plan_summary(xml_text: str) -> PlanSummary:
    root = parse_xml(xml_text)
    stmt = _find_first(root, "StmtSimple")
    if stmt is None:
        raise PlanParseError("ShowPlan XML does not contain a StmtSimple element.")
    return PlanSummary(
        statement_type=stmt.get("StatementType", "UNKNOWN"),
        statement_cost=round(_to_float(stmt.get("StatementSubTreeCost")), 6),
        estimated_rows=_to_float(stmt.get("StatementEstRows")),
    )

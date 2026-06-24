"""ShowPlan XML parsing helpers."""

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass, field


class PlanParseError(ValueError):
    """Raised when ShowPlan XML cannot be parsed."""


@dataclass
class PlanSummary:
    statement_type: str
    statement_cost: float
    estimated_rows: float


@dataclass
class PlanOperator:
    node_id: str | None
    physical_op: str
    logical_op: str
    estimated_rows: float
    estimated_cpu: float
    estimated_io: float
    object_name: str | None = None


@dataclass
class MissingIndexColumn:
    usage: str
    name: str


@dataclass
class MissingIndex:
    impact: float
    schema: str
    table: str
    columns: list[MissingIndexColumn] = field(default_factory=list)


@dataclass
class PlanDetails:
    statement_type: str
    statement_cost: float
    estimated_rows: float
    operators: list[PlanOperator] = field(default_factory=list)
    missing_indexes: list[MissingIndex] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


_XML_DECL_RE = re.compile(r"^\s*<\?xml[^>]*\?>", re.IGNORECASE)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _iter_elements(root: ET.Element, name: str) -> Iterator[ET.Element]:
    for element in root.iter():
        if _local_name(element.tag) == name:
            yield element


def _find_first(root: ET.Element, name: str) -> ET.Element | None:
    return next(_iter_elements(root, name), None)


def _to_float(value: str | None, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _unquote_identifier(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value.startswith("[") and value.endswith("]"):
        return value[1:-1].replace("]]", "]")
    return value


def parse_xml(xml_text: str) -> ET.Element:
    # SQL Server sends an encoding declaration that ElementTree rejects on str input
    if not xml_text or not xml_text.strip():
        raise PlanParseError("SQL Server returned an empty ShowPlan document.")
    cleaned = _XML_DECL_RE.sub("", xml_text, count=1)
    try:
        return ET.fromstring(cleaned)
    except ET.ParseError as exc:
        raise PlanParseError(f"Invalid ShowPlan XML: {exc}") from exc


def _require_statement(root: ET.Element) -> ET.Element:
    stmt = _find_first(root, "StmtSimple")
    if stmt is None:
        raise PlanParseError("ShowPlan XML does not contain a StmtSimple element.")
    return stmt


def parse_plan_summary(xml_text: str) -> PlanSummary:
    stmt = _require_statement(parse_xml(xml_text))
    return PlanSummary(
        statement_type=stmt.get("StatementType", "UNKNOWN"),
        statement_cost=round(_to_float(stmt.get("StatementSubTreeCost")), 6),
        estimated_rows=_to_float(stmt.get("StatementEstRows")),
    )


def _operator_object(rel_op: ET.Element) -> str | None:
    queue = [child for child in list(rel_op) if _local_name(child.tag) != "RelOp"]
    while queue:
        element = queue.pop(0)
        if _local_name(element.tag) == "Object":
            parts = [
                _unquote_identifier(element.get(attribute, ""))
                for attribute in ("Schema", "Table", "Index")
            ]
            joined = ".".join(part for part in parts if part)
            return joined or None
        queue.extend(child for child in list(element) if _local_name(child.tag) != "RelOp")
    return None


def _parse_operators(root: ET.Element) -> list[PlanOperator]:
    operators: list[PlanOperator] = []
    for rel_op in _iter_elements(root, "RelOp"):
        operators.append(
            PlanOperator(
                node_id=rel_op.get("NodeId"),
                physical_op=rel_op.get("PhysicalOp", ""),
                logical_op=rel_op.get("LogicalOp", ""),
                estimated_rows=_to_float(rel_op.get("EstimateRows")),
                estimated_cpu=_to_float(rel_op.get("EstimateCPU")),
                estimated_io=_to_float(rel_op.get("EstimateIO")),
                object_name=_operator_object(rel_op),
            )
        )
    return operators


def _parse_missing_indexes(root: ET.Element) -> list[MissingIndex]:
    missing_indexes: list[MissingIndex] = []
    for group in _iter_elements(root, "MissingIndexGroup"):
        impact = _to_float(group.get("Impact"))
        for missing in _iter_elements(group, "MissingIndex"):
            columns: list[MissingIndexColumn] = []
            for column_group in _iter_elements(missing, "ColumnGroup"):
                usage = column_group.get("Usage", "UNKNOWN")
                for column in _iter_elements(column_group, "Column"):
                    columns.append(
                        MissingIndexColumn(
                            usage=usage,
                            name=_unquote_identifier(column.get("Name", "")),
                        )
                    )
            missing_indexes.append(
                MissingIndex(
                    impact=impact,
                    schema=_unquote_identifier(missing.get("Schema", "")),
                    table=_unquote_identifier(missing.get("Table", "")),
                    columns=columns,
                )
            )
    return missing_indexes


def _parse_warnings(root: ET.Element) -> list[str]:
    warnings: list[str] = []
    for container in _iter_elements(root, "Warnings"):
        for child in container:
            name = _local_name(child.tag)
            if name not in warnings:
                warnings.append(name)
    return warnings


def parse_plan_details(xml_text: str) -> PlanDetails:
    root = parse_xml(xml_text)
    stmt = _require_statement(root)
    return PlanDetails(
        statement_type=stmt.get("StatementType", "UNKNOWN"),
        statement_cost=round(_to_float(stmt.get("StatementSubTreeCost")), 6),
        estimated_rows=_to_float(stmt.get("StatementEstRows")),
        operators=_parse_operators(root),
        missing_indexes=_parse_missing_indexes(root),
        warnings=_parse_warnings(root),
    )

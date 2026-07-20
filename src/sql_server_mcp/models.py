"""Structured output models for the MCP tools."""

from typing import Any

from pydantic import BaseModel, Field


class QueryResult(BaseModel):
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool
    elapsed_ms: float


class TableInfo(BaseModel):
    schema_name: str
    table_name: str
    table_type: str


class TablesResult(BaseModel):
    tables: list[TableInfo]


class ColumnInfo(BaseModel):
    name: str
    data_type: str
    max_length: int | None = None
    nullable: bool
    default: str | None = None
    primary_key: bool


class TableDescription(BaseModel):
    table: str
    columns: list[ColumnInfo]


class ColumnMatch(BaseModel):
    schema_name: str
    table_name: str
    column_name: str
    data_type: str
    nullable: bool


class ColumnMatches(BaseModel):
    matches: list[ColumnMatch]


class SchemaMatch(BaseModel):
    object_type: str
    schema_name: str
    table_name: str
    column_name: str | None = None
    description: str | None = None


class SchemaMatches(BaseModel):
    matches: list[SchemaMatch]


class Relationship(BaseModel):
    constraint: str
    from_schema: str
    from_table: str
    from_column: str
    to_schema: str
    to_table: str
    to_column: str


class Relationships(BaseModel):
    relationships: list[Relationship]
    mermaid: str


class ValidationResult(BaseModel):
    valid: bool
    statement_type: str | None = None
    statement_cost: float | None = None
    estimated_rows: float | None = None
    error: str | None = None


class PlanOperator(BaseModel):
    node_id: str | None = None
    physical_op: str
    logical_op: str
    estimated_rows: float
    estimated_cpu: float
    estimated_io: float
    object: str | None = None


class MissingIndexColumn(BaseModel):
    usage: str
    name: str


class MissingIndex(BaseModel):
    impact: float
    schema_name: str
    table_name: str
    columns: list[MissingIndexColumn] = Field(default_factory=list)


class ExplainPlan(BaseModel):
    statement_type: str | None = None
    statement_cost: float | None = None
    estimated_rows: float | None = None
    operators: list[PlanOperator] = Field(default_factory=list)
    missing_indexes: list[MissingIndex] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None

# Changelog

## [2.0.0] - 2026-07-19

### Added

- Schema tools: `find_column`, `search_schema` (including `MS_Description` comments),
  `get_relationships` with Mermaid `erDiagram` output, and `sample_rows`.
- `validate_query`: compiles a statement with `SET SHOWPLAN_XML ON` and returns the
  estimated cost and rows without running it.
- `explain_query`: operators, estimated CPU/IO, missing index hints and plan warnings.
- MCP resources (`mssql://schema/tables`, `mssql://schema/tables/{table_name}`,
  `mssql://schema/relationships`) and prompts (`explore_database`, `explain_query`,
  `investigate_slow_query`).
- Pydantic structured output and read-only tool annotations for every tool.
- Streamable HTTP transport (`MCP_TRANSPORT=streamable-http`), progress notifications and
  request cancellation, which cancels the running SQL Server query.
- Named connection profiles (`SQL_MCP_PROFILES`), Azure AD authentication and ODBC
  connection pooling.
- Docker Compose SQL Server 2022 demo database, integration tests and a CI integration job.
- Example queries in `examples/queries.md`.

### Changed

- Replaced the keyword blacklist with sqlglot T-SQL AST validation.
- Tools return Pydantic models (structured content) instead of raw JSON strings, and
  `describe_table` raises for unknown tables.
- Connection settings moved to profiles; `MSSQL_CONNECTION_STRING` still works as the
  `default` profile.
- Requires MCP Python SDK 1.10+ (`mcp>=1.10,<2`).

### Security

- Read-only checks now reject `SELECT ... INTO`, `EXEC`/`sp_executesql`,
  `OPENROWSET`/`OPENQUERY`, `DBCC`, `WAITFOR`, `GO` batches and multiple statements at the
  AST level.
- LIKE wildcards in schema searches are escaped.

## [1.0.0] - 2025-01-10

### Added

- MCP server over stdio built on the low-level `mcp.server.Server` API.
- `read_query` for a single read-only `SELECT`, with a row limit (default 100, max 1000) and
  a 30 second query timeout.
- `list_tables` and `describe_table` tools.
- Keyword-based SELECT-only guard that rejects DML, DDL, `EXEC`, `xp_*`, `OPENROWSET` and
  multiple statements.
- JSON-friendly conversion for dates, decimals and binary values.
- Guard unit tests and a GitHub Actions workflow running Ruff and pytest.

[1.0.0]: https://github.com/hp120/sql-server-mcp/releases/tag/v1.0.0
[2.0.0]: https://github.com/hp120/sql-server-mcp/releases/tag/v2.0.0

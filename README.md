# sql-server-mcp

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

A read-only [Model Context Protocol](https://modelcontextprotocol.io) server for Microsoft
SQL Server, written in Python.

It gives MCP clients like Claude Desktop, Claude Code and MCP Inspector a safe way to
explore a database schema, write and validate complex T-SQL, look at execution plans and
run `SELECT` queries. There is no tool that can modify data or schema.

## Features

- Read-only by design: every query goes through a sqlglot T-SQL AST check, and write tools
  simply do not exist
- Schema tools: list tables, describe columns, search names and `MS_Description` comments,
  foreign keys as a Mermaid ER diagram, sample rows
- Complex T-SQL support: CTEs, recursive CTEs, window functions, `PIVOT`, `FOR JSON` and
  set operations
- Query plans: `validate_query` compiles a statement without running it, `explain_query`
  returns operators, estimated costs, missing-index hints and warnings
- Modern MCP: tool annotations, structured output schemas, schema resources, workflow
  prompts, progress notifications, cancellation, stdio and Streamable HTTP
- Connection profiles for SQL auth, Windows/trusted auth and Azure AD (default, password,
  service principal, managed identity, integrated)
- 80+ unit tests, plus integration tests against SQL Server 2022 in Docker

## Architecture

```mermaid
flowchart LR
    Client["MCP client<br/>(Claude Desktop / Claude Code / Inspector)"]
    subgraph Server["sql-server-mcp"]
        direction TB
        Transport["Transport<br/>stdio or Streamable HTTP"]
        Tools["Tools<br/>query · schema · explain"]
        Resources["Resources<br/>mssql://schema/..."]
        Prompts["Prompts<br/>explore · explain · tune"]
        Guard["1 · AST guard<br/>sqlglot T-SQL"]
        Plan["2 · SHOWPLAN_XML dry-run<br/>cost & missing indexes"]
        Limits["3 · Limits<br/>rows · timeout · cancellation"]
    end
    Config["Connection profiles<br/>SQL_MCP_PROFILES · Azure AD"]
    DB[("Microsoft SQL Server<br/>read-only login")]
    Client -->|"MCP protocol"| Transport
    Transport --> Tools
    Transport --> Resources
    Transport --> Prompts
    Tools --> Guard --> Plan --> Limits --> DB
    Config --> DB
```

## Security model

The server is built so a prompt-injected model still cannot write to your database.

| Layer | What it does |
| --- | --- |
| **AST validation** (`guard.py`) | Queries are parsed with sqlglot's T-SQL dialect. Only a single `SELECT`, set operation or subquery is allowed. DML, DDL, `EXEC`, `SELECT ... INTO`, `GO` batches and dangerous functions (`OPENROWSET`, `OPENQUERY`, `OPENXML`, `xp_*`, `sp_*`, `DBCC`, `WAITFOR`, `BACKUP`, ...) are rejected. Comments and string literals are understood, so `SELECT '; DROP TABLE x'` does not confuse the parser. |
| **Dry-run plans** | `validate_query` and `explain_query` use `SET SHOWPLAN_XML ON`. SQL Server compiles the statement, which checks objects and columns and estimates cost, but never executes it. |
| **Resource limits** | 30 second query timeout, 1000 row ceiling (default 100) with a `truncated` flag, 1 to 500 limits on metadata searches, 30 second login timeout. |
| **Cancellation** | Queries run in a worker thread. When the client cancels a request, the server calls `cursor.cancel()` so SQL Server aborts the query. |
| **Least privilege** | Connect as a `db_datareader` login. Reporting profiles can add `ApplicationIntent=ReadOnly` or point at a readable replica. |
| **Tool annotations** | Every tool advertises `readOnlyHint: true`, `destructiveHint: false`, `idempotentHint: true`, `openWorldHint: false`. |

### Read-only login

```sql
CREATE LOGIN mcp_readonly WITH PASSWORD = 'use-a-strong-password';
CREATE USER mcp_readonly FOR LOGIN mcp_readonly;
ALTER ROLE db_datareader ADD MEMBER mcp_readonly;
```

## Tools

Every tool returns structured output (`outputSchema` + `structuredContent`) and takes an
optional `profile` argument to choose a connection profile.

| Tool | Arguments | Description |
| --- | --- | --- |
| `read_query` | `sql`, `limit` (1-1000, default 100), `profile` | Run one validated `SELECT`. Returns `columns`, `rows`, `row_count`, `truncated` and `elapsed_ms`. CTEs, recursive CTEs, window functions, `PIVOT` and set operations all work. |
| `list_tables` | `profile` | Tables and views with schema and type. |
| `describe_table` | `table_name` (`table` or `schema.table`), `profile` | Columns, data types, lengths, nullability, defaults and primary-key flags. |
| `find_column` | `pattern`, `limit` (1-500, default 50), `profile` | Case-insensitive substring search over column names and table names. LIKE wildcards are escaped. |
| `search_schema` | `keyword`, `limit` (1-500, default 50), `profile` | Search table/view names, column names and `MS_Description` comments. |
| `get_relationships` | `table` (optional), `profile` | Foreign keys plus a Mermaid `erDiagram` you can render as-is. |
| `sample_rows` | `table`, `limit` (1-100, default 5), `profile` | Preview a few rows so the model sees real value shapes. The table name is checked against `INFORMATION_SCHEMA` first. |
| `validate_query` | `sql`, `profile` | Compile with `SET SHOWPLAN_XML ON` without executing. Returns `valid`, `statement_type`, `statement_cost` and `estimated_rows`, or an error. |
| `explain_query` | `sql`, `profile` | Operator list with estimated CPU/IO/rows, missing-index hints and plan warnings. |

### Resources

| URI | Description |
| --- | --- |
| `mssql://schema/tables` | All tables and views (JSON) |
| `mssql://schema/tables/{table_name}` | Column metadata for one table or view |
| `mssql://schema/relationships` | Foreign keys and a Mermaid ER diagram |

### Prompts

| Prompt | Arguments | Purpose |
| --- | --- | --- |
| `explore_database` | `question` | Schema-first workflow for answering a data question: search, describe, relationships, validate, query. |
| `explain_query` | `sql` | Explain what a query returns and how SQL Server plans to run it. |
| `investigate_slow_query` | `sql` | Look at expensive operators, missing indexes and rewrite options. |

## Quick start

### 1. Install

```bash
git clone https://github.com/hp120/sql-server-mcp.git
cd sql-server-mcp

python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

You need [ODBC Driver 18 for SQL Server](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server)
on the machine running the server.

### 2. Start the demo database (optional)

`docker-compose.yml` starts SQL Server 2022 and seeds a `McpDemo` database with
departments, employees (a self-referencing org chart), customers, products, orders and
order items:

```bash
docker compose up -d
```

### 3. Configure

Copy `.env.example` to `.env` and pick one of the two connection styles.

**Named profiles (recommended).** `SQL_MCP_PROFILES` is a JSON object of profile name to
connection string or structured settings:

```dotenv
SQL_MCP_PROFILES={"default": {"server": "localhost,1433", "database": "McpDemo", "auth": "sql", "username": "sa", "password": "McpDemo_Passw0rd!", "encrypt": "no", "trust_server_certificate": "yes"}, "reporting": {"server": "replica,1433", "database": "McpDemo", "auth": "sql", "username": "mcp_readonly", "password": "change-me", "application_intent": "ReadOnly"}}
SQL_MCP_DEFAULT_PROFILE=default
```

**Legacy single connection.** Still works, and becomes the `default` profile:

```dotenv
MSSQL_CONNECTION_STRING=Driver={ODBC Driver 18 for SQL Server};Server=localhost,1433;Database=McpDemo;UID=mcp_readonly;PWD=change-me;Encrypt=yes;TrustServerCertificate=no
```

### 4. Connect your MCP client

**Claude Desktop** (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "sql-server": {
      "command": "/absolute/path/to/sql-server-mcp/.venv/bin/python",
      "args": ["-m", "sql_server_mcp"],
      "env": {
        "MSSQL_CONNECTION_STRING": "Driver={ODBC Driver 18 for SQL Server};Server=localhost,1433;Database=McpDemo;UID=mcp_readonly;PWD=change-me;Encrypt=yes;TrustServerCertificate=yes"
      }
    }
  }
}
```

**Claude Code**:

```bash
claude mcp add sql-server \
  -e MSSQL_CONNECTION_STRING="Driver={ODBC Driver 18 for SQL Server};Server=localhost,1433;Database=McpDemo;UID=mcp_readonly;PWD=change-me;Encrypt=yes;TrustServerCertificate=yes" \
  -- /absolute/path/to/sql-server-mcp/.venv/bin/python -m sql_server_mcp
```

**MCP Inspector**:

```bash
npx @modelcontextprotocol/inspector python -m sql_server_mcp
```

**Streamable HTTP** (stdio is the default transport):

```bash
MCP_TRANSPORT=streamable-http MCP_HOST=127.0.0.1 MCP_PORT=8000 python -m sql_server_mcp
# MCP endpoint: http://127.0.0.1:8000/mcp
```

The HTTP transport has no authentication of its own. Keep it bound to `127.0.0.1` (the
default) or put it behind an authenticated proxy.

## Configuration reference

### Profile fields (`SQL_MCP_PROFILES`)

Each profile is either a full ODBC connection string or an object with these fields:

| Field | Default | Notes |
| --- | --- | --- |
| `connection_string` | none | Used as-is; other fields are ignored |
| `server` | required | e.g. `localhost,1433` or `myserver.database.windows.net` |
| `database` | required | |
| `auth` | `sql` | See the auth table below |
| `username` / `password` | none | SQL login, or client id / secret for `aad-service-principal` |
| `driver` | `ODBC Driver 18 for SQL Server` | Can also be set with `SQL_MCP_ODBC_DRIVER` |
| `encrypt` | `yes` | `yes`/`no`/`true`/`false`/`mandatory`/`optional` |
| `trust_server_certificate` | `no` | Set to `yes` for local containers with self-signed certs |
| `application_intent` | none | e.g. `ReadOnly` to route to a readable replica |
| `extra` | none | Raw `Key=Value;...` appended to the connection string |

### Authentication modes

| `auth` value | ODBC setting | Notes |
| --- | --- | --- |
| `sql` (default) | `UID` / `PWD` | Standard SQL Server login |
| `trusted` | `Trusted_Connection=yes` | Windows integrated auth |
| `aad-default` | `Authentication=ActiveDirectoryDefault` | Picks up Azure CLI, environment or managed identity automatically |
| `aad-password` | `Authentication=ActiveDirectoryPassword` | Needs `username` and `password` |
| `aad-service-principal` | `Authentication=ActiveDirectoryServicePrincipal` | `username` is the client id, `password` the client secret |
| `aad-managed-identity` | `Authentication=ActiveDirectoryManagedIdentity` | Optional `username` for a user-assigned client id |
| `aad-integrated` | `Authentication=ActiveDirectoryIntegrated` | Federated Windows login |

The `azure-ad-*` spellings are accepted as aliases.

### Environment variables

| Variable | Description |
| --- | --- |
| `SQL_MCP_PROFILES` | JSON object of named connection profiles |
| `SQL_MCP_DEFAULT_PROFILE` | Profile used when a tool call leaves out `profile` (default `default`) |
| `SQL_MCP_ODBC_DRIVER` | Default ODBC driver name for structured profiles |
| `MSSQL_CONNECTION_STRING` | Single connection string, used as the `default` profile when `SQL_MCP_PROFILES` is unset |
| `MCP_TRANSPORT` | `stdio` (default) or `streamable-http` (alias `http`) |
| `MCP_HOST` / `MCP_PORT` | Bind address for Streamable HTTP (default `127.0.0.1` / `8000`) |

## Demo walkthrough

> **You:** Which 3 products drove the most revenue in paid orders, and how did monthly
> revenue trend over the last year?

Starting from the `explore_database` prompt, the client usually does something like:

1. `search_schema(keyword="order")` and finds `orders`, `order_items` and their descriptions
2. `describe_table("orders")` and `describe_table("order_items")` for columns, types and PKs
3. `get_relationships(table="order_items")` to confirm the joins `order_items -> orders` and
   `order_items -> products`
4. `validate_query(sql=...)` to check cost and estimated rows without running anything
5. `explain_query(sql=...)` for the operator breakdown and missing-index hints
6. `read_query(sql=...)` for the actual rows

The final query:

```sql
SELECT TOP (3)
    p.name AS product_name,
    SUM(oi.quantity * oi.unit_price) AS revenue
FROM dbo.order_items AS oi
JOIN dbo.orders AS o ON o.id = oi.order_id
JOIN dbo.products AS p ON p.id = oi.product_id
WHERE o.status = 'paid'
GROUP BY p.name
ORDER BY revenue DESC;
```

More examples, including recursive CTEs, window functions, `PIVOT`, `LAG` and `NTILE`, are
in [`examples/queries.md`](examples/queries.md).

## Testing

```bash
# Unit tests (no database needed)
pytest -q

# Integration tests against the docker-compose database
docker compose up -d
export MSSQL_TEST_CONNECTION_STRING='Driver={ODBC Driver 18 for SQL Server};Server=localhost,1433;Database=McpDemo;UID=sa;PWD=McpDemo_Passw0rd!;TrustServerCertificate=yes'
pytest tests/test_integration.py -v
```

CI runs Ruff and the unit tests on Python 3.10 to 3.12. A second job starts SQL Server 2022
as a service container, seeds it with `tests/seed.sql` and runs the integration tests.

## Project layout

```text
src/sql_server_mcp/
├── __main__.py   # python -m sql_server_mcp
├── server.py     # FastMCP tools, resources, prompts, transports
├── guard.py      # sqlglot-based read-only AST validation
├── db.py         # pyodbc access, limits, cancellation, schema queries
├── plan.py       # ShowPlan XML parsing (cost, operators, missing indexes, warnings)
├── config.py     # connection profiles and Azure AD auth
└── models.py     # Pydantic structured-output models
examples/
└── queries.md    # complex T-SQL that passes the guard
tests/
├── seed.sql                     # McpDemo schema + deterministic data
├── test_guard.py                # AST guard allow/reject matrix
├── test_plan.py                 # ShowPlan XML parsing fixtures
├── test_config.py               # profile and Azure AD connection string building
├── test_db_helpers.py           # LIKE escaping, table name parsing, limits
├── test_relationships.py        # Mermaid ER rendering
├── test_server_registration.py  # tools, annotations, structured output, cancellation
└── test_integration.py          # real SQL Server tests (skipped without env var)
```

## License

[MIT](LICENSE) © Harsh Patel

# sql-server-mcp

A read-only MCP server for Microsoft SQL Server. It lets MCP clients look at the database
schema and run SELECT queries without being able to modify anything.

Built on the official MCP Python SDK over stdio and `pyodbc`.

## Requirements

- Python 3.10+
- ODBC Driver 18 for SQL Server
- A SQL Server database and a read-only login

## Setup

```bash
git clone https://github.com/hp120/sql-server-mcp.git
cd sql-server-mcp

python -m venv .venv
source .venv/bin/activate
pip install -e .
```

Copy `.env.example` to `.env` and put your connection string in it:

```dotenv
MSSQL_CONNECTION_STRING=Driver={ODBC Driver 18 for SQL Server};Server=localhost,1433;Database=MyDatabase;UID=readonly_user;PWD=change-me;Encrypt=yes;TrustServerCertificate=no
```

For the database user, `db_datareader` is enough:

```sql
CREATE LOGIN mcp_readonly WITH PASSWORD = '...';
CREATE USER mcp_readonly FOR LOGIN mcp_readonly;
ALTER ROLE db_datareader ADD MEMBER mcp_readonly;
```

## Tools

- `read_query(sql, limit)` - run one SELECT / WITH statement. Default limit 100 rows, max 1000.
- `list_tables()` - tables and views in the current database.
- `describe_table(table_name)` - columns, types and primary keys. Accepts `table` or `schema.table`.

Queries are checked for non-SELECT statements before they run, capped at 1000 rows and time
out after 30 seconds.

## Claude Desktop

```json
{
  "mcpServers": {
    "sql-server": {
      "command": "/path/to/sql-server-mcp/.venv/bin/python",
      "args": ["-m", "sql_server_mcp"],
      "env": {
        "MSSQL_CONNECTION_STRING": "Driver={ODBC Driver 18 for SQL Server};Server=localhost,1433;Database=MyDatabase;UID=readonly_user;PWD=change-me;Encrypt=yes;TrustServerCertificate=yes"
      }
    }
  }
}
```

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

## License

MIT

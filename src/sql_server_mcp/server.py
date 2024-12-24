import asyncio
import json
import logging

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

from sql_server_mcp import __version__, db

log = logging.getLogger("sql-server-mcp")
server = Server("sql-server-mcp")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="read_query",
            description="Run a SELECT query and return the rows as JSON.",
            inputSchema={
                "type": "object",
                "properties": {
                    "sql": {"type": "string", "description": "T-SQL SELECT statement"},
                },
                "required": ["sql"],
            },
        ),
        Tool(
            name="list_tables",
            description="List tables and views in the current database.",
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(
            name="describe_table",
            description="List columns, types and keys for a table or view (schema.table or table).",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {"type": "string"},
                },
                "required": ["table_name"],
            },
        ),
    ]


def _text(payload: object) -> list[TextContent]:
    return [TextContent(type="text", text=json.dumps(payload, indent=2, default=str))]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    if name == "read_query":
        return _text(db.execute_query(arguments["sql"]))

    if name == "list_tables":
        return _text(db.list_tables())

    if name == "describe_table":
        table = arguments["table_name"]
        columns = db.describe_table(table)
        if not columns:
            return _text({"error": f"table not found: {table}"})
        return _text({"table": table, "columns": columns})

    raise ValueError(f"unknown tool: {name}")


async def _run() -> None:
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    log.info("sql-server-mcp %s", __version__)
    asyncio.run(_run())


if __name__ == "__main__":
    main()

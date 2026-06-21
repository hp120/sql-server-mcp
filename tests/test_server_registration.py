import asyncio

import pytest

from sql_server_mcp import server


def test_registers_expected_tools():
    tools = asyncio.run(server.mcp.list_tools())
    assert {tool.name for tool in tools} == {
        "read_query",
        "list_tables",
        "describe_table",
        "find_column",
        "search_schema",
        "get_relationships",
        "sample_rows",
        "validate_query",
        "explain_query",
    }


def test_read_query_rejects_writes():
    with pytest.raises(Exception, match="SELECT"):
        asyncio.run(server.mcp.call_tool("read_query", {"sql": "DELETE FROM dbo.orders"}))

import asyncio
import json
import threading

import pytest

from sql_server_mcp import db, server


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


def test_registers_schema_resources_and_prompts():
    resources = asyncio.run(server.mcp.list_resources())
    templates = asyncio.run(server.mcp.list_resource_templates())
    prompts = asyncio.run(server.mcp.list_prompts())

    assert "mssql://schema/tables" in {str(resource.uri) for resource in resources}
    assert "mssql://schema/relationships" in {str(resource.uri) for resource in resources}
    assert any(
        template.uriTemplate == "mssql://schema/tables/{table_name}" for template in templates
    )
    assert {prompt.name for prompt in prompts} == {
        "explore_database",
        "explain_query",
        "investigate_slow_query",
    }


def test_tools_are_annotated_read_only_and_publish_output_schemas():
    tools = asyncio.run(server.mcp.list_tools())
    for tool in tools:
        assert tool.annotations is not None, tool.name
        assert tool.annotations.readOnlyHint is True, tool.name
        assert tool.annotations.destructiveHint is False, tool.name
        assert tool.annotations.idempotentHint is True, tool.name
        assert tool.outputSchema is not None, tool.name


def test_read_query_returns_structured_content(monkeypatch):
    fake = {
        "columns": ["x"],
        "rows": [[1]],
        "row_count": 1,
        "truncated": False,
        "elapsed_ms": 0.5,
    }
    monkeypatch.setattr(
        server.db, "execute_query", lambda sql, limit=100, **kwargs: fake
    )

    content, structured = asyncio.run(
        server.mcp.call_tool("read_query", {"sql": "SELECT 1 AS x"})
    )

    assert structured == fake
    assert json.loads(content[0].text) == structured


def test_transport_settings_default_to_stdio(monkeypatch):
    monkeypatch.delenv("MCP_TRANSPORT", raising=False)
    assert server._transport_settings() == ("stdio", "", 0)


def test_transport_settings_supports_streamable_http(monkeypatch):
    monkeypatch.setenv("MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("MCP_HOST", "0.0.0.0")
    monkeypatch.setenv("MCP_PORT", "9000")
    assert server._transport_settings() == ("streamable-http", "0.0.0.0", 9000)


def test_transport_settings_falls_back_on_invalid_port(monkeypatch):
    monkeypatch.setenv("MCP_TRANSPORT", "http")
    monkeypatch.setenv("MCP_PORT", "not-a-port")
    assert server._transport_settings() == ("streamable-http", "127.0.0.1", 8000)


def test_read_query_cancellation_cancels_the_cursor(monkeypatch):
    started = threading.Event()
    cancelled = threading.Event()

    class FakeCursor:
        def cancel(self):
            cancelled.set()

    def fake_execute(sql, limit=100, cancel_event=None, on_cursor=None, **kwargs):
        on_cursor(FakeCursor())
        started.set()
        assert cancel_event.wait(5), "cancel event was never set"
        raise db.QueryCancelledError("cancelled")

    monkeypatch.setattr(server.db, "execute_query", fake_execute)

    async def scenario():
        task = asyncio.create_task(server.read_query("SELECT 1", ctx=None))
        await asyncio.to_thread(started.wait, 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert cancelled.is_set()

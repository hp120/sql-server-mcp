import pytest

from sql_server_mcp.guard import QueryNotReadOnlyError, validate_read_only


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "select id, total from dbo.orders",
        "SELECT TOP (10) * FROM dbo.orders ORDER BY id",
        "WITH t AS (SELECT 1 AS x) SELECT * FROM t",
        "SELECT 'delete from orders' AS note",
        "SELECT * FROM dbo.orders -- update later",
        "SELECT 1 /* ; DROP TABLE dbo.orders; */",
    ],
)
def test_allows_select(sql):
    validate_read_only(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "delete from dbo.orders",
        "UPDATE dbo.orders SET status = 'x'",
        "INSERT INTO dbo.orders (id) VALUES (1)",
        "drop table dbo.orders",
        "select * into dbo.backup from dbo.orders",
        "exec xp_cmdshell 'dir'",
        "select 1; delete from dbo.orders",
        "WITH c AS (SELECT 1 AS x) DELETE FROM dbo.orders",
    ],
)
def test_rejects_writes(sql):
    with pytest.raises(QueryNotReadOnlyError):
        validate_read_only(sql)

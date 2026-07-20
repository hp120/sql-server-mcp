import pytest

from sql_server_mcp.guard import QueryNotReadOnlyError, validate_read_only


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "select * from dbo.orders",
        "SELECT * FROM dbo.orders;",
        "(SELECT 1 AS x)",
        "SELECT 1 UNION SELECT 2",
        "SELECT 1 INTERSECT SELECT 2",
        "SELECT 1 EXCEPT SELECT 2",
        "WITH totals AS (SELECT customer_id, SUM(total) AS amount "
        "FROM dbo.orders GROUP BY customer_id) SELECT * FROM totals",
        "SELECT TOP (10) * FROM dbo.orders ORDER BY ordered_at DESC",
        "SELECT ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY ordered_at) AS rn, id, total "
        "FROM dbo.orders",
        "SELECT * FROM (SELECT status, total FROM dbo.orders) AS s "
        "PIVOT (SUM(total) FOR status IN ([paid], [pending])) AS p",
        "SELECT * FROM dbo.orders FOR JSON PATH",
        "SELECT * FROM dbo.orders ORDER BY id OPTION (MAXDOP 1)",
        "SELECT 'DELETE FROM x; xp_cmdshell' AS example",
        "SELECT * FROM dbo.orders -- UPDATE not allowed here",
        "SELECT 1 /* ; DROP TABLE dbo.orders; */",
    ],
)
def test_allows_read_only_queries(sql):
    assert validate_read_only(sql) == sql


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "   ",
        "-- just a comment",
        "UPDATE dbo.orders SET status = 'X'",
        "DELETE FROM dbo.orders",
        "INSERT INTO dbo.orders (id) VALUES (1)",
        "MERGE dbo.orders AS t USING dbo.src AS s ON t.id = s.id WHEN MATCHED THEN DELETE;",
        "DROP TABLE dbo.orders",
        "CREATE TABLE dbo.orders_copy (id int)",
        "ALTER TABLE dbo.orders ADD note nvarchar(100)",
        "TRUNCATE TABLE dbo.orders",
        "USE master",
        "SET NOCOUNT ON",
        "SELECT * INTO dbo.orders_backup FROM dbo.orders",
        "EXEC sp_who",
        "EXEC xp_cmdshell 'dir'",
        "EXEC sp_executesql N'SELECT 1'",
        "DBCC CHECKDB",
        "WAITFOR DELAY '00:00:05'",
        "BACKUP DATABASE demo TO DISK = 'demo.bak'",
        "SELECT * FROM OPENROWSET('SQLNCLI', 'Server=x;', 'SELECT 1') AS r",
        "SELECT * FROM OPENQUERY(linked_server, 'SELECT 1') AS r",
        "SELECT 1; DELETE FROM dbo.orders",
        "SELECT 1\nGO\nSELECT 2",
        "WITH cte AS (SELECT 1 AS x) DELETE FROM dbo.orders",
    ],
)
def test_rejects_non_read_only_statements(sql):
    with pytest.raises(QueryNotReadOnlyError):
        validate_read_only(sql)

import pytest

from sql_server_mcp.db import _clamp_limit, like_pattern, split_table_name


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("email", "%email%"),
        ("100%", "%100[%]%"),
        ("a_b", "%a[_]b%"),
        ("[x]", "%[[]x]%"),
    ],
)
def test_like_pattern_escapes_wildcards(value, expected):
    assert like_pattern(value) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("orders", ("dbo", "orders")),
        ("sales.orders", ("sales", "orders")),
        ("[sales].[orders]", ("sales", "orders")),
        (" [dbo].[Orders] ", ("dbo", "Orders")),
    ],
)
def test_split_table_name(raw, expected):
    assert split_table_name(raw) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(0, 1), (-5, 1), (10, 10), (10_000, 500), ("25", 25), ("bad", 50), (None, 50)],
)
def test_clamp_limit(value, expected):
    assert _clamp_limit(value) == expected

import json

import pytest

from sql_server_mcp import config


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in (
        "SQL_MCP_PROFILES",
        "MSSQL_CONNECTION_STRING",
        "SQL_MCP_DEFAULT_PROFILE",
        "SQL_MCP_ODBC_DRIVER",
    ):
        monkeypatch.delenv(name, raising=False)


def test_legacy_connection_string_becomes_default_profile(monkeypatch):
    monkeypatch.setenv(
        "MSSQL_CONNECTION_STRING",
        "Driver={ODBC Driver 18 for SQL Server};Server=x;Database=y;UID=u;PWD=p",
    )
    profile = config.get_profile()
    assert profile.name == "default"
    assert profile.connection_string.startswith("Driver={ODBC Driver 18 for SQL Server}")


def test_missing_configuration_raises_helpful_error():
    with pytest.raises(config.ProfileConfigError, match="SQL_MCP_PROFILES"):
        config.get_profile()


def test_structured_sql_profile_builds_connection_string(monkeypatch):
    profiles = {
        "default": {
            "server": "localhost,1433",
            "database": "demo",
            "auth": "sql",
            "username": "readonly",
            "password": "secret",
        }
    }
    monkeypatch.setenv("SQL_MCP_PROFILES", json.dumps(profiles))
    profile = config.get_profile()
    assert profile.name == "default"
    parts = profile.connection_string.split(";")
    assert "Driver={ODBC Driver 18 for SQL Server}" in parts
    assert "Server=localhost,1433" in parts
    assert "Database=demo" in parts
    assert "UID=readonly" in parts
    assert "PWD=secret" in parts
    assert "Encrypt=yes" in parts
    assert "TrustServerCertificate=no" in parts
    assert profile.connection_string.endswith(";")


@pytest.mark.parametrize(
    ("auth", "expected"),
    [
        ("aad-default", "Authentication=ActiveDirectoryDefault"),
        ("azure-ad-integrated", "Authentication=ActiveDirectoryIntegrated"),
        ("aad-managed-identity", "Authentication=ActiveDirectoryManagedIdentity"),
    ],
)
def test_azure_ad_auth_modes(monkeypatch, auth, expected):
    profiles = {"azure": {"server": "srv.database.windows.net", "database": "db", "auth": auth}}
    monkeypatch.setenv("SQL_MCP_PROFILES", json.dumps(profiles))
    monkeypatch.setenv("SQL_MCP_DEFAULT_PROFILE", "azure")
    profile = config.get_profile()
    assert profile.name == "azure"
    assert expected in profile.connection_string


def test_aad_service_principal_requires_username(monkeypatch):
    profiles = {"sp": {"server": "srv", "database": "db", "auth": "aad-service-principal"}}
    monkeypatch.setenv("SQL_MCP_PROFILES", json.dumps(profiles))
    with pytest.raises(config.ProfileConfigError, match="username"):
        config.get_profile("sp")


def test_select_named_profile_and_unknown_profile(monkeypatch):
    profiles = {
        "default": "Driver={ODBC Driver 18 for SQL Server};Server=a;Database=b;UID=u;PWD=p",
        "reporting": (
            "Driver={ODBC Driver 18 for SQL Server};Server=c;Database=d;UID=u;PWD=p;"
            "ApplicationIntent=ReadOnly"
        ),
    }
    monkeypatch.setenv("SQL_MCP_PROFILES", json.dumps(profiles))
    assert config.get_profile("reporting").connection_string.endswith("ApplicationIntent=ReadOnly")
    with pytest.raises(config.ProfileConfigError, match="Unknown connection profile"):
        config.get_profile("missing")


def test_profile_options_and_extra(monkeypatch):
    profiles = {
        "replica": {
            "server": "replica,1433",
            "database": "demo",
            "auth": "sql",
            "username": "ro",
            "password": "pw",
            "encrypt": False,
            "trust_server_certificate": True,
            "application_intent": "ReadOnly",
            "extra": "MultiSubnetFailover=Yes;",
        }
    }
    monkeypatch.setenv("SQL_MCP_PROFILES", json.dumps(profiles))
    connection_string = config.get_profile("replica").connection_string
    assert "Encrypt=no" in connection_string
    assert "TrustServerCertificate=yes" in connection_string
    assert "ApplicationIntent=ReadOnly" in connection_string
    assert "MultiSubnetFailover=Yes;" in connection_string


def test_invalid_profiles_json(monkeypatch):
    monkeypatch.setenv("SQL_MCP_PROFILES", "{not-json")
    with pytest.raises(config.ProfileConfigError, match="not valid JSON"):
        config.get_profile()


def test_unknown_auth_mode(monkeypatch):
    profiles = {"x": {"server": "s", "database": "d", "auth": "kerberos-magic"}}
    monkeypatch.setenv("SQL_MCP_PROFILES", json.dumps(profiles))
    with pytest.raises(config.ProfileConfigError, match="unknown auth"):
        config.get_profile("x")


def test_list_profiles(monkeypatch):
    profiles = {"b": "x", "a": "y"}
    monkeypatch.setenv("SQL_MCP_PROFILES", json.dumps(profiles))
    assert config.list_profiles() == ["a", "b"]

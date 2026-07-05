"""Connection profile resolution and connection string building."""

import json
import os
from dataclasses import dataclass
from typing import Any

DEFAULT_ODBC_DRIVER = "ODBC Driver 18 for SQL Server"
DEFAULT_PROFILE_NAME = "default"

_AAD_AUTH_MODES = {
    "aad-default": "ActiveDirectoryDefault",
    "azure-ad-default": "ActiveDirectoryDefault",
    "aad-password": "ActiveDirectoryPassword",
    "azure-ad-password": "ActiveDirectoryPassword",
    "aad-service-principal": "ActiveDirectoryServicePrincipal",
    "azure-ad-service-principal": "ActiveDirectoryServicePrincipal",
    "aad-managed-identity": "ActiveDirectoryManagedIdentity",
    "azure-ad-managed-identity": "ActiveDirectoryManagedIdentity",
    "aad-integrated": "ActiveDirectoryIntegrated",
    "azure-ad-integrated": "ActiveDirectoryIntegrated",
}


class ProfileConfigError(RuntimeError):
    """Raised when connection profiles are missing or misconfigured."""


@dataclass(frozen=True)
class ConnectionProfile:
    name: str
    connection_string: str


def _load_profiles() -> dict[str, Any]:
    raw = os.getenv("SQL_MCP_PROFILES", "").strip()
    if raw:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProfileConfigError(f"SQL_MCP_PROFILES is not valid JSON: {exc}") from exc
        if not isinstance(data, dict) or not data:
            raise ProfileConfigError(
                "SQL_MCP_PROFILES must be a non-empty JSON object of profile name -> profile."
            )
        return data
    legacy = os.getenv("MSSQL_CONNECTION_STRING", "").strip()
    if legacy:
        return {DEFAULT_PROFILE_NAME: legacy}
    return {}


def _yes_no(value: Any, default: str) -> str:
    if value is None:
        return default
    if isinstance(value, bool):
        return "yes" if value else "no"
    text = str(value).strip().lower()
    if text in {"yes", "true", "1", "mandatory"}:
        return "yes"
    if text in {"no", "false", "0", "optional"}:
        return "no"
    return str(value).strip()


def _build_connection_string(name: str, profile: Any) -> str:
    if isinstance(profile, str):
        return profile.strip()
    if not isinstance(profile, dict):
        raise ProfileConfigError(f"Profile '{name}' must be a string or an object.")

    explicit = str(profile.get("connection_string", "")).strip()
    if explicit:
        return explicit

    server = str(profile.get("server", "")).strip()
    database = str(profile.get("database", "")).strip()
    if not server or not database:
        raise ProfileConfigError(
            f"Profile '{name}' needs 'server' and 'database' (or 'connection_string')."
        )

    driver = str(profile.get("driver") or os.getenv("SQL_MCP_ODBC_DRIVER") or DEFAULT_ODBC_DRIVER)
    auth = str(profile.get("auth", "sql")).strip().lower()

    parts = [f"Driver={{{driver}}}", f"Server={server}", f"Database={database}"]
    username = str(profile.get("username", "")).strip()
    password = str(profile.get("password", ""))
    if auth in {"sql", "sql-password"}:
        if not username:
            raise ProfileConfigError(f"Profile '{name}' uses SQL auth but has no 'username'.")
        parts += [f"UID={username}", f"PWD={password}"]
    elif auth in {"trusted", "windows"}:
        parts.append("Trusted_Connection=yes")
    elif auth in _AAD_AUTH_MODES:
        parts.append(f"Authentication={_AAD_AUTH_MODES[auth]}")
        if auth in {
            "aad-password",
            "azure-ad-password",
            "aad-service-principal",
            "azure-ad-service-principal",
        }:
            if not username:
                needed = "username (client id)" if "service-principal" in auth else "username"
                raise ProfileConfigError(f"Profile '{name}' requires '{needed}' for {auth}.")
            parts.append(f"UID={username}")
            if password:
                parts.append(f"PWD={password}")
        elif username and auth in {"aad-managed-identity", "azure-ad-managed-identity"}:
            parts.append(f"UID={username}")
    else:
        supported = ", ".join(sorted(set(_AAD_AUTH_MODES) | {"sql", "trusted"}))
        raise ProfileConfigError(
            f"Profile '{name}' has unknown auth '{auth}'. Supported: {supported}."
        )

    parts.append(f"Encrypt={_yes_no(profile.get('encrypt'), 'yes')}")
    parts.append(f"TrustServerCertificate={_yes_no(profile.get('trust_server_certificate'), 'no')}")
    if profile.get("application_intent"):
        parts.append(f"ApplicationIntent={profile['application_intent']}")
    extra = str(profile.get("extra", "")).strip().strip(";")
    if extra:
        parts.append(extra)
    return ";".join(parts) + ";"


def list_profiles() -> list[str]:
    return sorted(_load_profiles())


def get_profile(name: str | None = None) -> ConnectionProfile:
    profiles = _load_profiles()
    if not profiles:
        raise ProfileConfigError(
            "No SQL Server connection is configured. Set SQL_MCP_PROFILES (JSON) or "
            "MSSQL_CONNECTION_STRING."
        )
    selected = (name or os.getenv("SQL_MCP_DEFAULT_PROFILE", DEFAULT_PROFILE_NAME)).strip()
    selected = selected or DEFAULT_PROFILE_NAME
    if selected not in profiles:
        available = ", ".join(sorted(profiles))
        raise ProfileConfigError(
            f"Unknown connection profile '{selected}'. Available: {available}."
        )
    return ConnectionProfile(
        name=selected,
        connection_string=_build_connection_string(selected, profiles[selected]),
    )

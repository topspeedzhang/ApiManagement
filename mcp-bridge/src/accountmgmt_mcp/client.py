"""
HTTP client that talks to the AccountManagement backend via Unix Domain Socket.

The backend writes runtime.json on startup:
  {
    "pid": 12345,
    "socket": "/Users/xxx/Library/Application Support/AccountManagement/runtime.sock"
  }

We use httpx with a custom transport to send HTTP/1.1 requests directly over
the Unix Domain Socket — no TCP port required.

MCP Token Authentication
------------------------
If the vault has active MCP tokens configured, every request must include:

    X-MCP-Token: mcp_<64 hex chars>

The token is read from (in priority order):
  1. The ``ACCOUNTMGMT_MCP_TOKEN`` environment variable.
  2. ``~/.config/accountmgmt/mcp_token`` (plain-text file, 0600).
  3. The ``mcp_token`` field in runtime.json (populated by the UI when the
     user copies a token).

If no token is found and the vault is in open mode (no active tokens), requests
proceed without the header — backward compatible.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx


# ---------------------------------------------------------------------------
# Runtime JSON + socket resolution
# ---------------------------------------------------------------------------


def _find_runtime_json() -> Path:
    """Locate runtime.json in the standard app data directory."""
    home = Path.home()
    candidates = [
        home / "Library" / "Application Support" / "AccountManagement" / "runtime.json",
        Path(os.environ.get("ACCOUNTMGMT_DATA_DIR", "")) / "runtime.json",
    ]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(
        "AccountManagement backend is not running. "
        "Open the AccountManagement app and unlock your vault first."
    )


def _read_socket_path() -> str:
    rt = json.loads(_find_runtime_json().read_text("utf-8"))
    socket = rt.get("socket")
    if not socket or not Path(socket).exists():
        raise ConnectionError(
            "AccountManagement socket not found. "
            "The backend may not be running — open the app and unlock your vault."
        )
    return socket


# ---------------------------------------------------------------------------
# MCP token resolution
# ---------------------------------------------------------------------------


def _find_token() -> str | None:
    """Return the MCP token, or None if not configured."""
    # 1. Environment variable (highest priority — CI / scripted use)
    env_token = os.environ.get("ACCOUNTMGMT_MCP_TOKEN", "").strip()
    if env_token:
        return env_token

    # 2. Config file at ~/.config/accountmgmt/mcp_token
    config_file = Path.home() / ".config" / "accountmgmt" / "mcp_token"
    if config_file.exists():
        token = config_file.read_text("utf-8").strip()
        if token:
            return token

    # 3. runtime.json  `mcp_token` field (set by the Tauri UI)
    try:
        rt = json.loads(_find_runtime_json().read_text("utf-8"))
        token = rt.get("mcp_token", "").strip()
        if token:
            return token
    except Exception:  # noqa: BLE001
        pass

    return None


# ---------------------------------------------------------------------------
# Client factory
# ---------------------------------------------------------------------------


def make_client() -> httpx.Client:
    """Return an httpx Client that routes requests through the Unix Domain Socket."""
    socket_path = _read_socket_path()
    transport = httpx.HTTPTransport(uds=socket_path)

    headers: dict[str, str] = {}
    token = _find_token()
    if token:
        headers["X-MCP-Token"] = token

    return httpx.Client(
        transport=transport,
        base_url="http://localhost",
        headers=headers,
        timeout=10.0,
    )


# ---------------------------------------------------------------------------
# VaultClient façade
# ---------------------------------------------------------------------------


class VaultClient:
    """Thin façade over the AccountManagement REST API — metadata-only."""

    def __init__(self) -> None:
        self._client = make_client()

    def _get(self, path: str, **params) -> dict | list:
        r = self._client.get(path, params=params)
        r.raise_for_status()
        return r.json()

    def status(self) -> dict:
        return self._get("/vault/status")  # type: ignore[return-value]

    def list_keys(self, *, category_id: int | None = None, tag: str | None = None) -> list[dict]:
        params: dict[str, object] = {}
        if category_id is not None:
            params["category_id"] = category_id
        if tag is not None:
            params["tag"] = tag
        return self._get("/keys", **params)  # type: ignore[return-value]

    def get_key(self, key_id: int) -> dict:
        return self._get(f"/keys/{key_id}")  # type: ignore[return-value]

    def list_categories(self) -> list[dict]:
        return self._get("/categories")  # type: ignore[return-value]

    def list_tags(self) -> list[str]:
        return self._get("/tags")  # type: ignore[return-value]

    def health_summary(self) -> dict:
        return self._get("/health/summary")  # type: ignore[return-value]

    def health_results(self, limit: int = 20) -> list[dict]:
        return self._get("/health/results", limit=limit)  # type: ignore[return-value]

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> VaultClient:
        return self

    def __exit__(self, *_) -> None:
        self.close()

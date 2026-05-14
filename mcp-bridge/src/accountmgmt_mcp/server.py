"""
MCP server exposing AccountManagement vault metadata to AI agents.

SECURITY CONTRACT
-----------------
This bridge ONLY exposes metadata:
  - Key alias, provider, prefix/suffix hint, tags, category, health status, expiry
  - No raw key values, no notes, no secret custom fields

Raw API key values are intentionally inaccessible from MCP. They can only be
revealed inside the Tauri UI after the user explicitly clicks "Reveal" and the
action is audit-logged.

Available MCP tools
-------------------
  list_api_keys        List all stored API keys (metadata only)
  get_api_key          Get details of a single API key by ID
  list_by_tag          Filter keys by agent/project tag
  list_categories      List all categories
  health_summary       Vault health stats (counts by status, expiry)
  check_key_status     Latest health-check result for one key

Available MCP resources
-----------------------
  vault://status        Current vault lock state
"""

from __future__ import annotations

import json
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import (
    CallToolResult,
    ListResourcesResult,
    ListToolsResult,
    ReadResourceResult,
    Resource,
    TextContent,
    Tool,
)

from accountmgmt_mcp.client import VaultClient

# MCP server instance
_server = Server("accountmgmt-vault")


def _fmt_key(k: dict) -> str:
    """Format a key dict as readable text."""
    lines = [
        f"ID: {k['id']}",
        f"Alias: {k['alias']}",
        f"Provider: {k['provider']}",
    ]
    if k.get("key_prefix"):
        hint = k["key_prefix"] + "…" + (k.get("key_suffix") or "")
        lines.append(f"Key hint: {hint}")
    if k.get("tags"):
        lines.append(f"Tags: {', '.join(k['tags'])}")
    if k.get("expires_on"):
        lines.append(f"Expires: {k['expires_on']}")
    lines.append(f"Active: {'Yes' if k.get('is_active') else 'No'}")
    if k.get("last_status"):
        lines.append(f"Health: {k['last_status']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@_server.list_tools()
async def list_tools() -> ListToolsResult:
    return ListToolsResult(tools=[
        Tool(
            name="list_api_keys",
            description=(
                "List all API keys stored in the vault. "
                "Returns metadata only (alias, provider, tags, health, expiry). "
                "Raw key values are never exposed."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "tag": {
                        "type": "string",
                        "description": "Filter by agent/project tag (optional)",
                    },
                    "category_id": {
                        "type": "integer",
                        "description": "Filter by category ID (optional)",
                    },
                },
                "required": [],
            },
        ),
        Tool(
            name="get_api_key",
            description=(
                "Get metadata for a single API key by its numeric ID. "
                "Does NOT return the raw key value."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "key_id": {
                        "type": "integer",
                        "description": "The numeric key ID from list_api_keys",
                    },
                },
                "required": ["key_id"],
            },
        ),
        Tool(
            name="list_by_tag",
            description="List all API keys tagged with a specific agent or project name.",
            inputSchema={
                "type": "object",
                "properties": {
                    "tag": {
                        "type": "string",
                        "description": "The tag to filter by (e.g. 'hermes-agent')",
                    },
                },
                "required": ["tag"],
            },
        ),
        Tool(
            name="list_categories",
            description="List all API key categories defined in the vault.",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        Tool(
            name="health_summary",
            description=(
                "Return a summary of vault health: total keys, healthy/unhealthy counts, "
                "expiring-soon count, and expired count."
            ),
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        Tool(
            name="check_key_status",
            description="Return the latest health-check result for a specific API key.",
            inputSchema={
                "type": "object",
                "properties": {
                    "key_id": {
                        "type": "integer",
                        "description": "The numeric key ID",
                    },
                },
                "required": ["key_id"],
            },
        ),
    ])


@_server.call_tool()
async def call_tool(name: str, arguments: dict[str, Any]) -> CallToolResult:
    try:
        with VaultClient() as vc:
            # Check vault is unlocked
            status = vc.status()
            if not status.get("unlocked"):
                return CallToolResult(content=[
                    TextContent(
                        type="text",
                        text=(
                            "⚠️ The AccountManagement vault is locked. "
                            "Please open the AccountManagement app and unlock your vault, "
                            "then try again."
                        ),
                    )
                ], isError=True)

            if name == "list_api_keys":
                keys = vc.list_keys(
                    tag=arguments.get("tag"),
                    category_id=arguments.get("category_id"),
                )
                if not keys:
                    text = "No API keys found."
                else:
                    text = f"Found {len(keys)} key(s):\n\n" + "\n\n---\n\n".join(
                        _fmt_key(k) for k in keys
                    )

            elif name == "get_api_key":
                key = vc.get_key(int(arguments["key_id"]))
                text = _fmt_key(key)

            elif name == "list_by_tag":
                keys = vc.list_keys(tag=arguments["tag"])
                if not keys:
                    text = f"No keys tagged '{arguments['tag']}'."
                else:
                    text = f"Keys tagged '{arguments['tag']}':\n\n" + "\n\n---\n\n".join(
                        _fmt_key(k) for k in keys
                    )

            elif name == "list_categories":
                cats = vc.list_categories()
                if not cats:
                    text = "No categories defined."
                else:
                    lines = [f"- [{c['id']}] {c['name']}" + (f": {c['description']}" if c.get("description") else "") for c in cats]
                    text = "Categories:\n" + "\n".join(lines)

            elif name == "health_summary":
                s = vc.health_summary()
                text = (
                    f"Vault health summary:\n"
                    f"  Total keys:       {s['total_keys']}\n"
                    f"  Active:           {s['active_keys']}\n"
                    f"  Healthy (ok):     {s['healthy_keys']}\n"
                    f"  Unhealthy:        {s['unhealthy_keys']}\n"
                    f"  Not checked:      {s['unchecked_keys']}\n"
                    f"  Expiring soon:    {s['keys_expiring_soon']}\n"
                    f"  Expired:          {s['expired_keys']}"
                )

            elif name == "check_key_status":
                results = vc.health_results(limit=200)
                key_id = int(arguments["key_id"])
                match = next((r for r in results if r["key_id"] == key_id), None)
                if match:
                    text = (
                        f"Health status for '{match['alias']}' ({match['provider']}):\n"
                        f"  Status:      {match['status']}\n"
                        f"  HTTP code:   {match.get('http_code', 'N/A')}\n"
                        f"  Checked at:  {match.get('checked_at', 'never')}\n"
                        f"  Detail:      {match.get('detail') or '—'}"
                    )
                else:
                    text = f"No health check result found for key ID {key_id}."

            else:
                return CallToolResult(
                    content=[TextContent(type="text", text=f"Unknown tool: {name}")],
                    isError=True,
                )

        return CallToolResult(content=[TextContent(type="text", text=text)])

    except FileNotFoundError as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"⚠️ {e}")],
            isError=True,
        )
    except ConnectionError as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"⚠️ {e}")],
            isError=True,
        )
    except Exception as e:
        return CallToolResult(
            content=[TextContent(type="text", text=f"Error: {e}")],
            isError=True,
        )


# ---------------------------------------------------------------------------
# Resources
# ---------------------------------------------------------------------------

@_server.list_resources()
async def list_resources() -> ListResourcesResult:
    return ListResourcesResult(resources=[
        Resource(
            uri="vault://status",
            name="Vault Status",
            description="Current vault initialization and lock state",
            mimeType="application/json",
        ),
    ])


@_server.read_resource()
async def read_resource(uri: str) -> ReadResourceResult:
    if uri == "vault://status":
        try:
            with VaultClient() as vc:
                status = vc.status()
            text = json.dumps(status, indent=2)
        except Exception as e:
            text = json.dumps({"error": str(e), "running": False})
        return ReadResourceResult(
            contents=[TextContent(type="text", text=text)]
        )
    raise ValueError(f"Unknown resource: {uri}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

async def serve() -> None:
    """Run the MCP server on stdio."""
    async with stdio_server() as (read_stream, write_stream):
        await _server.run(
            read_stream,
            write_stream,
            _server.create_initialization_options(),
        )

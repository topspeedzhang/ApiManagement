"""Entry point for the MCP stdio bridge."""

from __future__ import annotations

import asyncio
import sys

import click


@click.command()
@click.option(
    "--runtime-json",
    envvar="ACCOUNTMGMT_RUNTIME_JSON",
    default=None,
    help="Override path to runtime.json (defaults to ~/Library/Application Support/AccountManagement/runtime.json)",
)
def main(runtime_json: str | None) -> None:
    """
    AccountManagement MCP bridge — exposes vault metadata via MCP stdio protocol.

    Add to Claude Desktop's claude_desktop_config.json:

    \b
    {
      "mcpServers": {
        "accountmgmt": {
          "command": "/path/to/accountmgmt-mcp"
        }
      }
    }
    """
    if runtime_json:
        import os
        os.environ["ACCOUNTMGMT_DATA_DIR"] = str(__import__("pathlib").Path(runtime_json).parent)

    from accountmgmt_mcp.server import serve
    asyncio.run(serve())


if __name__ == "__main__":
    main()

"""McpToken — per-MCP-client metadata-only access tokens (no plaintext API key values)."""

from __future__ import annotations

from sqlalchemy import Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from accountmgmt.models.base import Base, TimestampMixin


class McpToken(Base, TimestampMixin):
    """
    An authorization token for one MCP client (e.g. Claude Desktop, OpenClaw).

    IMPORTANT: MCP tokens only grant access to metadata (alias, provider, tags,
    status, expiry). They NEVER expose key_value_enc or secret custom fields.
    The actual sensitive values are only accessible from the Tauri UI after vault
    unlock with the master password.

    `token_hash` stores Argon2id hash of the token so the raw token is never
    persisted. The token is shown to the user exactly once at creation.
    """

    __tablename__ = "mcp_tokens"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    client_name: Mapped[str] = mapped_column(String(200), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_used_at: Mapped[str | None] = mapped_column(String(32), nullable=True)

    def __repr__(self) -> str:
        return f"<McpToken id={self.id} client={self.client_name!r} active={self.is_active}>"

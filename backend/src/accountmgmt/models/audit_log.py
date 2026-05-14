"""AuditLog — append-only log of sensitive operations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from accountmgmt.models.base import Base

if TYPE_CHECKING:
    from accountmgmt.models.api_key import ApiKey


class AuditLog(Base):
    """
    Immutable audit trail.

    Events include: KEY_CREATED, KEY_UPDATED, KEY_DELETED, KEY_VALUE_VIEWED,
    KEY_COPIED_TO_CLIPBOARD, VAULT_UNLOCKED, VAULT_LOCKED, PASSWORD_CHANGED,
    MCP_TOKEN_CREATED, MCP_TOKEN_REVOKED, HEALTH_CHECK_RUN.

    api_key_id is nullable — vault-level events (VAULT_UNLOCKED etc.) have no key.
    actor is e.g. "ui:user", "mcp:claude-desktop", "cli:health-check".
    """

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    occurred_at: Mapped[str] = mapped_column(String(32), nullable=False)  # ISO-8601 UTC

    event: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    actor: Mapped[str | None] = mapped_column(String(200), nullable=True)
    api_key_id: Mapped[int | None] = mapped_column(
        ForeignKey("api_keys.id", ondelete="SET NULL"), nullable=True, index=True
    )
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON blob, plaintext only

    # Relationships
    api_key: Mapped[ApiKey | None] = relationship("ApiKey", back_populates="audit_logs")

    def __repr__(self) -> str:
        return f"<AuditLog id={self.id} event={self.event!r} at={self.occurred_at}>"

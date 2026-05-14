"""ApiKey model — core table storing encrypted API key records."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from accountmgmt.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from accountmgmt.models.category import Category
    from accountmgmt.models.field_definition import FieldDefinition
    from accountmgmt.models.agent_tag import AgentTag
    from accountmgmt.models.audit_log import AuditLog


class ApiKey(Base, TimestampMixin):
    """
    One row per API key entry.

    Sensitive fields (key_value_enc, notes_enc) are stored as AES-256-GCM
    envelopes (base64url-encoded). All other fields are plaintext metadata.
    The encryption is handled by the service layer, NOT the ORM.
    """

    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # --- Public / visible metadata ---
    alias: Mapped[str] = mapped_column(String(200), nullable=False)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g. "OpenAI"
    key_prefix: Mapped[str | None] = mapped_column(String(20), nullable=True)  # e.g. "sk-proj-..."
    key_suffix: Mapped[str | None] = mapped_column(String(10), nullable=True)  # last 4 chars

    # --- Encrypted fields (AES-256-GCM envelopes stored as hex or base64) ---
    key_value_enc: Mapped[bytes | None] = mapped_column(nullable=True)  # encrypted key value
    notes_enc: Mapped[bytes | None] = mapped_column(nullable=True)      # encrypted notes

    # --- Lifecycle ---
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)

    # --- Category FK ---
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # --- Health check info (stored plaintext — not sensitive) ---
    last_checked_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_status: Mapped[str | None] = mapped_column(String(20), nullable=True)  # "ok"|"error"|"unknown"
    last_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # --- Relationships ---
    category: Mapped[Category | None] = relationship("Category", back_populates="api_keys")
    custom_fields: Mapped[list[FieldDefinition]] = relationship(
        "FieldDefinition", back_populates="api_key", cascade="all, delete-orphan"
    )
    agent_tags: Mapped[list[AgentTag]] = relationship(
        "AgentTag", back_populates="api_key", cascade="all, delete-orphan"
    )
    audit_logs: Mapped[list[AuditLog]] = relationship(
        "AuditLog", back_populates="api_key", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<ApiKey id={self.id} alias={self.alias!r} provider={self.provider!r}>"

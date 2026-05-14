"""VaultMetadata — single-row key-value store for vault-level configuration."""

from __future__ import annotations

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from accountmgmt.models.base import Base, TimestampMixin


class VaultMetadata(Base, TimestampMixin):
    """
    Stores vault-wide configuration as key-value pairs.

    Examples:
      key="schema_version"     value="1"
      key="health_check_interval_minutes"  value="60"
      key="clipboard_clear_seconds"  value="30"

    NOT used for key material — Master Key and KEKs live in vault.header.json.
    """

    __tablename__ = "vault_metadata"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:
        return f"<VaultMetadata key={self.key!r} value={self.value!r}>"

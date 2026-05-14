"""FieldDefinition — user-defined custom fields per API key."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from accountmgmt.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from accountmgmt.models.api_key import ApiKey


class FieldDefinition(Base, TimestampMixin):
    """
    A custom field attached to one API key.

    If `is_secret` is True, `value_enc` holds an AES-256-GCM envelope
    (same DEK as the API key value — INFO_CUSTOM_FIELD_SECRET).
    If `is_secret` is False, `value_plain` holds the plaintext value.
    Only one of value_enc / value_plain should be non-NULL for a given row.
    """

    __tablename__ = "field_definitions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    api_key_id: Mapped[int] = mapped_column(
        ForeignKey("api_keys.id", ondelete="CASCADE"), nullable=False, index=True
    )
    field_name: Mapped[str] = mapped_column(String(100), nullable=False)
    field_type: Mapped[str] = mapped_column(String(20), default="text", nullable=False, server_default="text")
    is_secret: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Exactly one of these should be non-NULL:
    value_plain: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    value_enc: Mapped[bytes | None] = mapped_column(nullable=True)  # AEAD envelope if is_secret

    # Relationships
    api_key: Mapped[ApiKey] = relationship("ApiKey", back_populates="custom_fields")

    def __repr__(self) -> str:
        return (
            f"<FieldDefinition id={self.id} key_id={self.api_key_id} "
            f"name={self.field_name!r} secret={self.is_secret}>"
        )

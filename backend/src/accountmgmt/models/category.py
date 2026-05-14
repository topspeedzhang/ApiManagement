"""Category model — user-defined groupings for API keys."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from accountmgmt.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from accountmgmt.models.api_key import ApiKey


class Category(Base, TimestampMixin):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    color_hex: Mapped[str | None] = mapped_column(String(7), nullable=True)  # e.g. "#4A90E2"

    # Relationships
    api_keys: Mapped[list[ApiKey]] = relationship("ApiKey", back_populates="category")

    def __repr__(self) -> str:
        return f"<Category id={self.id} name={self.name!r}>"

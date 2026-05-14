"""AgentTag — many-to-many-like labels associating API keys with agent/project names."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from accountmgmt.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from accountmgmt.models.api_key import ApiKey


class AgentTag(Base, TimestampMixin):
    """
    A tag binding an API key to an agent or project.

    One API key may have many tags. Each (api_key_id, tag) pair is unique.
    Examples: tag = "hermes-agent", "my-rag-project", "prod-crawler"
    """

    __tablename__ = "agent_tags"
    __table_args__ = (UniqueConstraint("api_key_id", "tag", name="uq_agent_tag"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    api_key_id: Mapped[int] = mapped_column(
        ForeignKey("api_keys.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tag: Mapped[str] = mapped_column(String(200), nullable=False)

    # Relationships
    api_key: Mapped[ApiKey] = relationship("ApiKey", back_populates="agent_tags")

    def __repr__(self) -> str:
        return f"<AgentTag id={self.id} key_id={self.api_key_id} tag={self.tag!r}>"

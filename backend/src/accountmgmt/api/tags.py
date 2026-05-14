"""Agent tag routes — list all unique tags, used for autocomplete."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from accountmgmt.api.deps import get_session
from accountmgmt.models.agent_tag import AgentTag

router = APIRouter()


@router.get("", response_model=list[str])
def list_all_tags(db: Session = Depends(get_session)) -> list[str]:
    """Return all distinct tag values across all API keys, sorted."""
    rows = db.query(AgentTag.tag).distinct().order_by(AgentTag.tag).all()
    return [r[0] for r in rows]

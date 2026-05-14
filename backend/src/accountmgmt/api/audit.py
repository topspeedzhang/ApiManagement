"""Audit log query endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from accountmgmt.api.deps import get_session, require_unlocked_vault
from accountmgmt.crypto.master_key import MasterKey
from accountmgmt.models.audit_log import AuditLog

router = APIRouter()


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: str
    event: str
    actor: str | None
    api_key_id: int | None
    detail: str | None


def _write_log(
    db: Session,
    event: str,
    actor: str = "ui:user",
    api_key_id: int | None = None,
    detail: str | None = None,
) -> None:
    """Helper to append an audit log entry."""
    db.add(
        AuditLog(
            occurred_at=datetime.now(timezone.utc).isoformat(),
            event=event,
            actor=actor,
            api_key_id=api_key_id,
            detail=detail,
        )
    )
    # Caller is responsible for db.commit()


@router.get("", response_model=list[AuditLogOut])
def list_audit_logs(
    limit: int = Query(default=100, le=500),
    offset: int = Query(default=0),
    event: str | None = Query(default=None),
    db: Session = Depends(get_session),
    _mk: MasterKey = Depends(require_unlocked_vault),
) -> list[AuditLogOut]:
    q = db.query(AuditLog)
    if event:
        q = q.filter(AuditLog.event == event)
    return (
        q.order_by(AuditLog.id.desc()).offset(offset).limit(limit).all()
    )  # type: ignore[return-value]


@router.get("/events", response_model=list[str])
def list_event_types(
    db: Session = Depends(get_session),
    _mk: MasterKey = Depends(require_unlocked_vault),
) -> list[str]:
    """Return distinct event types present in the log."""
    rows = db.query(AuditLog.event).distinct().order_by(AuditLog.event).all()
    return [r[0] for r in rows]

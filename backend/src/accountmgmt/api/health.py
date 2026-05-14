"""
Health check routes.

GET  /health/summary         — quick vault-level stats (no network)
POST /health/check/{key_id}  — run probe for one key and persist result
POST /health/check-all       — probe all active keys with stored values (async batch)
GET  /health/results         — paginated list of recent health results
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from accountmgmt.api.deps import get_session, require_unlocked_vault
from accountmgmt.crypto.master_key import MasterKey
from accountmgmt.health.checker import HealthResult, check_key, check_keys_batch
from accountmgmt.models.api_key import ApiKey
from accountmgmt.models.audit_log import AuditLog
from accountmgmt.services.key_service import reveal_key_value

router = APIRouter()


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class HealthSummaryOut(BaseModel):
    total_keys: int
    active_keys: int
    expired_keys: int
    keys_expiring_soon: int   # within 30 days
    healthy_keys: int         # last_status == "ok"
    unhealthy_keys: int       # last_status in ("invalid","error","quota")
    unchecked_keys: int       # last_status is None or "unknown"


class KeyHealthOut(BaseModel):
    key_id: int
    alias: str
    provider: str
    status: str
    http_code: int | None
    checked_at: str
    detail: str


class CheckAllOut(BaseModel):
    checked: int
    skipped: int   # keys without stored values
    results: list[KeyHealthOut]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _persist_result(db: Session, key: ApiKey, result: HealthResult) -> None:
    key.last_status = result.status
    key.last_status_code = result.http_code
    key.last_checked_at = result.checked_at
    db.add(AuditLog(
        occurred_at=result.checked_at,
        event="HEALTH_CHECK_RUN",
        actor="system:health",
        api_key_id=key.id,
        detail=f'{{"status":"{result.status}","http_code":{result.http_code}}}',
    ))
    db.commit()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/summary", response_model=HealthSummaryOut)
def health_summary(db: Session = Depends(get_session)) -> HealthSummaryOut:
    all_keys = db.query(ApiKey).all()
    today = date.today()
    soon = today + timedelta(days=30)

    return HealthSummaryOut(
        total_keys=len(all_keys),
        active_keys=sum(1 for k in all_keys if k.is_active),
        expired_keys=sum(1 for k in all_keys if k.expires_on and k.expires_on < today),
        keys_expiring_soon=sum(
            1 for k in all_keys if k.expires_on and today <= k.expires_on <= soon
        ),
        healthy_keys=sum(1 for k in all_keys if k.last_status == "ok"),
        unhealthy_keys=sum(1 for k in all_keys if k.last_status in ("invalid", "error", "quota")),
        unchecked_keys=sum(1 for k in all_keys if not k.last_status or k.last_status == "unknown"),
    )


@router.post("/check/{key_id}", response_model=KeyHealthOut)
def check_single_key(
    key_id: int,
    master_key: MasterKey = Depends(require_unlocked_vault),
    db: Session = Depends(get_session),
) -> KeyHealthOut:
    """Run health probe for a single key and persist the result."""
    api_key = db.get(ApiKey, key_id)
    if api_key is None:
        raise HTTPException(status_code=404, detail="Key not found")

    if api_key.key_value_enc is None:
        raise HTTPException(status_code=422, detail="Key has no value stored — cannot probe")

    # Reveal the value (this audit-logs KEY_VALUE_VIEWED as well)
    key_value = reveal_key_value(db, master_key, key_id, actor="system:health")
    if key_value is None:
        raise HTTPException(status_code=422, detail="Failed to decrypt key value")

    result = asyncio.run(check_key(api_key.provider, key_value))
    _persist_result(db, api_key, result)

    return KeyHealthOut(
        key_id=key_id,
        alias=api_key.alias,
        provider=api_key.provider,
        status=result.status,
        http_code=result.http_code,
        checked_at=result.checked_at,
        detail=result.detail,
    )


@router.post("/check-all", response_model=CheckAllOut)
async def check_all_keys(
    master_key: MasterKey = Depends(require_unlocked_vault),
    db: Session = Depends(get_session),
) -> CheckAllOut:
    """Probe all active keys with stored values concurrently (max 5 at a time)."""
    active_keys = db.query(ApiKey).filter(ApiKey.is_active == True).all()

    items = []
    skipped = 0
    for key in active_keys:
        if key.key_value_enc is None:
            skipped += 1
            continue
        kv = reveal_key_value(db, master_key, key.id, actor="system:health")
        if kv:
            items.append((key.id, key.provider, kv))
        else:
            skipped += 1

    results_map = await check_keys_batch(items)

    out: list[KeyHealthOut] = []
    for key in active_keys:
        if key.id not in results_map:
            continue
        result = results_map[key.id]
        _persist_result(db, key, result)
        out.append(KeyHealthOut(
            key_id=key.id,
            alias=key.alias,
            provider=key.provider,
            status=result.status,
            http_code=result.http_code,
            checked_at=result.checked_at,
            detail=result.detail,
        ))

    return CheckAllOut(checked=len(out), skipped=skipped, results=out)


@router.get("/results", response_model=list[KeyHealthOut])
def list_health_results(
    limit: int = 50,
    db: Session = Depends(get_session),
) -> list[KeyHealthOut]:
    """Return most-recently-checked keys with their last health status."""
    keys = (
        db.query(ApiKey)
        .filter(ApiKey.last_checked_at.isnot(None))
        .order_by(ApiKey.last_checked_at.desc())
        .limit(limit)
        .all()
    )
    return [
        KeyHealthOut(
            key_id=k.id,
            alias=k.alias,
            provider=k.provider,
            status=k.last_status or "unknown",
            http_code=k.last_status_code,
            checked_at=k.last_checked_at or "",
            detail="",
        )
        for k in keys
    ]

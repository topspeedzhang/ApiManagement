"""
API Key CRUD routes.

GET    /keys            — list keys (metadata only, no raw values)
POST   /keys            — create key
GET    /keys/{id}       — get key metadata
PUT    /keys/{id}       — update key
DELETE /keys/{id}       — delete key
GET    /keys/{id}/reveal — decrypt + return raw key value (audit logged)
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from accountmgmt.api.deps import get_session, require_unlocked_vault
from accountmgmt.crypto.master_key import MasterKey
from accountmgmt.models.api_key import ApiKey
from accountmgmt.api.audit import _write_log
from accountmgmt.services.key_service import (
    create_key,
    delete_key,
    get_key,
    list_keys,
    reveal_key_value,
    update_key,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------


class CustomFieldIn(BaseModel):
    field_name: str = Field(max_length=100)
    is_secret: bool = False
    value: str = Field(default="", max_length=2000)


class ApiKeyCreateIn(BaseModel):
    alias: str = Field(min_length=1, max_length=200)
    provider: str = Field(min_length=1, max_length=100)
    key_value: str | None = Field(default=None, max_length=2000)
    notes: str | None = Field(default=None, max_length=10000)
    expires_on: date | None = None
    category_id: int | None = None
    tags: list[str] = Field(default_factory=list)
    custom_fields: list[CustomFieldIn] = Field(default_factory=list)


class ApiKeyUpdateIn(BaseModel):
    alias: str | None = Field(default=None, max_length=200)
    provider: str | None = Field(default=None, max_length=100)
    key_value: str | None = Field(default=None, max_length=2000)
    notes: str | None = Field(default=None, max_length=10000)
    expires_on: date | None = None
    category_id: int | None = None
    is_active: bool | None = None
    tags: list[str] | None = None


class AgentTagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tag: str


class ApiKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    alias: str
    provider: str
    key_prefix: str | None
    key_suffix: str | None
    is_active: bool
    expires_on: date | None
    category_id: int | None
    last_status: str | None
    last_checked_at: str | None
    tags: list[str]
    created_at: str
    updated_at: str

    @classmethod
    def from_orm_key(cls, key: ApiKey) -> ApiKeyOut:
        return cls(
            id=key.id,
            alias=key.alias,
            provider=key.provider,
            key_prefix=key.key_prefix,
            key_suffix=key.key_suffix,
            is_active=key.is_active,
            expires_on=key.expires_on,
            category_id=key.category_id,
            last_status=key.last_status,
            last_checked_at=key.last_checked_at,
            tags=[t.tag for t in key.agent_tags],
            created_at=key.created_at.isoformat(),
            updated_at=key.updated_at.isoformat(),
        )


class RevealOut(BaseModel):
    key_value: str | None


class NotesOut(BaseModel):
    notes: str | None


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("", response_model=list[ApiKeyOut])
def list_api_keys(
    category_id: int | None = None,
    tag: str | None = None,
    db: Session = Depends(get_session),
) -> list[ApiKeyOut]:
    keys = list_keys(db, category_id=category_id, tag=tag)
    return [ApiKeyOut.from_orm_key(k) for k in keys]


@router.post("", response_model=ApiKeyOut, status_code=status.HTTP_201_CREATED)
def create_api_key(
    body: ApiKeyCreateIn,
    master_key: MasterKey = Depends(require_unlocked_vault),
    db: Session = Depends(get_session),
) -> ApiKeyOut:
    key = create_key(
        db,
        master_key,
        alias=body.alias,
        provider=body.provider,
        key_value=body.key_value,
        notes=body.notes,
        expires_on=body.expires_on,
        category_id=body.category_id,
        tags=body.tags,
        custom_fields=[cf.model_dump() for cf in body.custom_fields],
    )
    return ApiKeyOut.from_orm_key(key)


@router.get("/{key_id}", response_model=ApiKeyOut)
def get_api_key(
    key_id: int,
    db: Session = Depends(get_session),
) -> ApiKeyOut:
    key = get_key(db, key_id)
    if key is None:
        raise HTTPException(status_code=404, detail="Key not found")
    return ApiKeyOut.from_orm_key(key)


@router.put("/{key_id}", response_model=ApiKeyOut)
def update_api_key(
    key_id: int,
    body: ApiKeyUpdateIn,
    master_key: MasterKey = Depends(require_unlocked_vault),
    db: Session = Depends(get_session),
) -> ApiKeyOut:
    key = update_key(
        db,
        master_key,
        key_id,
        alias=body.alias,
        provider=body.provider,
        key_value=body.key_value,
        notes=body.notes,
        expires_on=body.expires_on,
        category_id=body.category_id,
        is_active=body.is_active,
        tags=body.tags,
    )
    if key is None:
        raise HTTPException(status_code=404, detail="Key not found")
    return ApiKeyOut.from_orm_key(key)


@router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_api_key(
    key_id: int,
    db: Session = Depends(get_session),
) -> None:
    deleted = delete_key(db, key_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Key not found")


@router.get("/{key_id}/notes", response_model=NotesOut)
def get_key_notes(
    key_id: int,
    master_key: MasterKey = Depends(require_unlocked_vault),
    db: Session = Depends(get_session),
) -> NotesOut:
    """Decrypt and return the notes for a key."""
    from accountmgmt.crypto.aead import decrypt_field
    from accountmgmt.services.key_service import _dek_value, _aad_notes
    key = get_key(db, key_id)
    if key is None:
        raise HTTPException(status_code=404, detail="Key not found")
    if key.notes_enc is None:
        return NotesOut(notes=None)
    dek_v = _dek_value(master_key)
    notes = decrypt_field(key.notes_enc, dek_v, aad=_aad_notes(key_id))
    return NotesOut(notes=notes.decode("utf-8"))


@router.get("/{key_id}/reveal", response_model=RevealOut)
def reveal_api_key(
    key_id: int,
    master_key: MasterKey = Depends(require_unlocked_vault),
    db: Session = Depends(get_session),
) -> RevealOut:
    """
    Decrypt and return the raw API key value.
    This action is audit-logged. The frontend should auto-clear clipboard after 30s.
    """
    value = reveal_key_value(db, master_key, key_id)
    if value is None:
        raise HTTPException(status_code=404, detail="Key not found or has no value")
    _write_log(db, "KEY_VALUE_VIEWED", api_key_id=key_id)
    db.commit()
    return RevealOut(key_value=value)

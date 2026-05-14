"""Custom fields CRUD for individual API keys."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from accountmgmt.api.deps import get_session, require_unlocked_vault
from accountmgmt.crypto.master_key import MasterKey
from accountmgmt.models.api_key import ApiKey
from accountmgmt.models.field_definition import FieldDefinition

router = APIRouter()


VALID_FIELD_TYPES = {"text", "number", "date", "url", "boolean", "select"}


class FieldIn(BaseModel):
    field_name: str = Field(min_length=1, max_length=100)
    value_plain: str = Field(default="", max_length=2000)
    is_secret: bool = False
    field_type: str = Field(default="text", max_length=20)


class FieldOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    field_name: str
    field_type: str
    value_plain: str | None
    is_secret: bool


def _get_key_or_404(key_id: int, db: Session) -> ApiKey:
    key = db.get(ApiKey, key_id)
    if key is None:
        raise HTTPException(status_code=404, detail="Key not found")
    return key


def _get_field_or_404(key_id: int, field_id: int, db: Session) -> FieldDefinition:
    field = (
        db.query(FieldDefinition)
        .filter(FieldDefinition.id == field_id, FieldDefinition.api_key_id == key_id)
        .first()
    )
    if field is None:
        raise HTTPException(status_code=404, detail="Field not found")
    return field


@router.get("/{key_id}/fields", response_model=list[FieldOut])
def list_fields(
    key_id: int,
    db: Session = Depends(get_session),
    _mk: MasterKey = Depends(require_unlocked_vault),
) -> list[FieldOut]:
    _get_key_or_404(key_id, db)
    return (
        db.query(FieldDefinition)
        .filter(FieldDefinition.api_key_id == key_id)
        .order_by(FieldDefinition.id)
        .all()
    )  # type: ignore[return-value]


@router.post("/{key_id}/fields", response_model=FieldOut, status_code=status.HTTP_201_CREATED)
def create_field(
    key_id: int,
    body: FieldIn,
    db: Session = Depends(get_session),
    _mk: MasterKey = Depends(require_unlocked_vault),
) -> FieldOut:
    _get_key_or_404(key_id, db)
    field_type = body.field_type if body.field_type in VALID_FIELD_TYPES else "text"
    field = FieldDefinition(
        api_key_id=key_id,
        field_name=body.field_name,
        field_type=field_type,
        value_plain=body.value_plain or None,
        is_secret=False,  # v1: plain text only
    )
    db.add(field)
    db.commit()
    db.refresh(field)
    return field  # type: ignore[return-value]


@router.put("/{key_id}/fields/{field_id}", response_model=FieldOut)
def update_field(
    key_id: int,
    field_id: int,
    body: FieldIn,
    db: Session = Depends(get_session),
    _mk: MasterKey = Depends(require_unlocked_vault),
) -> FieldOut:
    field = _get_field_or_404(key_id, field_id, db)
    field.field_name = body.field_name
    field.field_type = body.field_type if body.field_type in VALID_FIELD_TYPES else field.field_type
    field.value_plain = body.value_plain or None
    db.commit()
    db.refresh(field)
    return field  # type: ignore[return-value]


@router.delete("/{key_id}/fields/{field_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_field(
    key_id: int,
    field_id: int,
    db: Session = Depends(get_session),
    _mk: MasterKey = Depends(require_unlocked_vault),
) -> None:
    field = _get_field_or_404(key_id, field_id, db)
    db.delete(field)
    db.commit()

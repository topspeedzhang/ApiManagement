"""
API Key CRUD service.

Encryption contract:
  key_value_enc  ← encrypt_field(key_value.encode(), dek_value, aad=b"key:value:<id>")
  notes_enc      ← encrypt_field(notes.encode(),     dek_value, aad=b"key:notes:<id>")
  secret custom  ← encrypt_field(val.encode(),       dek_secret, aad=b"field:<id>")

The row id is included in AAD to bind the envelope to the specific row, preventing
ciphertext transplantation between rows.

Because SQLite autoincrement IDs are assigned by the DB, we handle the AAD
binding in two phases for new keys:
  1. INSERT row with key_value_enc = NULL.
  2. Re-encrypt with AAD including the new ID → UPDATE key_value_enc.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from accountmgmt.crypto.aead import decrypt_field, encrypt_field
from accountmgmt.crypto.master_key import (
    INFO_API_KEY_VALUE,
    INFO_CUSTOM_FIELD_SECRET,
    MasterKey,
    derive_dek,
)
from accountmgmt.models.agent_tag import AgentTag
from accountmgmt.models.api_key import ApiKey
from accountmgmt.models.audit_log import AuditLog
from accountmgmt.models.field_definition import FieldDefinition


def _dek_value(master_key: MasterKey) -> bytes:
    return derive_dek(master_key, INFO_API_KEY_VALUE)


def _dek_secret(master_key: MasterKey) -> bytes:
    return derive_dek(master_key, INFO_CUSTOM_FIELD_SECRET)


def _aad_value(key_id: int) -> bytes:
    return f"key:value:{key_id}".encode()


def _aad_notes(key_id: int) -> bytes:
    return f"key:notes:{key_id}".encode()


def _aad_field(field_id: int) -> bytes:
    return f"field:{field_id}".encode()


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------


def create_key(
    db: Session,
    master_key: MasterKey,
    *,
    alias: str,
    provider: str,
    key_value: str | None = None,
    notes: str | None = None,
    key_prefix: str | None = None,
    expires_on: date | None = None,
    category_id: int | None = None,
    tags: list[str] | None = None,
    custom_fields: list[dict[str, Any]] | None = None,
    actor: str = "ui:user",
) -> ApiKey:
    """Create a new API key record with encrypted sensitive fields."""
    dek_v = _dek_value(master_key)
    dek_s = _dek_secret(master_key)

    # Derive prefix/suffix from key_value if not explicitly provided
    if key_value and not key_prefix:
        key_prefix = key_value[:8] if len(key_value) >= 8 else key_value
    suffix = key_value[-4:] if key_value and len(key_value) >= 4 else None

    api_key = ApiKey(
        alias=alias,
        provider=provider,
        key_prefix=key_prefix,
        key_suffix=suffix,
        expires_on=expires_on,
        category_id=category_id,
        is_active=True,
        key_value_enc=None,  # will be set after we have the ID
        notes_enc=None,
    )
    db.add(api_key)
    db.flush()  # assigns api_key.id

    # Now encrypt with row-bound AAD
    if key_value is not None:
        api_key.key_value_enc = encrypt_field(
            key_value.encode("utf-8"), dek_v, aad=_aad_value(api_key.id)
        )
    if notes is not None:
        api_key.notes_enc = encrypt_field(
            notes.encode("utf-8"), dek_v, aad=_aad_notes(api_key.id)
        )

    # Tags
    for tag in tags or []:
        db.add(AgentTag(api_key_id=api_key.id, tag=tag))

    # Custom fields
    for cf in custom_fields or []:
        field_name = cf["field_name"]
        is_secret = bool(cf.get("is_secret", False))
        raw_value = cf.get("value", "")

        fd = FieldDefinition(
            api_key_id=api_key.id,
            field_name=field_name,
            is_secret=is_secret,
        )
        db.add(fd)
        db.flush()  # need fd.id for AAD

        if is_secret:
            fd.value_enc = encrypt_field(
                raw_value.encode("utf-8"), dek_s, aad=_aad_field(fd.id)
            )
        else:
            fd.value_plain = raw_value

    db.add(AuditLog(
        occurred_at=_utc_now(),
        event="KEY_CREATED",
        actor=actor,
        api_key_id=api_key.id,
    ))

    db.commit()
    db.refresh(api_key)
    return api_key


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------


def get_key(db: Session, key_id: int) -> ApiKey | None:
    return db.get(ApiKey, key_id)


def list_keys(db: Session, *, category_id: int | None = None, tag: str | None = None) -> list[ApiKey]:
    query = db.query(ApiKey)
    if category_id is not None:
        query = query.filter(ApiKey.category_id == category_id)
    if tag is not None:
        query = query.join(ApiKey.agent_tags).filter(AgentTag.tag == tag)
    return query.order_by(ApiKey.alias).all()


def reveal_key_value(
    db: Session,
    master_key: MasterKey,
    key_id: int,
    actor: str = "ui:user",
) -> str | None:
    """Decrypt and return the raw API key value. Records an audit event."""
    api_key = db.get(ApiKey, key_id)
    if api_key is None or api_key.key_value_enc is None:
        return None

    dek_v = _dek_value(master_key)
    plaintext = decrypt_field(api_key.key_value_enc, dek_v, aad=_aad_value(key_id))

    db.add(AuditLog(
        occurred_at=_utc_now(),
        event="KEY_VALUE_VIEWED",
        actor=actor,
        api_key_id=key_id,
    ))
    db.commit()

    return plaintext.decode("utf-8")


# ---------------------------------------------------------------------------
# Update
# ---------------------------------------------------------------------------


_UNSET = object()  # sentinel for "caller did not supply this optional field"


def update_key(
    db: Session,
    master_key: MasterKey,
    key_id: int,
    *,
    alias: str | None = None,
    provider: str | None = None,
    key_value: str | None = None,
    notes: str | None = None,
    expires_on: object = _UNSET,   # date | None when supplied
    category_id: object = _UNSET,  # int | None when supplied
    is_active: bool | None = None,
    tags: list[str] | None = None,
    actor: str = "ui:user",
) -> ApiKey | None:
    api_key = db.get(ApiKey, key_id)
    if api_key is None:
        return None

    dek_v = _dek_value(master_key)

    if alias is not None:
        api_key.alias = alias
    if provider is not None:
        api_key.provider = provider
    if is_active is not None:
        api_key.is_active = is_active
    if expires_on is not _UNSET:
        api_key.expires_on = expires_on  # type: ignore[assignment]
    if category_id is not _UNSET:
        api_key.category_id = category_id  # type: ignore[assignment]

    if key_value is not None:
        api_key.key_value_enc = encrypt_field(
            key_value.encode("utf-8"), dek_v, aad=_aad_value(key_id)
        )
        api_key.key_prefix = key_value[:8] if len(key_value) >= 8 else key_value
        api_key.key_suffix = key_value[-4:] if len(key_value) >= 4 else None

    if notes is not None:
        api_key.notes_enc = encrypt_field(
            notes.encode("utf-8"), dek_v, aad=_aad_notes(key_id)
        )

    if tags is not None:
        # Replace all tags
        for old_tag in list(api_key.agent_tags):
            db.delete(old_tag)
        for tag in tags:
            db.add(AgentTag(api_key_id=key_id, tag=tag))

    db.add(AuditLog(
        occurred_at=_utc_now(),
        event="KEY_UPDATED",
        actor=actor,
        api_key_id=key_id,
    ))

    db.commit()
    db.refresh(api_key)
    return api_key


# ---------------------------------------------------------------------------
# Delete
# ---------------------------------------------------------------------------


def delete_key(db: Session, key_id: int, actor: str = "ui:user") -> bool:
    api_key = db.get(ApiKey, key_id)
    if api_key is None:
        return False

    db.add(AuditLog(
        occurred_at=_utc_now(),
        event="KEY_DELETED",
        actor=actor,
        api_key_id=None,  # key will be gone, avoid FK constraint
        detail=f'{{"alias":"{api_key.alias}","provider":"{api_key.provider}"}}',
    ))

    db.delete(api_key)
    db.commit()
    return True


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _utc_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

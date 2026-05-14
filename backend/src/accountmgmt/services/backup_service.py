"""
Encrypted backup export/import service.

Export format (vault-backup-v1):
  {
    "format": "accountmgmt-backup-v1",
    "exported_at": "<ISO-8601>",
    "vault_id": "<uuid>",
    "keys": [
      {
        "alias": "...",
        "provider": "...",
        "key_prefix": "...",
        "key_suffix": "...",
        "expires_on": "...",
        "is_active": true,
        "tags": ["..."],
        "notes_enc_b64": "...",     # AEAD envelope under INFO_BACKUP DEK (or null)
        "key_value_enc_b64": "...", # AEAD envelope under INFO_BACKUP DEK (or null)
        "custom_fields": [
          {
            "field_name": "...",
            "is_secret": false,
            "value_plain": "...",
            "value_enc_b64": "..."   # under INFO_BACKUP DEK if is_secret
          }
        ]
      }
    ]
  }

Security:
  - All encrypted fields are re-encrypted under INFO_BACKUP DEK (not the per-field DEK).
  - This means decrypting the export requires the same Master Key that created it,
    OR importing into a vault where the caller supplies the plaintext values separately
    (not yet implemented — current import requires the same Master Key / same vault).
  - Backup files have no AAD binding to a specific key row ID, so they are portable
    across vaults (with the same Master Key).

V3.2 §6 compliance:
  - The backup DEK is derived via HKDF with INFO_BACKUP.
  - We first decrypt the DB-stored envelopes (using per-field DEKs + row AADs),
    then re-encrypt the plaintext under the backup DEK.
"""

from __future__ import annotations

import base64
import json
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from accountmgmt.crypto.aead import decrypt_field, encrypt_field
from accountmgmt.crypto.master_key import (
    INFO_API_KEY_VALUE,
    INFO_BACKUP,
    INFO_CUSTOM_FIELD_SECRET,
    MasterKey,
    derive_dek,
)
from accountmgmt.models.api_key import ApiKey
from accountmgmt.models.field_definition import FieldDefinition


def _b64e(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _b64d(s: str) -> bytes:
    return base64.b64decode(s.encode("ascii"))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _aad_value(key_id: int) -> bytes:
    return f"key:value:{key_id}".encode()


def _aad_notes(key_id: int) -> bytes:
    return f"key:notes:{key_id}".encode()


def _aad_field(field_id: int) -> bytes:
    return f"field:{field_id}".encode()


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------


def export_vault(
    db: Session,
    master_key: MasterKey,
    vault_id: str,
    *,
    include_inactive: bool = False,
) -> dict[str, Any]:
    """
    Produce a serialisable backup dict. Caller should write it to a file.
    All encrypted values are re-encrypted under INFO_BACKUP DEK.
    """
    dek_value = derive_dek(master_key, INFO_API_KEY_VALUE)
    dek_secret = derive_dek(master_key, INFO_CUSTOM_FIELD_SECRET)
    dek_backup = derive_dek(master_key, INFO_BACKUP)

    query = db.query(ApiKey)
    if not include_inactive:
        query = query.filter(ApiKey.is_active == True)

    exported_keys = []
    for key in query.order_by(ApiKey.alias).all():
        # Decrypt + re-encrypt key value
        kv_enc_b64: str | None = None
        if key.key_value_enc:
            plaintext = decrypt_field(key.key_value_enc, dek_value, aad=_aad_value(key.id))
            kv_enc_b64 = _b64e(encrypt_field(plaintext, dek_backup))

        # Decrypt + re-encrypt notes
        notes_enc_b64: str | None = None
        if key.notes_enc:
            notes_pt = decrypt_field(key.notes_enc, dek_value, aad=_aad_notes(key.id))
            notes_enc_b64 = _b64e(encrypt_field(notes_pt, dek_backup))

        # Custom fields
        custom = []
        for fd in key.custom_fields:
            if fd.is_secret and fd.value_enc:
                pt = decrypt_field(fd.value_enc, dek_secret, aad=_aad_field(fd.id))
                enc_b64 = _b64e(encrypt_field(pt, dek_backup))
                custom.append({
                    "field_name": fd.field_name,
                    "is_secret": True,
                    "value_plain": None,
                    "value_enc_b64": enc_b64,
                })
            else:
                custom.append({
                    "field_name": fd.field_name,
                    "is_secret": False,
                    "value_plain": fd.value_plain,
                    "value_enc_b64": None,
                })

        exported_keys.append({
            "alias": key.alias,
            "provider": key.provider,
            "key_prefix": key.key_prefix,
            "key_suffix": key.key_suffix,
            "category_id": key.category_id,
            "expires_on": key.expires_on.isoformat() if key.expires_on else None,
            "is_active": key.is_active,
            "last_status": key.last_status,
            "tags": [t.tag for t in key.agent_tags],
            "key_value_enc_b64": kv_enc_b64,
            "notes_enc_b64": notes_enc_b64,
            "custom_fields": custom,
        })

    return {
        "format": "accountmgmt-backup-v1",
        "exported_at": _now_iso(),
        "vault_id": vault_id,
        "total_keys": len(exported_keys),
        "keys": exported_keys,
    }


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------


def import_backup(
    db: Session,
    master_key: MasterKey,
    backup: dict[str, Any],
    *,
    skip_duplicates: bool = True,
    actor: str = "ui:user",
) -> dict[str, int]:
    """
    Import keys from a backup dict into the current vault.

    Returns {"imported": N, "skipped": N, "errors": N}.
    Skips keys whose alias+provider already exists (if skip_duplicates=True).
    Re-encrypts each field from INFO_BACKUP DEK → per-field DEKs.
    """
    if backup.get("format") != "accountmgmt-backup-v1":
        raise ValueError(f"Unknown backup format: {backup.get('format')!r}")

    entries = backup.get("keys", [])
    if len(entries) > 5000:
        raise ValueError(f"Backup too large: {len(entries)} keys (max 5000)")

    dek_value = derive_dek(master_key, INFO_API_KEY_VALUE)
    dek_secret = derive_dek(master_key, INFO_CUSTOM_FIELD_SECRET)
    dek_backup = derive_dek(master_key, INFO_BACKUP)

    from accountmgmt.models.agent_tag import AgentTag
    from accountmgmt.models.audit_log import AuditLog

    stats = {"imported": 0, "skipped": 0, "errors": 0}

    for entry in entries:
        try:
            alias = entry["alias"]
            provider = entry["provider"]

            # Check duplicate
            if skip_duplicates:
                exists = (
                    db.query(ApiKey)
                    .filter(ApiKey.alias == alias, ApiKey.provider == provider)
                    .first()
                )
                if exists:
                    stats["skipped"] += 1
                    continue

            expires: date | None = None
            if entry.get("expires_on"):
                expires = date.fromisoformat(entry["expires_on"])

            # Create the row (no encrypted fields yet)
            api_key = ApiKey(
                alias=alias,
                provider=provider,
                key_prefix=entry.get("key_prefix"),
                key_suffix=entry.get("key_suffix"),
                category_id=entry.get("category_id"),
                expires_on=expires,
                is_active=entry.get("is_active", True),
                last_status=entry.get("last_status"),
            )
            db.add(api_key)
            db.flush()  # get api_key.id

            # Re-encrypt key value under per-field DEK with row AAD
            if entry.get("key_value_enc_b64"):
                pt = decrypt_field(_b64d(entry["key_value_enc_b64"]), dek_backup)
                api_key.key_value_enc = encrypt_field(
                    pt, dek_value, aad=_aad_value(api_key.id)
                )

            # Re-encrypt notes
            if entry.get("notes_enc_b64"):
                pt = decrypt_field(_b64d(entry["notes_enc_b64"]), dek_backup)
                api_key.notes_enc = encrypt_field(
                    pt, dek_value, aad=_aad_notes(api_key.id)
                )

            # Tags
            for tag in entry.get("tags", []):
                db.add(AgentTag(api_key_id=api_key.id, tag=tag))

            # Custom fields
            for cf in entry.get("custom_fields", []):
                from accountmgmt.models.field_definition import FieldDefinition

                fd = FieldDefinition(
                    api_key_id=api_key.id,
                    field_name=cf["field_name"],
                    is_secret=cf.get("is_secret", False),
                )
                db.add(fd)
                db.flush()

                if cf.get("is_secret") and cf.get("value_enc_b64"):
                    pt = decrypt_field(_b64d(cf["value_enc_b64"]), dek_backup)
                    fd.value_enc = encrypt_field(pt, dek_secret, aad=_aad_field(fd.id))
                else:
                    fd.value_plain = cf.get("value_plain")

            db.add(AuditLog(
                occurred_at=_now_iso(),
                event="KEY_CREATED",
                actor=f"{actor}:import",
                api_key_id=api_key.id,
            ))

            # Commit each entry individually so a later failure doesn't roll back
            # entries that have already succeeded.
            db.commit()
            stats["imported"] += 1

        except Exception:  # noqa: BLE001
            db.rollback()
            stats["errors"] += 1

    # End any open autobegin transaction (e.g. from duplicate-check SELECTs
    # where no write occurred in that iteration).
    db.commit()
    return stats


# ---------------------------------------------------------------------------
# CSV import
# ---------------------------------------------------------------------------


def import_csv(
    db: Session,
    master_key: MasterKey,
    csv_text: str,
    *,
    skip_duplicates: bool = True,
) -> dict[str, int]:
    """
    Import API keys from a CSV string.

    Expected columns (first row = header, case-insensitive):
        alias*, provider*, key_value, notes, tags, expires_on

    * = required. All other columns are optional.
    ``tags`` should be semicolon-separated (e.g. ``prod;backend``).
    Rows with blank alias or provider are skipped and counted as errors.

    Returns {"imported": N, "skipped": N, "errors": N}.
    """
    import csv
    import io

    dek_value = derive_dek(master_key, INFO_API_KEY_VALUE)

    from accountmgmt.models.agent_tag import AgentTag
    from accountmgmt.models.audit_log import AuditLog

    stats = {"imported": 0, "skipped": 0, "errors": 0}

    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    # Normalise header names to lowercase
    if reader.fieldnames is None:
        raise ValueError("CSV appears to be empty or has no header row.")

    rows = list(reader)
    if len(rows) > 5000:
        raise ValueError(f"CSV too large: {len(rows)} rows (max 5000).")

    # Map lowercase fieldnames for flexible header casing
    def _get(row: dict, *names: str) -> str:
        for n in names:
            for k, v in row.items():
                if k.strip().lower() == n:
                    return (v or "").strip()
        return ""

    for row in rows:
        try:
            alias = _get(row, "alias", "name")
            provider = _get(row, "provider", "service")
            if not alias or not provider:
                stats["errors"] += 1
                continue

            if skip_duplicates:
                exists = (
                    db.query(ApiKey)
                    .filter(ApiKey.alias == alias, ApiKey.provider == provider)
                    .first()
                )
                if exists:
                    stats["skipped"] += 1
                    continue

            expires_on_str = _get(row, "expires_on", "expires", "expiry")
            expires: date | None = None
            if expires_on_str:
                try:
                    expires = date.fromisoformat(expires_on_str)
                except ValueError:
                    pass  # ignore invalid dates

            api_key = ApiKey(
                alias=alias,
                provider=provider,
                expires_on=expires,
                is_active=True,
            )
            db.add(api_key)
            db.flush()

            key_value = _get(row, "key_value", "key", "value", "token", "secret")
            if key_value:
                from accountmgmt.crypto.aead import encrypt_field as _enc
                api_key.key_value_enc = _enc(
                    key_value.encode(), dek_value, aad=_aad_value(api_key.id)
                )
                prefix = key_value[:6] if len(key_value) >= 6 else key_value
                suffix = key_value[-4:] if len(key_value) >= 4 else ""
                api_key.key_prefix = prefix
                api_key.key_suffix = suffix

            notes = _get(row, "notes", "description", "note")
            if notes:
                from accountmgmt.crypto.aead import encrypt_field as _enc
                api_key.notes_enc = _enc(
                    notes.encode(), dek_value, aad=_aad_notes(api_key.id)
                )

            tags_raw = _get(row, "tags", "tag", "labels")
            for tag in [t.strip() for t in tags_raw.split(";") if t.strip()]:
                db.add(AgentTag(api_key_id=api_key.id, tag=tag))

            db.add(AuditLog(
                occurred_at=_now_iso(),
                event="KEY_CREATED",
                actor="ui:user:csv-import",
                api_key_id=api_key.id,
            ))

            db.commit()
            stats["imported"] += 1

        except Exception:  # noqa: BLE001
            db.rollback()
            stats["errors"] += 1

    db.commit()
    return stats

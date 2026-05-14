"""
Backup / restore endpoints.

GET  /backup/export                 — download encrypted JSON backup
GET  /backup/export-csv             — download keys as plain CSV
POST /backup/import                 — upload and import a backup file
GET  /backup/export?include_inactive=true  — include inactive keys
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from accountmgmt.api.deps import get_session, require_unlocked_vault
from accountmgmt.crypto.master_key import MasterKey
from accountmgmt.crypto.vault_header import header_exists, load_header
from accountmgmt.services.backup_service import export_vault, import_backup, import_csv
from accountmgmt.services.key_service import list_keys

router = APIRouter()


class ImportResult(BaseModel):
    imported: int
    skipped: int
    errors: int


@router.get("/export")
def backup_export(
    include_inactive: bool = False,
    master_key: MasterKey = Depends(require_unlocked_vault),
    db: Session = Depends(get_session),
) -> Response:
    """
    Export all (active) keys as an encrypted JSON backup.
    Returns a file download with Content-Disposition header.
    """
    if not header_exists():
        raise HTTPException(status_code=404, detail="No vault found")

    header = load_header()
    backup_data = export_vault(
        db, master_key, header.vault_id, include_inactive=include_inactive
    )

    json_bytes = json.dumps(backup_data, indent=2, ensure_ascii=False).encode("utf-8")
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"accountmgmt_backup_{timestamp}.json"

    return Response(
        content=json_bytes,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/export-csv")
def backup_export_csv(
    include_inactive: bool = False,
    _mk: MasterKey = Depends(require_unlocked_vault),
    db: Session = Depends(get_session),
) -> Response:
    """
    Export all keys as a plain CSV file (metadata only, no key values).
    Columns: alias, provider, category_id, tags, expires_on, is_active, last_status, created_at
    """
    keys = list_keys(db)
    if not include_inactive:
        keys = [k for k in keys if k.is_active]

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["alias", "provider", "category_id", "tags", "expires_on",
                     "is_active", "last_status", "created_at"])
    for k in keys:
        writer.writerow([
            k.alias,
            k.provider,
            k.category_id or "",
            ";".join(t.tag for t in k.agent_tags),
            k.expires_on or "",
            "1" if k.is_active else "0",
            k.last_status or "",
            k.created_at.isoformat() if k.created_at else "",
        ])

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"accountmgmt_keys_{timestamp}.csv"
    return Response(
        content=buf.getvalue().encode("utf-8"),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/import", response_model=ImportResult)
async def backup_import(
    file: UploadFile = File(...),
    skip_duplicates: bool = True,
    master_key: MasterKey = Depends(require_unlocked_vault),
    db: Session = Depends(get_session),
) -> ImportResult:
    """
    Import keys from a previously exported backup file (multipart upload).
    By default, skips keys whose alias+provider already exists.
    """
    content = await file.read()
    try:
        backup = json.loads(content.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=422, detail="Invalid JSON in backup file")

    try:
        stats = import_backup(db, master_key, backup, skip_duplicates=skip_duplicates)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    return ImportResult(**stats)


@router.post("/import-csv", response_model=ImportResult)
async def backup_import_csv(
    file: UploadFile = File(...),
    skip_duplicates: bool = True,
    master_key: MasterKey = Depends(require_unlocked_vault),
    db: Session = Depends(get_session),
) -> ImportResult:
    """
    Import keys from a CSV file (multipart upload).

    Expected columns (header row required, case-insensitive):
        alias, provider, key_value, notes, tags, expires_on

    ``tags`` should be semicolon-separated (e.g. ``prod;backend``).
    """
    content = await file.read()
    try:
        csv_text = content.decode("utf-8")
    except Exception:
        raise HTTPException(status_code=422, detail="File must be UTF-8 encoded text")

    try:
        stats = import_csv(db, master_key, csv_text, skip_duplicates=skip_duplicates)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    return ImportResult(**stats)


@router.post("/import-csv-text", response_model=ImportResult)
async def backup_import_csv_text(
    body: dict,
    skip_duplicates: bool = True,
    master_key: MasterKey = Depends(require_unlocked_vault),
    db: Session = Depends(get_session),
) -> ImportResult:
    """
    Import keys from CSV text passed as a JSON body ``{"csv_text": "..."}``.
    Used by the Tauri IPC path which cannot do multipart uploads over UDS.
    """
    csv_text = body.get("csv_text", "")
    if not csv_text:
        raise HTTPException(status_code=422, detail="csv_text field is required")

    try:
        stats = import_csv(db, master_key, csv_text, skip_duplicates=skip_duplicates)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    return ImportResult(**stats)


@router.post("/import-json", response_model=ImportResult)
async def backup_import_json(
    backup: dict,
    skip_duplicates: bool = True,
    master_key: MasterKey = Depends(require_unlocked_vault),
    db: Session = Depends(get_session),
) -> ImportResult:
    """
    Import keys from a backup passed as a JSON body.
    Used by the Tauri IPC path (which cannot do multipart uploads).
    Semantically identical to /backup/import.
    """
    try:
        stats = import_backup(db, master_key, backup, skip_duplicates=skip_duplicates)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    return ImportResult(**stats)

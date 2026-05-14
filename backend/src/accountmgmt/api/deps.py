"""Shared FastAPI dependencies."""

from __future__ import annotations

from typing import Generator

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from accountmgmt.db.engine import get_db
from accountmgmt.crypto.master_key import MasterKey
from accountmgmt.vault_state import vault_state


def require_unlocked_vault() -> MasterKey:
    """Dependency: raise 403 if vault is locked, otherwise return Master Key."""
    if not vault_state.is_unlocked:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Vault is locked. Please unlock first.",
        )
    return vault_state.get_master_key()


def get_session(
    master_key: MasterKey = Depends(require_unlocked_vault),
) -> Generator[Session, None, None]:
    """
    Dependency: yield an open DB session. Implicitly requires vault to be unlocked.
    The `master_key` parameter is resolved first so the 403 fires before DB access.
    """
    yield from get_db()

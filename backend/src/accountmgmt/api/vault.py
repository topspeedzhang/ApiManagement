"""
Vault lifecycle endpoints.

POST /vault/create             — first-run: create new vault + generate recovery phrase
POST /vault/unlock             — supply master password → unlock vault
POST /vault/unlock-recovery    — supply BIP39 recovery phrase → unlock vault
POST /vault/lock               — lock vault (clear Master Key from memory)
GET  /vault/status             — is vault initialized? is it unlocked?
POST /vault/change-password    — rotate master password (Master Key unchanged)
POST /vault/verify-recovery    — verify a recovery phrase is valid without unlocking
"""

from __future__ import annotations

import base64
import os

from fastapi import APIRouter, Depends, HTTPException, status
from mnemonic import Mnemonic
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from accountmgmt.api.deps import get_session, require_unlocked_vault
from accountmgmt.auto_lock import restart_auto_lock_task
from accountmgmt.crypto.biometric import (
    delete_wrapped,
    load_wrapped,
    save_wrapped,
    unwrap_master_key,
    wrap_master_key,
)
from accountmgmt.paths import bio_wrapped_path

from accountmgmt.crypto.vault_header import (
    change_master_password,
    create_vault,
    header_exists,
    load_header,
    save_header,
    unlock_with_password,
    unlock_with_recovery,
)
from accountmgmt.crypto.kdf import Argon2Params
from accountmgmt.db.engine import close_db, init_db
from accountmgmt.models.vault_metadata import VaultMetadata
from accountmgmt.vault_state import vault_state

router = APIRouter()

_MNEMONIC = Mnemonic("english")


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class VaultStatusOut(BaseModel):
    initialized: bool
    unlocked: bool


class CreateVaultIn(BaseModel):
    master_password: str = Field(min_length=8, max_length=512)


class CreateVaultOut(BaseModel):
    vault_id: str
    recovery_phrase: str  # 24-word BIP39, shown ONCE — user must write it down
    session_token: str    # opaque token — store in memory, send as X-Session-Token


class UnlockIn(BaseModel):
    master_password: str


class UnlockOut(BaseModel):
    ok: bool
    session_token: str    # opaque token — store in memory, send as X-Session-Token


class UnlockRecoveryIn(BaseModel):
    recovery_phrase: str  # BIP39 24-word phrase
    new_password: str = Field(min_length=8, max_length=512)  # set new password after recovery


class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8, max_length=512)


class VerifyRecoveryIn(BaseModel):
    recovery_phrase: str


class BiometricStatusOut(BaseModel):
    enrolled: bool  # True if bio_wrapped.bin exists on disk


class SetupBiometricOut(BaseModel):
    nonce_hex: str  # 64-char hex — caller must store in macOS Keychain


class UnlockBiometricIn(BaseModel):
    nonce_hex: str


class VaultSettingsOut(BaseModel):
    auto_lock_minutes: int


class VaultSettingsPatch(BaseModel):
    auto_lock_minutes: int = Field(ge=0, le=480)  # 0 = disabled, max 8 hours


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/status", response_model=VaultStatusOut)
def vault_status() -> VaultStatusOut:
    return VaultStatusOut(
        initialized=header_exists(),
        unlocked=vault_state.is_unlocked,
    )


@router.post("/create", response_model=CreateVaultOut, status_code=status.HTTP_201_CREATED)
def vault_create(body: CreateVaultIn) -> CreateVaultOut:
    """
    First-run setup: generate Master Key, wrap with password + recovery phrase.
    The recovery phrase is returned ONCE and must be written down by the user.
    """
    if header_exists():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Vault already exists. Use /vault/unlock.",
        )

    # Generate 24-word BIP39 recovery phrase (256-bit entropy)
    entropy = os.urandom(32)
    recovery_phrase = _MNEMONIC.to_mnemonic(entropy)
    recovery_seed = _MNEMONIC.to_seed(recovery_phrase)[:32]

    header, master_key = create_vault(
        body.master_password,
        recovery_seed=recovery_seed,
    )
    save_header(header)

    # Unlock immediately after creation
    init_db(master_key)
    vault_state.unlock(master_key)

    return CreateVaultOut(
        vault_id=header.vault_id,
        recovery_phrase=recovery_phrase,
        session_token=vault_state.get_session_token(),  # type: ignore[arg-type]
    )


@router.post("/unlock", response_model=UnlockOut)
def vault_unlock(body: UnlockIn) -> UnlockOut:
    if vault_state.is_unlocked:
        return UnlockOut(ok=True, session_token=vault_state.get_session_token())  # type: ignore[arg-type]

    if not header_exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vault not initialized. Use /vault/create first.",
        )

    try:
        header = load_header()
        master_key = unlock_with_password(header, body.master_password)
    except Exception:
        # Do not reveal whether header exists or key is wrong
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid master password.",
        )

    init_db(master_key)
    vault_state.unlock(master_key)
    return UnlockOut(ok=True, session_token=vault_state.get_session_token())  # type: ignore[arg-type]


@router.post("/unlock-recovery", response_model=UnlockOut)
def vault_unlock_recovery(body: UnlockRecoveryIn) -> UnlockOut:
    """
    Recover vault using the BIP39 recovery phrase, then set a new master password.
    The Master Key is preserved (never changes), so all encrypted data remains accessible.
    """
    if not header_exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vault not initialized.")

    # Validate BIP39 phrase
    phrase = body.recovery_phrase.strip()
    if not _MNEMONIC.check(phrase):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="Invalid recovery phrase.")

    recovery_seed = _MNEMONIC.to_seed(phrase)[:32]

    try:
        header = load_header()
        master_key = unlock_with_recovery(header, recovery_seed)
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Recovery phrase does not match this vault.")

    # Re-wrap Master Key under the new password (V3.2 §5.3 — Master Key unchanged)
    change_master_password(header, master_key, body.new_password)
    save_header(header)

    init_db(master_key)
    vault_state.unlock(master_key)
    return UnlockOut(ok=True, session_token=vault_state.get_session_token())  # type: ignore[arg-type]


@router.post("/verify-recovery")
def vault_verify_recovery(body: VerifyRecoveryIn) -> dict:
    """
    Verify that a recovery phrase is syntactically valid (BIP39) and matches
    the current vault. Returns {valid: bool}. Does NOT unlock.
    """
    if not header_exists():
        return {"valid": False, "reason": "no_vault"}

    phrase = body.recovery_phrase.strip()
    if not _MNEMONIC.check(phrase):
        return {"valid": False, "reason": "invalid_bip39"}

    recovery_seed = _MNEMONIC.to_seed(phrase)[:32]
    try:
        header = load_header()
        unlock_with_recovery(header, recovery_seed)
        return {"valid": True}
    except Exception:
        return {"valid": False, "reason": "wrong_phrase"}


@router.post("/lock", status_code=status.HTTP_204_NO_CONTENT)
def vault_lock() -> None:
    vault_state.lock()
    close_db()


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def vault_change_password(body: ChangePasswordIn) -> None:
    if not vault_state.is_unlocked:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Vault is locked.")

    try:
        header = load_header()
        master_key = unlock_with_password(header, body.old_password)
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid old password.")

    change_master_password(header, master_key, body.new_password)
    save_header(header)


# ---------------------------------------------------------------------------
# Biometric unlock
# ---------------------------------------------------------------------------


@router.get("/biometric-status", response_model=BiometricStatusOut)
def vault_biometric_status() -> BiometricStatusOut:
    """Return whether biometric unlock is currently configured."""
    return BiometricStatusOut(enrolled=bio_wrapped_path().exists())


@router.post("/setup-biometric", response_model=SetupBiometricOut)
def vault_setup_biometric(
    master_key: MasterKey = Depends(require_unlocked_vault),  # type: ignore[assignment]
) -> SetupBiometricOut:
    """
    Generate a random nonce, wrap the Master Key with it, persist the
    envelope to disk, and return the nonce (hex) to the caller.

    The caller (Tauri frontend) must store the nonce in the macOS Keychain
    behind a biometric access-control entry.  Biometric authentication is
    enforced by the Tauri command — the backend only handles the crypto.
    """
    # Cast from Depends return type (Any) to MasterKey
    from accountmgmt.crypto.master_key import MasterKey as MK
    if not isinstance(master_key, MK):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Vault is locked.")

    nonce, envelope = wrap_master_key(master_key)
    save_wrapped(envelope)
    return SetupBiometricOut(nonce_hex=nonce.hex())


@router.post("/unlock-biometric", response_model=UnlockOut)
def vault_unlock_biometric(body: UnlockBiometricIn) -> UnlockOut:
    """
    Unlock the vault using the biometric nonce retrieved from Keychain.

    The nonce decrypts bio_wrapped.bin to recover the Master Key; no
    Argon2 derivation is performed (instant unlock).
    """
    if vault_state.is_unlocked:
        return UnlockOut(ok=True, session_token=vault_state.get_session_token())  # type: ignore[arg-type]

    if not header_exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vault not initialized.")

    try:
        nonce_bytes = bytes.fromhex(body.nonce_hex)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="nonce_hex must be a valid hex string.")

    try:
        envelope = load_wrapped()
        master_key = unwrap_master_key(nonce_bytes, envelope)
    except (FileNotFoundError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Biometric unlock failed — re-enable in Settings.")

    init_db(master_key)
    vault_state.unlock(master_key)
    return UnlockOut(ok=True, session_token=vault_state.get_session_token())  # type: ignore[arg-type]


@router.delete("/biometric", status_code=status.HTTP_204_NO_CONTENT)
def vault_disable_biometric() -> None:
    """Remove the on-disk wrapped envelope, disabling biometric unlock."""
    delete_wrapped()


@router.get("/settings", response_model=VaultSettingsOut)
def vault_settings_get(
    db: Session = Depends(get_session),
) -> VaultSettingsOut:
    """Return current vault settings (auto-lock timeout, etc.)."""
    row = db.get(VaultMetadata, "auto_lock_minutes")
    minutes = int(row.value) if row else 15
    return VaultSettingsOut(auto_lock_minutes=minutes)


@router.patch("/settings", response_model=VaultSettingsOut)
def vault_settings_patch(
    body: VaultSettingsPatch,
    db: Session = Depends(get_session),
) -> VaultSettingsOut:
    """Update vault settings. Changes take effect immediately."""
    row = db.get(VaultMetadata, "auto_lock_minutes")
    if row is None:
        row = VaultMetadata(key="auto_lock_minutes", value=str(body.auto_lock_minutes))
        db.add(row)
    else:
        row.value = str(body.auto_lock_minutes)
    db.commit()

    # Apply new timeout to the running background task
    restart_auto_lock_task(body.auto_lock_minutes)

    return VaultSettingsOut(auto_lock_minutes=body.auto_lock_minutes)

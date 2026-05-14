"""
vault.header.json — solves the V3.1 chicken-and-egg unlock problem.

The header is a plaintext JSON file (permissions 0600) that holds everything
needed to derive the Master Key:
  - vault_id, schema_version
  - cipher info
  - per-method KDF parameters and salts (password / recovery / keychain)
  - wrapped Master Keys (each is an AEAD envelope sealed by the corresponding KEK)

The Master Key itself is NEVER stored, only its wrapped forms. See V3.2 §4.2.
"""

from __future__ import annotations

import base64
import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from accountmgmt.crypto.aead import decrypt_field, encrypt_field
from accountmgmt.crypto.kdf import (
    ARGON2_DEFAULT_PARAMS,
    Argon2Params,
    derive_kek,
    generate_salt,
)
from accountmgmt.crypto.master_key import MasterKey, generate_master_key
from accountmgmt.paths import ensure_file_perms, vault_header_path

SCHEMA_VERSION = 1
CIPHER_LABEL = "sqlcipher-4"


def _b64encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _b64decode(data: str) -> bytes:
    return base64.b64decode(data.encode("ascii"))


@dataclass
class WrappedKey:
    """An AEAD-sealed envelope of the Master Key under a particular KEK."""

    envelope: bytes  # the full [version|nonce|ct|tag] envelope from aead.encrypt_field

    def to_dict(self) -> dict:
        return {"envelope": _b64encode(self.envelope)}

    @classmethod
    def from_dict(cls, data: dict) -> WrappedKey:
        return cls(envelope=_b64decode(data["envelope"]))


@dataclass
class KdfMaterial:
    """KDF parameters + salt for one unlock method."""

    params: Argon2Params
    salt: bytes

    def to_dict(self) -> dict:
        return {**self.params.to_dict(), "salt": _b64encode(self.salt)}

    @classmethod
    def from_dict(cls, data: dict) -> KdfMaterial:
        return cls(
            params=Argon2Params.from_dict(data),
            salt=_b64decode(data["salt"]),
        )


@dataclass
class VaultHeader:
    """In-memory representation of vault.header.json."""

    vault_id: str
    schema_version: int = SCHEMA_VERSION
    cipher: str = CIPHER_LABEL
    created_at: str = field(default_factory=lambda: _utc_now_iso())
    last_password_change_at: str = field(default_factory=lambda: _utc_now_iso())

    # KDF material (one per active unlock method)
    password_kdf: KdfMaterial | None = None
    recovery_kdf: KdfMaterial | None = None

    # Wrapped Master Keys (one per active unlock method)
    wrapped_password: WrappedKey | None = None
    wrapped_recovery: WrappedKey | None = None
    wrapped_keychain: WrappedKey | None = None

    def to_json(self) -> str:
        payload = {
            "vault_id": self.vault_id,
            "schema_version": self.schema_version,
            "cipher": self.cipher,
            "created_at": self.created_at,
            "last_password_change_at": self.last_password_change_at,
            "kdf": {
                "password": self.password_kdf.to_dict() if self.password_kdf else None,
                "recovery": self.recovery_kdf.to_dict() if self.recovery_kdf else None,
            },
            "wrapped_master_keys": {
                "password": self.wrapped_password.to_dict() if self.wrapped_password else None,
                "recovery": self.wrapped_recovery.to_dict() if self.wrapped_recovery else None,
                "keychain": self.wrapped_keychain.to_dict() if self.wrapped_keychain else None,
            },
        }
        return json.dumps(payload, indent=2, ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str) -> VaultHeader:
        data = json.loads(text)
        kdf = data.get("kdf") or {}
        wraps = data.get("wrapped_master_keys") or {}
        return cls(
            vault_id=data["vault_id"],
            schema_version=int(data.get("schema_version", SCHEMA_VERSION)),
            cipher=data.get("cipher", CIPHER_LABEL),
            created_at=data.get("created_at", _utc_now_iso()),
            last_password_change_at=data.get("last_password_change_at", _utc_now_iso()),
            password_kdf=KdfMaterial.from_dict(kdf["password"]) if kdf.get("password") else None,
            recovery_kdf=KdfMaterial.from_dict(kdf["recovery"]) if kdf.get("recovery") else None,
            wrapped_password=WrappedKey.from_dict(wraps["password"]) if wraps.get("password") else None,
            wrapped_recovery=WrappedKey.from_dict(wraps["recovery"]) if wraps.get("recovery") else None,
            wrapped_keychain=WrappedKey.from_dict(wraps["keychain"]) if wraps.get("keychain") else None,
        )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def header_exists(path: Path | None = None) -> bool:
    return (path or vault_header_path()).exists()


def save_header(header: VaultHeader, path: Path | None = None) -> None:
    target = path or vault_header_path()
    target.parent.mkdir(parents=True, exist_ok=True)

    # Atomic write: write to .tmp then rename, then chmod.
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(header.to_json(), encoding="utf-8")
    os.replace(tmp, target)
    ensure_file_perms(target, mode=0o600)


def load_header(path: Path | None = None) -> VaultHeader:
    target = path or vault_header_path()
    if not target.exists():
        raise FileNotFoundError(f"Vault header not found: {target}")
    ensure_file_perms(target, mode=0o600)
    return VaultHeader.from_json(target.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# High-level vault initialization / unlock
# ---------------------------------------------------------------------------


def create_vault(
    master_password: str,
    recovery_seed: bytes | None = None,
    *,
    params: Argon2Params = ARGON2_DEFAULT_PARAMS,
) -> tuple[VaultHeader, MasterKey]:
    """
    Create a new vault: generate Master Key, wrap with password (and recovery if provided).

    Returns the populated VaultHeader (not yet persisted) and the Master Key.
    Caller is responsible for save_header() once they're sure the vault should exist.
    """
    if not master_password:
        raise ValueError("Master password must be non-empty")

    master_key = generate_master_key()
    header = VaultHeader(vault_id=str(uuid.uuid4()))

    # Password slot
    pwd_salt = generate_salt()
    pwd_kek = derive_kek(master_password, pwd_salt, params)
    header.password_kdf = KdfMaterial(params=params, salt=pwd_salt)
    header.wrapped_password = WrappedKey(
        envelope=encrypt_field(master_key.raw, pwd_kek, aad=_aad_for("password")),
    )

    # Recovery slot (optional at create time, but normally set during onboarding)
    if recovery_seed is not None:
        rec_salt = generate_salt()
        rec_kek = derive_kek(recovery_seed, rec_salt, params)
        header.recovery_kdf = KdfMaterial(params=params, salt=rec_salt)
        header.wrapped_recovery = WrappedKey(
            envelope=encrypt_field(master_key.raw, rec_kek, aad=_aad_for("recovery")),
        )

    return header, master_key


def unlock_with_password(header: VaultHeader, master_password: str) -> MasterKey:
    """Unlock vault using the master password."""
    if header.password_kdf is None or header.wrapped_password is None:
        raise ValueError("Vault has no password slot configured")

    kek = derive_kek(master_password, header.password_kdf.salt, header.password_kdf.params)
    plaintext = decrypt_field(
        header.wrapped_password.envelope, kek, aad=_aad_for("password")
    )
    return MasterKey(plaintext)


def unlock_with_recovery(header: VaultHeader, recovery_seed: bytes) -> MasterKey:
    """Unlock vault using the recovery phrase seed."""
    if header.recovery_kdf is None or header.wrapped_recovery is None:
        raise ValueError("Vault has no recovery slot configured")

    kek = derive_kek(recovery_seed, header.recovery_kdf.salt, header.recovery_kdf.params)
    plaintext = decrypt_field(
        header.wrapped_recovery.envelope, kek, aad=_aad_for("recovery")
    )
    return MasterKey(plaintext)


def change_master_password(
    header: VaultHeader,
    master_key: MasterKey,
    new_password: str,
    *,
    params: Argon2Params = ARGON2_DEFAULT_PARAMS,
) -> VaultHeader:
    """
    Re-wrap the (unchanged) Master Key under a new password-derived KEK.

    Implements V3.2 §5.3: the Master Key never changes, so the SQLCipher
    database does NOT need re-encryption. Only the password wrapping is rotated.
    """
    if not new_password:
        raise ValueError("New password must be non-empty")

    new_salt = generate_salt()
    new_kek = derive_kek(new_password, new_salt, params)
    header.password_kdf = KdfMaterial(params=params, salt=new_salt)
    header.wrapped_password = WrappedKey(
        envelope=encrypt_field(master_key.raw, new_kek, aad=_aad_for("password")),
    )
    header.last_password_change_at = _utc_now_iso()
    return header


def _aad_for(slot: str) -> bytes:
    """
    Build associated data for a wrap envelope. Including the slot name binds
    the ciphertext to its slot, preventing cross-slot envelope swaps.
    """
    return f"accountmgmt:v1:wrap:{slot}".encode("ascii")

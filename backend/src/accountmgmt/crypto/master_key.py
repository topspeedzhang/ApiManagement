"""
Master Key lifecycle and DEK derivation.

The Master Key is a 256-bit random value that NEVER changes after vault
creation (V3.2 §5.2). It is wrapped with one or more KEKs (derived from
master password / recovery phrase / Touch ID) and stored in vault.header.json.

Per-purpose Data Encryption Keys (DEKs) are derived via HKDF-SHA256 using
distinct `info` strings for separation of concerns.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MASTER_KEY_BYTES = 32  # 256-bit


# HKDF info strings — adding a new use-case means adding a new constant here.
INFO_API_KEY_VALUE = b"accountmgmt:v1:api-key-value"
INFO_CUSTOM_FIELD_SECRET = b"accountmgmt:v1:custom-field-secret"
INFO_BACKUP = b"accountmgmt:v1:backup"
INFO_SQLCIPHER_KEY = b"accountmgmt:v1:sqlcipher"


@dataclass(frozen=True)
class MasterKey:
    """A 256-bit master key. Treat as a sensitive byte sequence."""

    raw: bytes

    def __post_init__(self) -> None:
        if len(self.raw) != MASTER_KEY_BYTES:
            raise ValueError(
                f"Master key must be {MASTER_KEY_BYTES} bytes, got {len(self.raw)}"
            )

    def __repr__(self) -> str:
        return f"MasterKey(<{MASTER_KEY_BYTES * 8}-bit>)"


def generate_master_key() -> MasterKey:
    """Generate a fresh random Master Key from the OS CSPRNG."""
    return MasterKey(os.urandom(MASTER_KEY_BYTES))


def derive_dek(master_key: MasterKey, info: bytes, length: int = 32) -> bytes:
    """
    Derive a per-purpose Data Encryption Key from the Master Key.

    Different purposes (API key value, custom-field secret, backup, etc.) use
    distinct `info` constants so a leak in one DEK does not compromise others.
    """
    if length < 16 or length > 64:
        raise ValueError(f"DEK length out of supported range: {length}")

    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=length,
        salt=None,
        info=info,
    )
    return hkdf.derive(master_key.raw)

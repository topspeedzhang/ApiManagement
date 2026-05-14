"""Cryptography primitives for vault key management and field encryption."""

from accountmgmt.crypto.aead import (
    FIELD_VERSION,
    decrypt_field,
    encrypt_field,
)
from accountmgmt.crypto.kdf import (
    ARGON2_DEFAULT_PARAMS,
    Argon2Params,
    derive_kek,
)
from accountmgmt.crypto.master_key import (
    MasterKey,
    derive_dek,
    generate_master_key,
)

__all__ = [
    "ARGON2_DEFAULT_PARAMS",
    "Argon2Params",
    "FIELD_VERSION",
    "MasterKey",
    "decrypt_field",
    "derive_dek",
    "derive_kek",
    "encrypt_field",
    "generate_master_key",
]

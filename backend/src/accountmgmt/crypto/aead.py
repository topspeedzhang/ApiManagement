"""
AES-256-GCM authenticated encryption with versioned envelope.

Envelope format (V3.2 §5.4):
    [version: 1B][nonce: 12B][ciphertext: N bytes][tag: 16B]

Nonces are randomly generated per-encryption (NEVER reused with same key).
"""

from __future__ import annotations

import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FIELD_VERSION = 0x01
NONCE_BYTES = 12
TAG_BYTES = 16
KEY_BYTES = 32


def encrypt_field(plaintext: bytes, key: bytes, *, aad: bytes | None = None) -> bytes:
    """
    Encrypt plaintext with AES-256-GCM and return versioned envelope.

    Args:
        plaintext: data to encrypt
        key: 32-byte (256-bit) data encryption key
        aad: optional associated data (authenticated but not encrypted)
    """
    if len(key) != KEY_BYTES:
        raise ValueError(f"Key must be {KEY_BYTES} bytes, got {len(key)}")

    nonce = os.urandom(NONCE_BYTES)
    aesgcm = AESGCM(key)
    # cryptography's AESGCM.encrypt returns ciphertext || tag
    ct_and_tag = aesgcm.encrypt(nonce, plaintext, aad)

    return bytes([FIELD_VERSION]) + nonce + ct_and_tag


def decrypt_field(envelope: bytes, key: bytes, *, aad: bytes | None = None) -> bytes:
    """
    Decrypt versioned envelope and return plaintext.

    Args:
        envelope: bytes produced by encrypt_field()
        key: 32-byte (256-bit) data encryption key
        aad: same associated data passed at encryption time
    """
    if len(key) != KEY_BYTES:
        raise ValueError(f"Key must be {KEY_BYTES} bytes, got {len(key)}")

    if len(envelope) < 1 + NONCE_BYTES + TAG_BYTES:
        raise ValueError("Envelope too short")

    version = envelope[0]
    if version != FIELD_VERSION:
        raise ValueError(f"Unsupported envelope version: {version}")

    nonce = envelope[1 : 1 + NONCE_BYTES]
    ct_and_tag = envelope[1 + NONCE_BYTES :]

    aesgcm = AESGCM(key)
    return aesgcm.decrypt(nonce, ct_and_tag, aad)

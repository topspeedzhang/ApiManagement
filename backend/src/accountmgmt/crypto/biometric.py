"""
Biometric-nonce wrapped Master Key storage.

When the user enables Touch ID unlock we:
  1. Generate a random 32-byte `nonce`.
  2. AES-256-GCM-encrypt the Master Key raw bytes with `nonce` as the key.
  3. Persist the ciphertext envelope to disk (bio_wrapped.bin).
  4. Return the nonce (hex) to the Tauri frontend, which stores it in
     the macOS Keychain (protected by the user's login keychain).

On Touch ID unlock the frontend retrieves the nonce from Keychain (after
the user passes the biometric check enforced by the Tauri command), then
calls POST /vault/unlock-biometric with the nonce; the backend reads
bio_wrapped.bin, decrypts it, and reconstructs the MasterKey.

Security model:
  - An attacker who has the on-disk bio_wrapped.bin but not the nonce
    cannot reconstruct the Master Key (AES-256-GCM with a random 32-byte key).
  - The nonce lives in the macOS Keychain, which requires the user's login
    password to access from another process.
  - Touch ID enforcement is done by the Tauri command before the Keychain
    read; bypassing it requires process-level code execution in the app,
    which already implies full compromise.
"""

from __future__ import annotations

import os

from accountmgmt.crypto.aead import decrypt_field, encrypt_field
from accountmgmt.crypto.master_key import MasterKey
from accountmgmt.paths import bio_wrapped_path


def wrap_master_key(master_key: MasterKey) -> tuple[bytes, bytes]:
    """
    Wrap ``master_key`` under a freshly-generated random nonce.

    Returns ``(nonce, envelope)`` where:
      - ``nonce``    32-byte random key (to be stored in macOS Keychain)
      - ``envelope`` AES-256-GCM ciphertext (to be stored on disk)
    """
    nonce = os.urandom(32)
    envelope = encrypt_field(master_key.raw, nonce)  # no AAD — portable
    return nonce, envelope


def unwrap_master_key(nonce_bytes: bytes, envelope: bytes) -> MasterKey:
    """
    Unwrap the Master Key from ``envelope`` using ``nonce_bytes``.

    Raises ``ValueError`` if decryption fails (wrong nonce or tampered file).
    """
    try:
        raw = decrypt_field(envelope, nonce_bytes)
    except Exception as exc:
        raise ValueError("Biometric unwrap failed — wrong nonce or corrupted file") from exc
    return MasterKey(raw)


def save_wrapped(envelope: bytes) -> None:
    """Persist the wrapped envelope to ``bio_wrapped.bin``."""
    path = bio_wrapped_path()
    path.write_bytes(envelope)
    try:
        path.chmod(0o600)
    except OSError:
        pass


def load_wrapped() -> bytes:
    """Load and return the wrapped envelope from disk."""
    path = bio_wrapped_path()
    if not path.exists():
        raise FileNotFoundError("Biometric unlock not configured for this vault")
    return path.read_bytes()


def delete_wrapped() -> None:
    """Remove the on-disk wrapped envelope (disables biometric unlock)."""
    path = bio_wrapped_path()
    if path.exists():
        path.unlink()

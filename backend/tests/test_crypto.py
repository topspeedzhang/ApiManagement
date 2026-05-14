"""Tests for the crypto package: AEAD envelope, KDF, and vault header lifecycle."""

from __future__ import annotations

import os
import pytest

from accountmgmt.crypto import (
    Argon2Params,
    decrypt_field,
    derive_dek,
    derive_kek,
    encrypt_field,
    generate_master_key,
)
from accountmgmt.crypto.master_key import (
    INFO_API_KEY_VALUE,
    INFO_BACKUP,
    INFO_CUSTOM_FIELD_SECRET,
)
from accountmgmt.crypto.vault_header import (
    VaultHeader,
    change_master_password,
    create_vault,
    load_header,
    save_header,
    unlock_with_password,
    unlock_with_recovery,
)


# Use lower Argon2 cost for tests so they run in <1s.
TEST_PARAMS = Argon2Params(memory_kib=8192, iterations=1, parallelism=1)


# ---------------- AEAD envelope ----------------


class TestAead:
    def test_roundtrip(self):
        key = os.urandom(32)
        plaintext = b"sk-proj-secret-value-12345"
        envelope = encrypt_field(plaintext, key)
        assert envelope[0] == 0x01  # version
        assert decrypt_field(envelope, key) == plaintext

    def test_unique_nonce_per_encryption(self):
        key = os.urandom(32)
        env1 = encrypt_field(b"hello", key)
        env2 = encrypt_field(b"hello", key)
        # Same plaintext, same key, but envelopes must differ (random nonce).
        assert env1 != env2

    def test_aad_binding(self):
        key = os.urandom(32)
        envelope = encrypt_field(b"data", key, aad=b"context-A")
        # Wrong aad must fail
        with pytest.raises(Exception):
            decrypt_field(envelope, key, aad=b"context-B")
        # Correct aad must succeed
        assert decrypt_field(envelope, key, aad=b"context-A") == b"data"

    def test_tampered_ciphertext_rejected(self):
        key = os.urandom(32)
        envelope = bytearray(encrypt_field(b"data", key))
        envelope[-1] ^= 0xFF  # flip a tag bit
        with pytest.raises(Exception):
            decrypt_field(bytes(envelope), key)

    def test_wrong_key_rejected(self):
        envelope = encrypt_field(b"data", os.urandom(32))
        with pytest.raises(Exception):
            decrypt_field(envelope, os.urandom(32))

    def test_invalid_key_length(self):
        with pytest.raises(ValueError):
            encrypt_field(b"x", b"short-key")


# ---------------- KDF ----------------


class TestKdf:
    def test_deterministic_with_same_inputs(self):
        salt = os.urandom(16)
        a = derive_kek("password123", salt, TEST_PARAMS)
        b = derive_kek("password123", salt, TEST_PARAMS)
        assert a == b
        assert len(a) == 32

    def test_different_passwords_yield_different_keks(self):
        salt = os.urandom(16)
        a = derive_kek("password123", salt, TEST_PARAMS)
        b = derive_kek("different-password", salt, TEST_PARAMS)
        assert a != b

    def test_different_salts_yield_different_keks(self):
        a = derive_kek("password", os.urandom(16), TEST_PARAMS)
        b = derive_kek("password", os.urandom(16), TEST_PARAMS)
        assert a != b


# ---------------- HKDF DEK derivation ----------------


class TestDek:
    def test_different_info_yields_different_dek(self):
        mk = generate_master_key()
        a = derive_dek(mk, INFO_API_KEY_VALUE)
        b = derive_dek(mk, INFO_CUSTOM_FIELD_SECRET)
        c = derive_dek(mk, INFO_BACKUP)
        assert len({a, b, c}) == 3
        assert all(len(x) == 32 for x in (a, b, c))

    def test_deterministic_for_same_info(self):
        mk = generate_master_key()
        assert derive_dek(mk, INFO_API_KEY_VALUE) == derive_dek(mk, INFO_API_KEY_VALUE)


# ---------------- Vault header / three-layer key architecture ----------------


class TestVaultHeader:
    def test_create_unlock_with_password(self):
        header, master_key = create_vault("my-strong-password", params=TEST_PARAMS)
        assert header.password_kdf is not None
        assert header.wrapped_password is not None

        recovered = unlock_with_password(header, "my-strong-password")
        assert recovered.raw == master_key.raw

    def test_unlock_wrong_password_fails(self):
        header, _ = create_vault("correct-password", params=TEST_PARAMS)
        with pytest.raises(Exception):
            unlock_with_password(header, "wrong-password")

    def test_create_with_recovery_phrase(self):
        recovery_seed = os.urandom(32)
        header, master_key = create_vault(
            "password",
            recovery_seed=recovery_seed,
            params=TEST_PARAMS,
        )
        assert header.recovery_kdf is not None
        assert header.wrapped_recovery is not None

        # Both unlock methods should yield the same Master Key.
        from_pwd = unlock_with_password(header, "password")
        from_rec = unlock_with_recovery(header, recovery_seed)
        assert from_pwd.raw == master_key.raw == from_rec.raw

    def test_change_password_preserves_master_key(self):
        """V3.2 §5.3: changing password must NOT change the Master Key."""
        header, original_mk = create_vault("old-password", params=TEST_PARAMS)
        change_master_password(header, original_mk, "new-password", params=TEST_PARAMS)

        # Old password no longer works
        with pytest.raises(Exception):
            unlock_with_password(header, "old-password")

        # New password works AND yields the same Master Key
        recovered = unlock_with_password(header, "new-password")
        assert recovered.raw == original_mk.raw

    def test_change_password_does_not_affect_recovery(self):
        recovery_seed = os.urandom(32)
        header, _ = create_vault(
            "old-password", recovery_seed=recovery_seed, params=TEST_PARAMS,
        )
        change_master_password(header, unlock_with_password(header, "old-password"),
                               "new-password", params=TEST_PARAMS)

        # Recovery still works
        assert unlock_with_recovery(header, recovery_seed)

    def test_aad_prevents_slot_swap(self):
        """Swapping wrapped_password into wrapped_recovery slot must be rejected."""
        header, _ = create_vault(
            "password", recovery_seed=os.urandom(32), params=TEST_PARAMS,
        )
        # Swap the envelopes
        header.wrapped_recovery, header.wrapped_password = (
            header.wrapped_password,
            header.wrapped_recovery,
        )
        # Both unlock methods should fail because aad no longer matches
        with pytest.raises(Exception):
            unlock_with_password(header, "password")

    def test_serialize_roundtrip(self, tmp_path):
        recovery_seed = os.urandom(32)
        header, master_key = create_vault(
            "password", recovery_seed=recovery_seed, params=TEST_PARAMS,
        )
        path = tmp_path / "vault.header.json"
        save_header(header, path=path)
        # File permissions are 0600
        assert (path.stat().st_mode & 0o777) == 0o600

        loaded = load_header(path=path)
        assert unlock_with_password(loaded, "password").raw == master_key.raw
        assert unlock_with_recovery(loaded, recovery_seed).raw == master_key.raw

    def test_serialize_includes_all_metadata(self, tmp_path):
        header, _ = create_vault("p", params=TEST_PARAMS)
        path = tmp_path / "h.json"
        save_header(header, path=path)
        text = path.read_text("utf-8")
        # Plain JSON, not encrypted
        assert "vault_id" in text
        assert "schema_version" in text
        assert "argon2id" in text

"""Tests for recovery phrase unlock flow."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from accountmgmt.app import create_app
from accountmgmt.crypto.kdf import Argon2Params
from accountmgmt.crypto.vault_header import create_vault as _create_vault
from accountmgmt.db.engine import close_db
from accountmgmt.vault_state import vault_state

TEST_PARAMS = Argon2Params(memory_kib=8192, iterations=1, parallelism=1)


@pytest.fixture(autouse=True)
def reset_state(tmp_path, monkeypatch):
    import accountmgmt.paths as paths_module
    import accountmgmt.crypto.vault_header as vh
    import accountmgmt.api.vault as api_vault_module

    header_path = tmp_path / "vault.header.json"
    db_path = tmp_path / "vault.db"

    import accountmgmt.db.engine as db_engine_module

    # Patch paths module attribute
    monkeypatch.setattr(paths_module, "vault_header_path", lambda: header_path)
    monkeypatch.setattr(paths_module, "vault_db_path", lambda: db_path)

    # Patch each module's locally-bound reference (imported at module load time)
    monkeypatch.setattr(vh, "vault_header_path", lambda: header_path)
    monkeypatch.setattr(db_engine_module, "vault_db_path", lambda: db_path)

    # Patch api/vault.py's imported references
    monkeypatch.setattr(api_vault_module, "header_exists", lambda p=None: (p or header_path).exists())
    monkeypatch.setattr(api_vault_module, "load_header", lambda p=None: vh.VaultHeader.from_json(header_path.read_text()))
    monkeypatch.setattr(api_vault_module, "save_header", lambda h, path=None: _save_header_to(h, path or header_path))

    # Lower KDF cost for tests
    monkeypatch.setattr(vh, "ARGON2_DEFAULT_PARAMS", TEST_PARAMS)

    vault_state.lock()
    close_db()
    yield
    vault_state.lock()
    close_db()


def _save_header_to(header, path):
    """Helper: save vault header to explicit path."""
    from accountmgmt.crypto.vault_header import save_header as real_save
    real_save(header, path=path)


@pytest.fixture
def client():
    return TestClient(create_app(), raise_server_exceptions=True)


class TestRecoveryFlow:
    def test_create_vault_includes_24_word_phrase(self, client):
        r = client.post("/vault/create", json={"master_password": "StrongPass123!"})
        assert r.status_code == 201
        phrase = r.json()["recovery_phrase"]
        assert len(phrase.split()) == 24

    def test_verify_recovery_valid(self, client):
        r = client.post("/vault/create", json={"master_password": "StrongPass123!"})
        phrase = r.json()["recovery_phrase"]

        r2 = client.post("/vault/verify-recovery", json={"recovery_phrase": phrase})
        assert r2.status_code == 200
        assert r2.json()["valid"] is True

    def test_verify_recovery_wrong_phrase(self, client):
        client.post("/vault/create", json={"master_password": "StrongPass123!"})
        # Use a syntactically valid BIP39 but wrong phrase
        fake = "abandon " * 23 + "art"
        r = client.post("/vault/verify-recovery", json={"recovery_phrase": fake})
        assert r.status_code == 200
        assert r.json()["valid"] is False
        assert r.json()["reason"] == "wrong_phrase"

    def test_verify_recovery_invalid_bip39(self, client):
        client.post("/vault/create", json={"master_password": "StrongPass123!"})
        r = client.post("/vault/verify-recovery", json={"recovery_phrase": "not valid words at all"})
        assert r.status_code == 200
        assert r.json()["valid"] is False

    def test_unlock_with_recovery_phrase(self, client):
        # Create vault and capture recovery phrase
        r = client.post("/vault/create", json={"master_password": "OldPass123!"})
        phrase = r.json()["recovery_phrase"]

        # Lock
        client.post("/vault/lock")

        # Recover with new password
        r2 = client.post("/vault/unlock-recovery", json={
            "recovery_phrase": phrase,
            "new_password": "NewPass456!",
        })
        assert r2.status_code == 200
        assert r2.json()["ok"] is True

        # Old password no longer works
        client.post("/vault/lock")
        r3 = client.post("/vault/unlock", json={"master_password": "OldPass123!"})
        assert r3.status_code == 401

        # New password works
        r4 = client.post("/vault/unlock", json={"master_password": "NewPass456!"})
        assert r4.status_code == 200

    def test_recovery_preserves_existing_keys(self, client):
        """After recovery, encrypted data must still be accessible."""
        r = client.post("/vault/create", json={"master_password": "OldPass123!"})
        phrase = r.json()["recovery_phrase"]

        # Add a key
        r2 = client.post("/keys", json={
            "alias": "Test Key",
            "provider": "OpenAI",
            "key_value": "sk-proj-recovery-test-value",
        })
        key_id = r2.json()["id"]

        # Lock and recover
        client.post("/vault/lock")
        client.post("/vault/unlock-recovery", json={
            "recovery_phrase": phrase,
            "new_password": "NewPass456!",
        })

        # Key must still be revealable
        r3 = client.get(f"/keys/{key_id}/reveal")
        assert r3.status_code == 200
        assert r3.json()["key_value"] == "sk-proj-recovery-test-value"

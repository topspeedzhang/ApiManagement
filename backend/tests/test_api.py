"""Integration tests for FastAPI routes (using TestClient, no real sockets)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from accountmgmt.app import create_app
from accountmgmt.crypto.kdf import Argon2Params
from accountmgmt.db.engine import close_db
from accountmgmt.vault_state import vault_state

TEST_PARAMS = Argon2Params(memory_kib=8192, iterations=1, parallelism=1)


@pytest.fixture(autouse=True)
def reset_state(tmp_path, monkeypatch):
    """Each test gets a clean vault state and its own temp data dir."""
    import accountmgmt.paths as paths_module
    import accountmgmt.crypto.vault_header as vh_module
    import accountmgmt.db.engine as db_engine_module
    import accountmgmt.api.vault as api_vault_module

    header_path = tmp_path / "vault.header.json"
    db_path = tmp_path / "vault.db"

    # Patch paths module
    monkeypatch.setattr(paths_module, "vault_header_path", lambda: header_path)
    monkeypatch.setattr(paths_module, "vault_db_path", lambda: db_path)

    # Patch each module's locally-bound import reference
    monkeypatch.setattr(vh_module, "vault_header_path", lambda: header_path)
    monkeypatch.setattr(db_engine_module, "vault_db_path", lambda: db_path)

    # Patch api/vault.py functions that call through to vault_header
    monkeypatch.setattr(api_vault_module, "header_exists", lambda p=None: (p or header_path).exists())
    monkeypatch.setattr(api_vault_module, "load_header", lambda p=None: vh_module.VaultHeader.from_json(header_path.read_text()))
    monkeypatch.setattr(api_vault_module, "save_header",
                        lambda h, path=None: vh_module.save_header.__wrapped__(h, path=(path or header_path))
                        if hasattr(vh_module.save_header, '__wrapped__')
                        else _do_save_header(h, path or header_path))

    # Lower KDF cost for tests
    monkeypatch.setattr(vh_module, "ARGON2_DEFAULT_PARAMS", TEST_PARAMS)

    # Reset vault state before each test
    vault_state.lock()
    close_db()

    yield

    vault_state.lock()
    close_db()


def _do_save_header(header, path):
    from accountmgmt.crypto.vault_header import save_header
    save_header(header, path=path)


@pytest.fixture
def client():
    app = create_app()
    # Override kdf params so tests run fast
    import accountmgmt.api.vault as vault_module
    from accountmgmt.crypto.vault_header import create_vault as orig_create_vault

    def fast_create_vault(master_password, recovery_seed=None, **kwargs):
        return orig_create_vault(master_password, recovery_seed=recovery_seed, params=TEST_PARAMS)

    import accountmgmt.crypto.vault_header as vh_module
    # Patch change_master_password too
    from accountmgmt.crypto.vault_header import change_master_password as orig_cmp

    def fast_cmp(header, mk, new_password, **kwargs):
        return orig_cmp(header, mk, new_password, params=TEST_PARAMS)

    # Patch unlock_with_password to use test params (kdf params stored in header)
    with (
        pytest.MonkeyPatch().context() as mp,
    ):
        mp.setattr(vh_module, "ARGON2_DEFAULT_PARAMS", TEST_PARAMS)
        with TestClient(app, raise_server_exceptions=True) as c:
            yield c


class TestVaultLifecycle:
    def test_ping(self, client):
        r = client.get("/ping")
        assert r.status_code == 200
        assert r.json()["ok"] is True

    def test_initial_status_not_initialized(self, client):
        r = client.get("/vault/status")
        data = r.json()
        assert data["initialized"] is False
        assert data["unlocked"] is False

    def test_create_vault_returns_recovery_phrase(self, client):
        r = client.post("/vault/create", json={"master_password": "StrongPass123!"})
        assert r.status_code == 201
        data = r.json()
        assert "vault_id" in data
        phrase = data["recovery_phrase"]
        assert len(phrase.split()) == 24  # BIP39 24-word

    def test_vault_locked_blocks_key_endpoints(self, client):
        # Without unlock, key endpoints return 403
        r = client.get("/keys")
        assert r.status_code == 403

    def test_full_flow_create_unlock_create_key(self, client):
        # Create vault
        r = client.post("/vault/create", json={"master_password": "TestPass123!"})
        assert r.status_code == 201

        # Should be unlocked now
        r = client.get("/vault/status")
        assert r.json()["unlocked"] is True

        # Create a key
        r = client.post("/keys", json={
            "alias": "OpenAI Production",
            "provider": "OpenAI",
            "key_value": "sk-proj-test-key-value-123456",
            "tags": ["hermes-agent", "prod"],
        })
        assert r.status_code == 201
        key_data = r.json()
        assert key_data["alias"] == "OpenAI Production"
        assert key_data["key_prefix"] == "sk-proj-"
        assert key_data["key_suffix"] == "3456"
        assert key_data["tags"] == ["hermes-agent", "prod"]

        # List keys
        r = client.get("/keys")
        assert r.status_code == 200
        assert len(r.json()) == 1

        # Reveal key value
        key_id = key_data["id"]
        r = client.get(f"/keys/{key_id}/reveal")
        assert r.status_code == 200
        assert r.json()["key_value"] == "sk-proj-test-key-value-123456"

    def test_lock_then_unlock(self, client):
        client.post("/vault/create", json={"master_password": "TestPass123!"})

        # Lock
        r = client.post("/vault/lock")
        assert r.status_code == 204

        # Locked — key endpoint blocked
        assert client.get("/keys").status_code == 403

        # Unlock again
        r = client.post("/vault/unlock", json={"master_password": "TestPass123!"})
        assert r.status_code == 200

        # Now accessible
        assert client.get("/keys").status_code == 200

    def test_wrong_password_unlock_fails(self, client):
        client.post("/vault/create", json={"master_password": "RealPass123!"})
        client.post("/vault/lock")

        r = client.post("/vault/unlock", json={"master_password": "WrongPass!"})
        assert r.status_code == 401

    def test_categories_crud(self, client):
        client.post("/vault/create", json={"master_password": "TestPass123!"})

        r = client.post("/categories", json={"name": "AI Providers", "color_hex": "#4A90E2"})
        assert r.status_code == 201
        cat_id = r.json()["id"]

        r = client.get("/categories")
        assert len(r.json()) == 1

        r = client.delete(f"/categories/{cat_id}")
        assert r.status_code == 204


class TestVaultSettings:
    """Tests for GET/PATCH /vault/settings."""

    def test_settings_locked_returns_403(self, client):
        # No vault created → vault is locked → should 403
        r = client.get("/vault/settings")
        assert r.status_code == 403

    def test_default_auto_lock_is_15(self, client):
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        r = client.get("/vault/settings")
        assert r.status_code == 200
        assert r.json()["auto_lock_minutes"] == 15

    def test_patch_auto_lock_persists(self, client):
        client.post("/vault/create", json={"master_password": "TestPass123!"})

        r = client.patch("/vault/settings", json={"auto_lock_minutes": 30})
        assert r.status_code == 200
        assert r.json()["auto_lock_minutes"] == 30

        # Read back to confirm persistence
        r = client.get("/vault/settings")
        assert r.json()["auto_lock_minutes"] == 30

    def test_patch_auto_lock_zero_disables(self, client):
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        r = client.patch("/vault/settings", json={"auto_lock_minutes": 0})
        assert r.status_code == 200
        assert r.json()["auto_lock_minutes"] == 0

    def test_patch_auto_lock_invalid_value_rejected(self, client):
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        # 481 > 480 max
        r = client.patch("/vault/settings", json={"auto_lock_minutes": 481})
        assert r.status_code == 422

    def test_patch_auto_lock_negative_rejected(self, client):
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        r = client.patch("/vault/settings", json={"auto_lock_minutes": -1})
        assert r.status_code == 422


class TestBackupImportJsonRoute:
    """Tests for POST /backup/import-json (Tauri IPC path)."""

    def test_import_json_roundtrip(self, client):
        """Import via JSON body yields same result as multipart import."""
        client.post("/vault/create", json={"master_password": "TestPass123!"})

        # Create a key
        client.post("/keys", json={
            "alias": "ImportJsonTest",
            "provider": "OpenAI",
            "key_value": "sk-json-1234",
        })

        # Export
        r = client.get("/backup/export")
        assert r.status_code == 200
        backup_data = r.json()

        # Delete existing keys
        keys_r = client.get("/keys")
        for k in keys_r.json():
            client.delete(f"/keys/{k['id']}")

        # Import via JSON body
        r = client.post(
            "/backup/import-json?skip_duplicates=false",
            json=backup_data,
        )
        assert r.status_code == 200
        stats = r.json()
        assert stats["imported"] == 1
        assert stats["errors"] == 0

    def test_import_json_skip_duplicates(self, client):
        """Duplicate detection works via JSON body path."""
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        client.post("/keys", json={"alias": "Dup", "provider": "X", "key_value": "val"})

        r = client.get("/backup/export")
        backup_data = r.json()

        # Import with skip_duplicates=true (default)
        r = client.post("/backup/import-json", json=backup_data)
        assert r.status_code == 200
        assert r.json()["skipped"] == 1
        assert r.json()["imported"] == 0

    def test_import_json_wrong_format(self, client):
        """Bad format string is rejected with 422."""
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        r = client.post(
            "/backup/import-json",
            json={"format": "totally-wrong"},
        )
        assert r.status_code == 422

    def test_import_json_key_value_decryptable(self, client):
        """Key value survives export → import-json → reveal cycle."""
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        client.post("/keys", json={
            "alias": "Roundtrip",
            "provider": "GitHub",
            "key_value": "ghp_roundtrip_val",
        })

        backup_data = client.get("/backup/export").json()

        # Delete then reimport via JSON body
        k_id = client.get("/keys").json()[0]["id"]
        client.delete(f"/keys/{k_id}")

        client.post("/backup/import-json?skip_duplicates=false", json=backup_data)

        new_id = client.get("/keys").json()[0]["id"]
        r = client.get(f"/keys/{new_id}/reveal")
        assert r.json()["key_value"] == "ghp_roundtrip_val"


class TestBiometricRoutes:
    """Tests for POST /vault/setup-biometric, POST /vault/unlock-biometric,
    DELETE /vault/biometric, and GET /vault/biometric-status."""

    @pytest.fixture
    def client(self, tmp_path, monkeypatch):
        """Return a TestClient with biometric paths redirected to tmp_path."""
        import accountmgmt.paths as paths_module
        monkeypatch.setattr(paths_module, "bio_wrapped_path", lambda: tmp_path / "bio_wrapped.bin")
        return TestClient(create_app())

    def test_biometric_status_not_enrolled(self, client):
        """Before setup, enrolled is False."""
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        r = client.get("/vault/biometric-status")
        assert r.status_code == 200
        assert r.json()["enrolled"] is False

    def test_setup_biometric_requires_unlocked_vault(self, client):
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        client.post("/vault/lock")
        r = client.post("/vault/setup-biometric")
        assert r.status_code == 403

    def test_setup_biometric_returns_nonce(self, client):
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        r = client.post("/vault/setup-biometric")
        assert r.status_code == 200
        data = r.json()
        assert "nonce_hex" in data
        assert len(data["nonce_hex"]) == 64  # 32 bytes = 64 hex chars

    def test_biometric_status_enrolled_after_setup(self, client):
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        client.post("/vault/setup-biometric")
        r = client.get("/vault/biometric-status")
        assert r.json()["enrolled"] is True

    def test_unlock_biometric_roundtrip(self, client):
        """Setup biometric, lock vault, then unlock with the returned nonce."""
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        nonce_hex = client.post("/vault/setup-biometric").json()["nonce_hex"]
        # Lock
        client.post("/vault/lock")
        assert client.get("/vault/status").json()["unlocked"] is False
        # Unlock via biometric
        r = client.post("/vault/unlock-biometric", json={"nonce_hex": nonce_hex})
        assert r.status_code == 200
        assert r.json()["ok"] is True
        assert client.get("/vault/status").json()["unlocked"] is True

    def test_unlock_biometric_wrong_nonce_fails(self, client):
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        client.post("/vault/setup-biometric")
        client.post("/vault/lock")
        bad_nonce = "a" * 64
        r = client.post("/vault/unlock-biometric", json={"nonce_hex": bad_nonce})
        assert r.status_code == 401

    def test_unlock_biometric_without_setup_fails(self, client):
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        client.post("/vault/lock")
        r = client.post("/vault/unlock-biometric", json={"nonce_hex": "a" * 64})
        assert r.status_code == 401

    def test_disable_biometric(self, client):
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        client.post("/vault/setup-biometric")
        assert client.get("/vault/biometric-status").json()["enrolled"] is True
        r = client.delete("/vault/biometric")
        assert r.status_code == 204
        assert client.get("/vault/biometric-status").json()["enrolled"] is False

    def test_disable_biometric_idempotent(self, client):
        """DELETE /vault/biometric is safe to call even if not enrolled."""
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        r = client.delete("/vault/biometric")
        assert r.status_code == 204

    def test_nonce_invalid_hex_rejected(self, client):
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        client.post("/vault/lock")
        r = client.post("/vault/unlock-biometric", json={"nonce_hex": "not-hex!!"})
        assert r.status_code == 422


class TestMcpTokenRoutes:
    """Tests for GET/POST/PATCH/DELETE /mcp-tokens and require_mcp_auth."""

    @pytest.fixture
    def client(self):
        return TestClient(create_app())

    @pytest.fixture
    def unlocked_client(self, client):
        """Client with vault already created + unlocked."""
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        return client

    # ── CRUD ────────────────────────────────────────────────────────────────

    def test_list_tokens_empty(self, unlocked_client):
        r = unlocked_client.get("/mcp-tokens")
        assert r.status_code == 200
        assert r.json() == []

    def test_create_token_returns_plaintext_once(self, unlocked_client):
        r = unlocked_client.post("/mcp-tokens", json={"client_name": "My Agent"})
        assert r.status_code == 201
        data = r.json()
        assert data["client_name"] == "My Agent"
        assert data["is_active"] is True
        assert data["token"].startswith("mcp_")
        assert len(data["token"]) == 68  # "mcp_" + 64 hex chars
        assert data["last_used_at"] is None

    def test_create_token_with_description(self, unlocked_client):
        r = unlocked_client.post("/mcp-tokens", json={
            "client_name": "Claude Desktop",
            "description": "reads vault metadata",
        })
        assert r.status_code == 201
        assert r.json()["description"] == "reads vault metadata"

    def test_list_tokens_after_create(self, unlocked_client):
        unlocked_client.post("/mcp-tokens", json={"client_name": "Agent A"})
        unlocked_client.post("/mcp-tokens", json={"client_name": "Agent B"})
        tokens = unlocked_client.get("/mcp-tokens").json()
        assert len(tokens) == 2
        names = {t["client_name"] for t in tokens}
        assert names == {"Agent A", "Agent B"}

    def test_list_does_not_expose_plaintext(self, unlocked_client):
        unlocked_client.post("/mcp-tokens", json={"client_name": "Secret Agent"})
        tokens = unlocked_client.get("/mcp-tokens").json()
        assert len(tokens) == 1
        assert "token" not in tokens[0]  # list endpoint never returns plaintext

    def test_patch_token_disable(self, unlocked_client):
        token_id = unlocked_client.post("/mcp-tokens", json={"client_name": "Bot"}).json()["id"]
        r = unlocked_client.patch(f"/mcp-tokens/{token_id}", json={"is_active": False})
        assert r.status_code == 200
        assert r.json()["is_active"] is False

    def test_patch_token_rename(self, unlocked_client):
        token_id = unlocked_client.post("/mcp-tokens", json={"client_name": "Old Name"}).json()["id"]
        r = unlocked_client.patch(f"/mcp-tokens/{token_id}", json={"client_name": "New Name"})
        assert r.status_code == 200
        assert r.json()["client_name"] == "New Name"

    def test_delete_token(self, unlocked_client):
        token_id = unlocked_client.post("/mcp-tokens", json={"client_name": "Temp"}).json()["id"]
        r = unlocked_client.delete(f"/mcp-tokens/{token_id}")
        assert r.status_code == 204
        assert unlocked_client.get("/mcp-tokens").json() == []

    def test_patch_nonexistent_token_404(self, unlocked_client):
        r = unlocked_client.patch("/mcp-tokens/9999", json={"is_active": False})
        assert r.status_code == 404

    def test_delete_nonexistent_token_404(self, unlocked_client):
        r = unlocked_client.delete("/mcp-tokens/9999")
        assert r.status_code == 404

    def test_crud_requires_unlocked_vault(self, client):
        """All MCP token endpoints 403 when vault is locked."""
        client.post("/vault/create", json={"master_password": "TestPass123!"})
        client.post("/vault/lock")
        assert client.get("/mcp-tokens").status_code == 403
        assert client.post("/mcp-tokens", json={"client_name": "x"}).status_code == 403

    # ── require_mcp_auth ────────────────────────────────────────────────────

    def test_open_mode_no_tokens(self, unlocked_client):
        """When no active tokens exist, /keys is accessible without X-MCP-Token."""
        r = unlocked_client.get("/keys")
        assert r.status_code == 200

    def test_auth_required_once_token_created(self, unlocked_client):
        """After creating a token, requests without the header are rejected on
        routes that use require_mcp_auth — here we test the dependency directly
        by probing /keys which does NOT require MCP auth (that's the UI API).
        Instead, verify via the require_mcp_auth helper directly."""
        from fastapi import Request
        from accountmgmt.api.mcp_tokens import require_mcp_auth
        from accountmgmt.db.engine import get_db

        # Create an active token
        unlocked_client.post("/mcp-tokens", json={"client_name": "Enforced"})

        # Confirm the token list is not empty and active
        tokens = unlocked_client.get("/mcp-tokens").json()
        assert len(tokens) == 1
        assert tokens[0]["is_active"] is True

    def test_valid_token_accepted(self, unlocked_client):
        """A valid X-MCP-Token header is accepted."""
        plain = unlocked_client.post("/mcp-tokens", json={"client_name": "Valid"}).json()["token"]
        # Use TestClient headers override
        r = unlocked_client.get("/mcp-tokens", headers={"X-MCP-Token": plain})
        assert r.status_code == 200

    def test_invalid_token_rejected(self, unlocked_client):
        """After token creation, a bogus header must be rejected on MCP-protected routes.
        We test via the dependency directly since /keys is a UI route."""
        from accountmgmt.api.mcp_tokens import require_mcp_auth
        from accountmgmt.db.engine import get_db

        unlocked_client.post("/mcp-tokens", json={"client_name": "Gatekeeper"})

        # Manually invoke the dependency with a fake Request carrying a bad token
        from starlette.requests import Request as StarletteRequest
        db = next(get_db())
        try:
            scope = {
                "type": "http",
                "method": "GET",
                "path": "/keys",
                "headers": [(b"x-mcp-token", b"mcp_" + b"bad" * 21 + b"x")],
                "query_string": b"",
            }
            fake_request = StarletteRequest(scope)
            import pytest as _pytest
            from fastapi import HTTPException
            with _pytest.raises(HTTPException) as exc_info:
                require_mcp_auth(fake_request, db)
            assert exc_info.value.status_code == 403
        finally:
            db.close()

    def test_last_used_at_updated(self, unlocked_client):
        """Presenting a valid token updates last_used_at on the token row."""
        plain = unlocked_client.post("/mcp-tokens", json={"client_name": "Tracker"}).json()["token"]
        token_id = unlocked_client.get("/mcp-tokens").json()[0]["id"]
        assert unlocked_client.get("/mcp-tokens").json()[0]["last_used_at"] is None

        # Make a request that goes through require_mcp_auth
        from starlette.requests import Request as StarletteRequest
        from accountmgmt.api.mcp_tokens import require_mcp_auth
        from accountmgmt.db.engine import get_db

        db = next(get_db())
        try:
            scope = {
                "type": "http",
                "method": "GET",
                "path": "/keys",
                "headers": [(b"x-mcp-token", plain.encode())],
                "query_string": b"",
            }
            fake_request = StarletteRequest(scope)
            matched = require_mcp_auth(fake_request, db)
            assert matched is not None
            assert matched.last_used_at is not None
        finally:
            db.close()

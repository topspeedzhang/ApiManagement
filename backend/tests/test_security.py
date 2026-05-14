"""
Security regression tests.

Covers:
- SSRF protection in custom health-check URLs
- Backup import: rollback isolation (failed entry does NOT roll back others)
- Backup import: size limit
- Backup format: category_id roundtrip
- Backup format: malformed entry counted as error, not crash
"""

from __future__ import annotations

import pytest
from accountmgmt.crypto.kdf import Argon2Params
from accountmgmt.crypto.vault_header import create_vault
from accountmgmt.db.engine import close_db, init_db
from accountmgmt.health.checker import validate_custom_url
from accountmgmt.services.backup_service import export_vault, import_backup
from accountmgmt.services.key_service import create_key, list_keys

TEST_PARAMS = Argon2Params(memory_kib=8192, iterations=1, parallelism=1)


@pytest.fixture
def vault_session(tmp_path):
    _, mk = create_vault("pw", params=TEST_PARAMS)
    init_db(mk, db_path=tmp_path / "vault.db")
    from accountmgmt.db.engine import _SessionLocal
    session = _SessionLocal()
    yield mk, session
    session.close()
    close_db()


# ---------------------------------------------------------------------------
# SSRF: validate_custom_url
# ---------------------------------------------------------------------------

class TestSSRFProtection:
    def test_valid_https_public_url(self):
        # Should not raise
        result = validate_custom_url("https://api.example.com/v1/check")
        assert result == "https://api.example.com/v1/check"

    def test_http_rejected(self):
        with pytest.raises(ValueError, match="https://"):
            validate_custom_url("http://api.example.com/v1/check")

    def test_file_scheme_rejected(self):
        with pytest.raises(ValueError, match="https://"):
            validate_custom_url("file:///etc/passwd")

    def test_ftp_scheme_rejected(self):
        with pytest.raises(ValueError, match="https://"):
            validate_custom_url("ftp://example.com/file")

    def test_loopback_ip_rejected(self):
        with pytest.raises(ValueError, match="private"):
            validate_custom_url("https://127.0.0.1/admin")

    def test_private_10_rejected(self):
        with pytest.raises(ValueError, match="private"):
            validate_custom_url("https://10.0.0.1/metadata")

    def test_private_192_168_rejected(self):
        with pytest.raises(ValueError, match="private"):
            validate_custom_url("https://192.168.1.1/api")

    def test_private_172_16_rejected(self):
        with pytest.raises(ValueError, match="private"):
            validate_custom_url("https://172.16.0.1/api")

    def test_link_local_aws_metadata_rejected(self):
        with pytest.raises(ValueError, match="private"):
            validate_custom_url("https://169.254.169.254/latest/meta-data/")

    def test_missing_scheme_rejected(self):
        with pytest.raises(ValueError, match="https://"):
            validate_custom_url("example.com/api")

    def test_no_hostname_rejected(self):
        with pytest.raises(ValueError, match="hostname"):
            validate_custom_url("https:///path")


# ---------------------------------------------------------------------------
# Backup: per-entry rollback isolation
# ---------------------------------------------------------------------------

class TestBackupRollbackIsolation:
    def test_failed_entry_does_not_roll_back_successful_entries(self, vault_session):
        """A malformed backup entry must not roll back already-imported entries."""
        mk, db = vault_session
        create_key(db, mk, alias="GoodKey", provider="OpenAI", key_value="sk-good")
        backup = export_vault(db, mk, "v1")

        # Corrupt one entry so it will fail during import
        bad_entry = {
            "alias": "BadKey",
            "provider": "X",
            # key_value_enc_b64 that cannot be base64-decoded
            "key_value_enc_b64": "!!!not-valid-base64!!!",
            "tags": [],
            "custom_fields": [],
        }
        backup["keys"].append(bad_entry)
        backup["total_keys"] = 2

        # Delete existing and reimport
        from accountmgmt.models.api_key import ApiKey
        db.query(ApiKey).delete()
        db.commit()

        stats = import_backup(db, mk, backup, skip_duplicates=False)

        # GoodKey should be imported despite BadKey failing
        assert stats["imported"] == 1
        assert stats["errors"] == 1

        keys = list_keys(db)
        aliases = {k.alias for k in keys}
        assert "GoodKey" in aliases
        assert "BadKey" not in aliases

    def test_multiple_failures_do_not_affect_successes(self, vault_session):
        mk, db = vault_session

        # Two valid keys, two bad entries interspersed
        create_key(db, mk, alias="Key1", provider="P", key_value="v1")
        create_key(db, mk, alias="Key2", provider="P", key_value="v2")
        backup = export_vault(db, mk, "v1")

        bad = {"alias": "Bad", "provider": "P", "key_value_enc_b64": "!!!"}
        backup["keys"].insert(1, bad)    # between key1 and key2
        backup["keys"].append(bad)       # after key2
        backup["total_keys"] = 4

        from accountmgmt.models.api_key import ApiKey
        db.query(ApiKey).delete()
        db.commit()

        stats = import_backup(db, mk, backup, skip_duplicates=False)
        assert stats["imported"] == 2
        assert stats["errors"] == 2


# ---------------------------------------------------------------------------
# Backup: size limit
# ---------------------------------------------------------------------------

class TestBackupSizeLimit:
    def test_import_rejects_over_5000_keys(self, vault_session):
        mk, db = vault_session
        backup = {
            "format": "accountmgmt-backup-v1",
            "keys": [{"alias": f"k{i}", "provider": "X"} for i in range(5001)],
        }
        with pytest.raises(ValueError, match="too large"):
            import_backup(db, mk, backup)

    def test_import_accepts_exactly_5000_keys(self, vault_session):
        """5000 entries is allowed (they'll all fail for missing enc data, but no size error)."""
        mk, db = vault_session
        backup = {
            "format": "accountmgmt-backup-v1",
            "keys": [{"alias": f"k{i}", "provider": "X", "tags": [], "custom_fields": []}
                     for i in range(5000)],
        }
        # Should not raise ValueError("too large") — will import them all (with no key values)
        stats = import_backup(db, mk, backup, skip_duplicates=False)
        assert stats["imported"] == 5000
        assert stats["errors"] == 0


# ---------------------------------------------------------------------------
# Backup: category_id roundtrip
# ---------------------------------------------------------------------------

class TestBackupCategoryRoundtrip:
    def test_category_id_preserved_in_export(self, vault_session):
        mk, db = vault_session
        from accountmgmt.models.api_key import ApiKey
        from accountmgmt.models.category import Category

        # Create a real category first so the FK constraint is satisfied
        cat = Category(name="Test Category")
        db.add(cat)
        db.flush()

        create_key(db, mk, alias="CatKey", provider="X", key_value="v")
        key = db.query(ApiKey).first()
        key.category_id = cat.id
        db.commit()

        backup = export_vault(db, mk, "v1")
        assert backup["keys"][0]["category_id"] == cat.id

    def test_category_id_restored_on_import(self, vault_session):
        mk, db = vault_session
        from accountmgmt.models.api_key import ApiKey
        from accountmgmt.models.category import Category

        # Create a real category first so the FK constraint is satisfied
        cat = Category(name="Import Category")
        db.add(cat)
        db.flush()

        create_key(db, mk, alias="CatKey", provider="X", key_value="v")
        key = db.query(ApiKey).first()
        key.category_id = cat.id
        db.commit()

        backup = export_vault(db, mk, "v1")
        cat_id = cat.id

        db.query(ApiKey).delete()
        db.commit()

        import_backup(db, mk, backup, skip_duplicates=False)
        restored = db.query(ApiKey).first()
        assert restored.category_id == cat_id

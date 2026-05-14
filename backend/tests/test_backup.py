"""Tests for backup export/import service."""

from __future__ import annotations

import pytest
from accountmgmt.crypto.kdf import Argon2Params
from accountmgmt.crypto.vault_header import create_vault
from accountmgmt.db.engine import close_db, init_db
from accountmgmt.services.backup_service import export_vault, import_backup
from accountmgmt.services.key_service import create_key, reveal_key_value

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


class TestBackupExport:
    def test_export_format_fields(self, vault_session):
        mk, db = vault_session
        create_key(db, mk, alias="OpenAI", provider="OpenAI", key_value="sk-test-1234")
        backup = export_vault(db, mk, "test-vault-id")

        assert backup["format"] == "accountmgmt-backup-v1"
        assert backup["vault_id"] == "test-vault-id"
        assert backup["total_keys"] == 1
        assert len(backup["keys"]) == 1

    def test_export_encrypted_values_not_plaintext(self, vault_session):
        mk, db = vault_session
        secret = "sk-super-secret-key"
        create_key(db, mk, alias="Test", provider="Test", key_value=secret)
        backup = export_vault(db, mk, "v1")

        # Key value must be re-encrypted (not stored in plain)
        k = backup["keys"][0]
        assert k["key_value_enc_b64"] is not None
        assert secret.encode() not in __import__("base64").b64decode(k["key_value_enc_b64"])

    def test_export_inactive_excluded_by_default(self, vault_session):
        mk, db = vault_session
        create_key(db, mk, alias="Active", provider="X", key_value="k1")
        active = create_key(db, mk, alias="Inactive", provider="X", key_value="k2")
        from accountmgmt.services.key_service import update_key
        update_key(db, mk, active.id, is_active=False)

        backup = export_vault(db, mk, "v1", include_inactive=False)
        aliases = [k["alias"] for k in backup["keys"]]
        assert "Active" in aliases
        assert "Inactive" not in aliases

    def test_export_include_inactive(self, vault_session):
        mk, db = vault_session
        key = create_key(db, mk, alias="Inactive", provider="X")
        from accountmgmt.services.key_service import update_key
        update_key(db, mk, key.id, is_active=False)

        backup = export_vault(db, mk, "v1", include_inactive=True)
        assert any(k["alias"] == "Inactive" for k in backup["keys"])

    def test_export_tags_preserved(self, vault_session):
        mk, db = vault_session
        create_key(db, mk, alias="T", provider="T", tags=["agent-a", "project-b"])
        backup = export_vault(db, mk, "v1")
        assert set(backup["keys"][0]["tags"]) == {"agent-a", "project-b"}


class TestBackupImport:
    def test_roundtrip_same_vault(self, vault_session):
        mk, db = vault_session
        create_key(db, mk, alias="RoundTrip", provider="OpenAI", key_value="sk-rt-abc")

        backup = export_vault(db, mk, "v1")

        # Import into the same vault with skip_duplicates=False to force re-import
        stats = import_backup(db, mk, backup, skip_duplicates=False)
        assert stats["imported"] == 1
        assert stats["errors"] == 0

    def test_roundtrip_key_value_accessible(self, vault_session):
        mk, db = vault_session
        create_key(db, mk, alias="Check", provider="GitHub", key_value="ghp_test123")

        backup = export_vault(db, mk, "v1")

        # Clear DB and re-import
        from accountmgmt.models.api_key import ApiKey
        db.query(ApiKey).delete()
        db.commit()

        import_backup(db, mk, backup, skip_duplicates=False)

        from accountmgmt.services.key_service import list_keys
        keys = list_keys(db)
        imported = next(k for k in keys if k.alias == "Check")
        revealed = reveal_key_value(db, mk, imported.id)
        assert revealed == "ghp_test123"

    def test_skip_duplicates(self, vault_session):
        mk, db = vault_session
        create_key(db, mk, alias="Dup", provider="OpenAI", key_value="sk-original")
        backup = export_vault(db, mk, "v1")

        stats = import_backup(db, mk, backup, skip_duplicates=True)
        assert stats["skipped"] == 1
        assert stats["imported"] == 0

    def test_import_tags(self, vault_session):
        mk, db = vault_session
        create_key(db, mk, alias="Tagged", provider="X", tags=["t1", "t2"])
        backup = export_vault(db, mk, "v1")

        # Delete + reimport
        from accountmgmt.models.api_key import ApiKey
        db.query(ApiKey).delete()
        db.commit()

        import_backup(db, mk, backup, skip_duplicates=False)

        from accountmgmt.services.key_service import list_keys
        keys = list_keys(db)
        imported = next(k for k in keys if k.alias == "Tagged")
        assert {t.tag for t in imported.agent_tags} == {"t1", "t2"}

    def test_wrong_format_raises(self, vault_session):
        mk, db = vault_session
        with pytest.raises(ValueError, match="Unknown backup format"):
            import_backup(db, mk, {"format": "something-else"})


class TestCsvImport:
    """Tests for import_csv()."""

    def test_basic_import(self, vault_session):
        mk, db = vault_session
        from accountmgmt.services.backup_service import import_csv
        csv = "alias,provider\nMy Key,OpenAI\n"
        stats = import_csv(db, mk, csv)
        assert stats == {"imported": 1, "skipped": 0, "errors": 0}

    def test_import_with_all_columns(self, vault_session):
        mk, db = vault_session
        from accountmgmt.services.backup_service import import_csv
        from accountmgmt.services.key_service import reveal_key_value
        csv = "alias,provider,key_value,notes,tags,expires_on\nGPT Key,OpenAI,sk-abc123,My notes,prod;ml,2027-01-01\n"
        stats = import_csv(db, mk, csv)
        assert stats["imported"] == 1
        from accountmgmt.db.engine import _SessionLocal
        from accountmgmt.models.api_key import ApiKey
        key = db.query(ApiKey).filter(ApiKey.alias == "GPT Key").first()
        assert key is not None
        assert key.provider == "OpenAI"
        assert key.expires_on.isoformat() == "2027-01-01"
        # Tags
        tags = {t.tag for t in key.agent_tags}
        assert tags == {"prod", "ml"}
        # Key value
        val = reveal_key_value(db, mk, key.id)
        assert val == "sk-abc123"

    def test_skip_duplicates(self, vault_session):
        mk, db = vault_session
        from accountmgmt.services.backup_service import import_csv
        csv = "alias,provider\nDup Key,GitHub\n"
        import_csv(db, mk, csv)
        stats = import_csv(db, mk, csv)
        assert stats == {"imported": 0, "skipped": 1, "errors": 0}

    def test_no_skip_duplicates(self, vault_session):
        mk, db = vault_session
        from accountmgmt.services.backup_service import import_csv
        csv = "alias,provider\nDup2,GitHub\n"
        import_csv(db, mk, csv)
        stats = import_csv(db, mk, csv, skip_duplicates=False)
        assert stats["imported"] == 1

    def test_missing_alias_counts_as_error(self, vault_session):
        mk, db = vault_session
        from accountmgmt.services.backup_service import import_csv
        csv = "alias,provider\n,OpenAI\nGood Key,Anthropic\n"
        stats = import_csv(db, mk, csv)
        assert stats["imported"] == 1
        assert stats["errors"] == 1

    def test_case_insensitive_headers(self, vault_session):
        mk, db = vault_session
        from accountmgmt.services.backup_service import import_csv
        csv = "ALIAS,PROVIDER,KEY_VALUE\nCaps Key,GitHub,ghp_test\n"
        stats = import_csv(db, mk, csv)
        assert stats["imported"] == 1

    def test_empty_csv_raises(self, vault_session):
        mk, db = vault_session
        from accountmgmt.services.backup_service import import_csv
        with pytest.raises(ValueError, match="empty"):
            import_csv(db, mk, "")

    def test_too_many_rows_raises(self, vault_session):
        mk, db = vault_session
        from accountmgmt.services.backup_service import import_csv
        rows = "alias,provider\n" + "k,p\n" * 5001
        with pytest.raises(ValueError, match="too large"):
            import_csv(db, mk, rows)

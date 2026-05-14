"""Tests for database layer: init, CRUD, encryption roundtrip."""
from __future__ import annotations

import os
import pytest
from pathlib import Path
from sqlalchemy.orm import Session

from accountmgmt.crypto.master_key import MasterKey
from accountmgmt.crypto.vault_header import create_vault
from accountmgmt.crypto.kdf import Argon2Params
from accountmgmt.db.engine import init_db, close_db, get_engine
from accountmgmt.services.key_service import create_key, get_key, reveal_key_value, delete_key

TEST_PARAMS = Argon2Params(memory_kib=8192, iterations=1, parallelism=1)


@pytest.fixture
def master_key(tmp_path):
    """Provide a MasterKey and initialize an in-memory-ish DB for each test."""
    _, mk = create_vault("pw", params=TEST_PARAMS)
    db_path = tmp_path / "test_vault.db"
    init_db(mk, db_path=db_path)
    yield mk
    close_db()


@pytest.fixture
def db_session(master_key):
    from accountmgmt.db.engine import _SessionLocal
    session = _SessionLocal()
    yield session
    session.close()


class TestDbInit:
    def test_engine_exists_after_init(self, master_key):
        engine = get_engine()
        assert engine is not None

    def test_tables_created(self, master_key):
        from accountmgmt.models.base import Base
        engine = get_engine()
        table_names = set(engine.dialect.get_table_names(engine.connect()))
        # All 7 tables must exist
        expected = {"api_keys", "categories", "field_definitions", "agent_tags",
                    "mcp_tokens", "audit_logs", "vault_metadata"}
        assert expected.issubset(table_names)

    def test_wrong_key_cannot_open_db(self, tmp_path):
        """A different master key must NOT be able to open an existing DB."""
        from accountmgmt.crypto.master_key import generate_master_key
        _, mk1 = create_vault("pw1", params=TEST_PARAMS)
        db_path = tmp_path / "vault_wrong.db"
        init_db(mk1, db_path=db_path)
        close_db()

        mk2 = generate_master_key()  # totally different key
        with pytest.raises(Exception):
            init_db(mk2, db_path=db_path)
            # Force a DB operation that will fail
            engine = get_engine()
            with engine.connect() as conn:
                conn.execute("SELECT 1")
        close_db()


class TestKeyCrud:
    def test_create_and_retrieve(self, master_key, db_session):
        key = create_key(
            db_session, master_key,
            alias="OpenAI Main", provider="OpenAI",
            key_value="sk-proj-abc123xyz456",
            tags=["my-agent", "prod"],
        )
        assert key.id is not None
        assert key.key_prefix == "sk-proj-"
        assert key.key_suffix == "z456"
        # key_value_enc must be set and NOT equal to plaintext
        assert key.key_value_enc is not None
        assert b"sk-proj-abc123xyz456" not in key.key_value_enc

    def test_reveal_decrypts_correctly(self, master_key, db_session):
        key = create_key(
            db_session, master_key,
            alias="Anthropic Key", provider="Anthropic",
            key_value="sk-ant-super-secret",
        )
        revealed = reveal_key_value(db_session, master_key, key.id)
        assert revealed == "sk-ant-super-secret"

    def test_wrong_master_key_cannot_reveal(self, master_key, db_session):
        from accountmgmt.crypto.master_key import generate_master_key
        key = create_key(
            db_session, master_key,
            alias="Test", provider="Test",
            key_value="secret-value",
        )
        wrong_mk = generate_master_key()
        with pytest.raises(Exception):
            reveal_key_value(db_session, wrong_mk, key.id)

    def test_delete_key(self, master_key, db_session):
        key = create_key(
            db_session, master_key,
            alias="To Delete", provider="X",
        )
        key_id = key.id
        assert delete_key(db_session, key_id) is True
        assert get_key(db_session, key_id) is None

    def test_tags_stored(self, master_key, db_session):
        key = create_key(
            db_session, master_key,
            alias="Tagged Key", provider="GitHub",
            key_value="ghp_example123",
            tags=["hermes-agent", "ci-pipeline"],
        )
        fetched = get_key(db_session, key.id)
        assert fetched is not None
        tag_vals = {t.tag for t in fetched.agent_tags}
        assert tag_vals == {"hermes-agent", "ci-pipeline"}

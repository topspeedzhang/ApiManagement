"""
SQLCipher-backed SQLAlchemy engine and session factory.

The engine is NOT created at import time — it is created lazily once the vault
is unlocked and the Master Key is available. Callers must call `init_db()`
before using `get_db()` or `get_engine()`.

Key derivation path:
  Master Key  →  HKDF-SHA256(info=INFO_SQLCIPHER_KEY)  →  32-byte SQLCipher DEK
  PRAGMA key = "x'<hex(dek)>'";

SQLCipher 4 defaults: AES-256-CBC, PBKDF2-HMAC-SHA512, 256000 iterations,
64-byte page size hmac. We keep those defaults and only supply the key.
"""

from __future__ import annotations

import binascii
import threading
from pathlib import Path
from typing import Generator

import sqlalchemy
from sqlalchemy import create_engine, event, text
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import Session, sessionmaker

from accountmgmt.crypto.master_key import INFO_SQLCIPHER_KEY, MasterKey, derive_dek
from accountmgmt.models.base import Base
from accountmgmt.models.vault_metadata import VaultMetadata
from accountmgmt.paths import vault_db_path

# Module-level engine / session factory (created once per vault unlock session)
_engine: sqlalchemy.engine.Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None
_lock = threading.Lock()


def _make_sqlcipher_key(master_key: MasterKey) -> str:
    """Return the SQLCipher PRAGMA key value (quoted hex literal).

    SQLCipher raw-key syntax: PRAGMA key = "x'<64 hex chars>'"
    The double quotes are required; single-quoted x'...' is a syntax error.
    """
    dek = derive_dek(master_key, INFO_SQLCIPHER_KEY, length=32)
    hex_key = binascii.hexlify(dek).decode("ascii")
    return f"\"x'{hex_key}'\""


def init_db(master_key: MasterKey, db_path: Path | None = None) -> None:
    """
    Initialize the SQLCipher engine and create all tables (idempotent).

    Must be called after vault unlock, before any DB operations.
    Thread-safe: can be called from multiple threads but only the first call
    creates the engine; subsequent calls are no-ops if already initialized.
    """
    global _engine, _SessionLocal

    with _lock:
        if _engine is not None:
            return  # already initialized

        path = db_path or vault_db_path()
        path.parent.mkdir(parents=True, exist_ok=True)

        pragma_key = _make_sqlcipher_key(master_key)

        # Use sqlcipher3 via pysqlite creator override
        def _creator():
            import sqlcipher3  # type: ignore[import-untyped]
            # check_same_thread=False is safe with NullPool (one connection per
            # session, never shared). It prevents spurious "object created in
            # a different thread" errors when FastAPI's dependency cleanup runs
            # in anyio's thread-pool teardown context.
            conn = sqlcipher3.connect(str(path), check_same_thread=False)
            conn.execute(f"PRAGMA key = {pragma_key}")
            # Verify the key works — sqlcipher returns 0 rows on success
            conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
            # Enable FK enforcement (SQLite disables it by default)
            conn.execute("PRAGMA foreign_keys = ON")
            return conn

        # NullPool: open a fresh connection per checkout, close on return.
        # Avoids pool state issues with SQLCipher PRAGMA key requirements.
        engine = create_engine(
            "sqlite+pysqlite://",
            creator=_creator,
            poolclass=NullPool,
        )

        # Create all tables (DDL is idempotent thanks to create_all checkfirst)
        Base.metadata.create_all(engine)

        # Run lightweight column migrations for schema changes
        _migrate_schema(engine)

        # Seed vault_metadata defaults if missing
        with Session(engine) as session:
            _seed_defaults(session)

        _engine = engine
        _SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def _migrate_schema(engine) -> None:  # type: ignore[type-arg]
    """Apply lightweight ADD COLUMN migrations for new schema versions.
    Each migration is idempotent — checks if the column already exists first.
    """
    from sqlalchemy import text
    with engine.connect() as conn:
        # v1.1: add field_type to field_definitions
        cols = [row[1] for row in conn.execute(text("PRAGMA table_info(field_definitions)")).fetchall()]
        if "field_type" not in cols:
            conn.execute(text("ALTER TABLE field_definitions ADD COLUMN field_type VARCHAR(20) NOT NULL DEFAULT 'text'"))
            conn.commit()


def _seed_defaults(session: Session) -> None:
    """Insert default vault metadata rows if they don't exist yet."""
    defaults = {
        "schema_version": "1",
        "health_check_interval_minutes": "60",
        "clipboard_clear_seconds": "30",
        "auto_lock_minutes": "15",
    }
    for key, value in defaults.items():
        exists = session.get(VaultMetadata, key)
        if exists is None:
            session.add(VaultMetadata(key=key, value=value))
    session.commit()


def get_engine() -> sqlalchemy.engine.Engine:
    """Return the active engine; raises RuntimeError if vault not unlocked."""
    if _engine is None:
        raise RuntimeError("Vault not unlocked — call init_db() first")
    return _engine


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency: yield a SQLAlchemy session, then close it.

    Usage:
        @router.get("/keys")
        def list_keys(db: Session = Depends(get_db)): ...
    """
    if _SessionLocal is None:
        raise RuntimeError("Vault not unlocked — call init_db() first")

    db = _SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def close_db() -> None:
    """Dispose the engine and clear module state (called on vault lock)."""
    global _engine, _SessionLocal
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine = None
        _SessionLocal = None

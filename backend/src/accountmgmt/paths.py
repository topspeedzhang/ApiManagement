"""
Application data paths.

All persistent files live under ~/Library/Application Support/AccountManagement/
on macOS. Test runs may override via ACCOUNTMGMT_DATA_DIR env var.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path


APP_NAME = "AccountManagement"


def data_dir() -> Path:
    """Return the application data directory, creating it if missing."""
    override = os.environ.get("ACCOUNTMGMT_DATA_DIR")
    if override:
        path = Path(override).expanduser()
    else:
        path = Path.home() / "Library" / "Application Support" / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    _ensure_dir_perms(path)
    return path


def vault_db_path() -> Path:
    return data_dir() / "vault.db"


def vault_header_path() -> Path:
    return data_dir() / "vault.header.json"


def runtime_json_path() -> Path:
    return data_dir() / "runtime.json"


def runtime_socket_path() -> Path:
    return data_dir() / "runtime.sock"


def lock_file_path() -> Path:
    return data_dir() / ".lock"


def bio_wrapped_path() -> Path:
    """Path to the biometric-nonce-wrapped Master Key envelope."""
    return data_dir() / "bio_wrapped.bin"


def backups_dir() -> Path:
    path = data_dir() / "backups"
    path.mkdir(parents=True, exist_ok=True)
    _ensure_dir_perms(path, mode=0o700)
    return path


def logs_dir() -> Path:
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    _ensure_dir_perms(path, mode=0o700)
    return path


def _ensure_dir_perms(path: Path, mode: int = 0o700) -> None:
    """Ensure the directory has restrictive permissions."""
    try:
        path.chmod(mode)
    except OSError:
        # On non-POSIX or read-only filesystems, ignore.
        pass


def ensure_file_perms(path: Path, mode: int = 0o600) -> None:
    """Ensure a file has the expected restrictive permissions."""
    if not path.exists():
        return
    current = stat.S_IMODE(path.stat().st_mode)
    if current != mode:
        path.chmod(mode)

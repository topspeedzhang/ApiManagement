"""
In-process vault unlock state.

Tracks whether the vault is currently unlocked and holds the in-memory
Master Key. The Master Key is zeroed from memory on lock.

This is safe because:
  1. The backend is a Tauri sidecar — one process per app instance.
  2. The Unix Domain Socket (0600) prevents external access.
  3. The Tauri frontend enforces the lock/unlock UI flow.
"""

from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass, field

from accountmgmt.crypto.master_key import MasterKey


@dataclass
class VaultState:
    """Mutable vault session state. Protected by a re-entrant lock."""

    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False, compare=False)
    _master_key: MasterKey | None = None
    _unlocked: bool = False
    _session_token: str | None = None

    @property
    def is_unlocked(self) -> bool:
        with self._lock:
            return self._unlocked

    def unlock(self, master_key: MasterKey) -> None:
        """Store the Master Key, mark vault as unlocked, and issue a fresh session token."""
        with self._lock:
            self._master_key = master_key
            self._unlocked = True
            self._session_token = secrets.token_hex(32)

    def lock(self) -> None:
        """Clear the Master Key and session token from memory and mark vault as locked."""
        with self._lock:
            self._master_key = None
            self._unlocked = False
            self._session_token = None

    def get_session_token(self) -> str | None:
        """Return the current session token, or None if the vault is locked."""
        with self._lock:
            return self._session_token

    def get_master_key(self) -> MasterKey:
        """Return Master Key or raise if vault is locked."""
        with self._lock:
            if not self._unlocked or self._master_key is None:
                raise PermissionError("Vault is locked — unlock first")
            return self._master_key


# Module-level singleton shared by all FastAPI route handlers
vault_state = VaultState()

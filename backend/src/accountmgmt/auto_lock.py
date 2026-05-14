"""
Idle auto-lock middleware.

Tracks the last API activity timestamp. A background task (started when vault
is unlocked) checks every 60 s and calls vault_state.lock() + close_db() if
the vault has been idle for longer than the configured timeout.

Default timeout: 15 minutes (configurable via vault_metadata key
"auto_lock_minutes", value "0" = disabled).

Design: the background task reads `_configured_idle_minutes` on every iteration,
so calling `restart_auto_lock_task(n)` only updates that variable — no asyncio
task restart is needed, and the function is safe to call from sync thread-pool
handlers (no `asyncio.create_task` in a non-async context).
"""

from __future__ import annotations

import asyncio
import time

DEFAULT_IDLE_MINUTES = 15

# Module-level last-activity timestamp (seconds since epoch, monotonic)
_last_activity: float = time.monotonic()

# Current configured timeout — the checker reads this each iteration.
# 0 = disabled.
_configured_idle_minutes: int = DEFAULT_IDLE_MINUTES

_lock_task: asyncio.Task | None = None


def record_activity() -> None:
    """Call this on every authenticated request."""
    global _last_activity
    _last_activity = time.monotonic()


def idle_seconds() -> float:
    return time.monotonic() - _last_activity


def start_auto_lock_task(idle_minutes: int = DEFAULT_IDLE_MINUTES) -> None:
    """
    Start the background auto-lock checker.
    Must be called from an async context (e.g. FastAPI lifespan startup).
    """
    global _lock_task, _configured_idle_minutes

    _configured_idle_minutes = idle_minutes

    if _lock_task is not None and not _lock_task.done():
        _lock_task.cancel()

    if idle_minutes <= 0:
        _lock_task = None
        return

    async def _checker() -> None:
        while True:
            await asyncio.sleep(60)
            minutes = _configured_idle_minutes
            if minutes <= 0:
                continue  # dynamically disabled — keep task alive in case re-enabled
            from accountmgmt.vault_state import vault_state
            from accountmgmt.db.engine import close_db

            if vault_state.is_unlocked and idle_seconds() > minutes * 60:
                vault_state.lock()
                close_db()
                # Reset activity so successive checks don't keep firing
                record_activity()

    _lock_task = asyncio.create_task(_checker())


def stop_auto_lock_task() -> None:
    global _lock_task
    if _lock_task is not None:
        _lock_task.cancel()
        _lock_task = None


def restart_auto_lock_task(idle_minutes: int) -> None:
    """
    Reconfigure the auto-lock timeout at runtime.

    Called when the user changes the setting in the UI.
    Safe to call from sync FastAPI route handlers (no asyncio involvement —
    the running checker picks up `_configured_idle_minutes` on its next wake).
    If `idle_minutes` is 0 the next checker iteration simply skips the lock check.
    """
    global _configured_idle_minutes
    _configured_idle_minutes = idle_minutes

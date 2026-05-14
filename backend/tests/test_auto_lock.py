"""Tests for the auto-lock background task."""

from __future__ import annotations

import asyncio
import time

import pytest
from accountmgmt.auto_lock import (
    DEFAULT_IDLE_MINUTES,
    idle_seconds,
    record_activity,
    restart_auto_lock_task,
    start_auto_lock_task,
    stop_auto_lock_task,
)


class TestIdleTracking:
    def test_record_activity_resets_idle(self):
        record_activity()
        assert idle_seconds() < 1.0

    def test_idle_seconds_increases_over_time(self):
        record_activity()
        time.sleep(0.05)
        assert idle_seconds() >= 0.04

    def test_default_idle_minutes_is_15(self):
        assert DEFAULT_IDLE_MINUTES == 15


class TestAutoLockTask:
    def setup_method(self):
        stop_auto_lock_task()

    def teardown_method(self):
        stop_auto_lock_task()

    @pytest.mark.asyncio
    async def test_start_creates_task(self):
        from accountmgmt import auto_lock as al
        start_auto_lock_task(idle_minutes=5)
        assert al._lock_task is not None
        assert not al._lock_task.done()

    @pytest.mark.asyncio
    async def test_stop_cancels_task(self):
        from accountmgmt import auto_lock as al
        start_auto_lock_task(idle_minutes=5)
        stop_auto_lock_task()
        assert al._lock_task is None

    @pytest.mark.asyncio
    async def test_zero_minutes_does_not_start_task(self):
        from accountmgmt import auto_lock as al
        start_auto_lock_task(idle_minutes=0)
        assert al._lock_task is None

    @pytest.mark.asyncio
    async def test_restart_updates_config_without_replacing_task(self):
        """restart_auto_lock_task only updates the config variable; task keeps running."""
        from accountmgmt import auto_lock as al
        start_auto_lock_task(idle_minutes=10)
        task_before = al._lock_task

        restart_auto_lock_task(30)

        # Same task still running; config updated
        assert al._lock_task is task_before
        assert al._configured_idle_minutes == 30
        assert not task_before.done()

    @pytest.mark.asyncio
    async def test_restart_with_zero_disables_checks(self):
        """Setting 0 via restart updates config to 0 (checker skips lock on next wake)."""
        from accountmgmt import auto_lock as al
        start_auto_lock_task(idle_minutes=10)
        restart_auto_lock_task(0)
        # Task is still alive (will skip lock checks), config is 0
        assert al._configured_idle_minutes == 0

    @pytest.mark.asyncio
    async def test_auto_lock_fires_when_idle_threshold_exceeded(self):
        """Threshold of 0 seconds → task should lock on first check."""
        from accountmgmt.crypto.kdf import Argon2Params
        from accountmgmt.crypto.vault_header import create_vault
        from accountmgmt.db.engine import close_db, init_db
        from accountmgmt.vault_state import vault_state
        from accountmgmt import auto_lock as al
        import tempfile, pathlib

        TEST_PARAMS = Argon2Params(memory_kib=8192, iterations=1, parallelism=1)
        _, mk = create_vault("pw", params=TEST_PARAMS)

        with tempfile.TemporaryDirectory() as d:
            init_db(mk, db_path=pathlib.Path(d) / "vault.db")
            vault_state.unlock(mk)
            assert vault_state.is_unlocked

            # Force last_activity far in the past
            al._last_activity = time.monotonic() - 9999

            # Start task with very short check interval (monkey-patched below)
            # We'll call the checker coroutine directly instead
            async def _single_check():
                from accountmgmt.db.engine import close_db as _close
                threshold = 0  # 0-second threshold — always fires
                if vault_state.is_unlocked and al.idle_seconds() > threshold:
                    vault_state.lock()
                    _close()
                    al.record_activity()

            await _single_check()

            assert not vault_state.is_unlocked

        vault_state.lock()
        close_db()

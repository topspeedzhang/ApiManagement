"""
Backend entry point.

Starts the FastAPI server on a Unix Domain Socket (UDS) at the path given by
`paths.runtime_socket_path()`. Writes a runtime.json with the socket path and
PID so the Tauri frontend knows how to connect.

Single-instance enforcement: acquires an exclusive flock on a .lock file before
binding the socket. If the lock is held by another process, exits immediately.
"""

from __future__ import annotations

import fcntl
import json
import os
import signal
import sys
from pathlib import Path

import uvicorn

from accountmgmt.app import app
from accountmgmt.paths import (
    data_dir,
    ensure_file_perms,
    runtime_json_path,
    runtime_socket_path,
    vault_header_path,
)


def _write_runtime_json(socket_path: Path) -> None:
    runtime = {
        "pid": os.getpid(),
        "socket": str(socket_path),
        "api_base": f"http+unix://{str(socket_path).replace('/', '%2F')}",
    }
    path = runtime_json_path()
    path.write_text(json.dumps(runtime, indent=2), encoding="utf-8")
    ensure_file_perms(path, mode=0o600)


def _acquire_lock() -> int:
    """Acquire exclusive flock on <data_dir>/backend.lock. Returns the fd."""
    lock_path = data_dir() / "backend.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_WRONLY, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        print("[accountmgmt] Another backend instance is already running.", file=sys.stderr)
        sys.exit(1)
    return fd


def _cleanup(socket_path: Path) -> None:
    """Remove socket file and runtime.json on clean shutdown."""
    try:
        socket_path.unlink(missing_ok=True)
    except Exception:
        pass
    try:
        runtime_json_path().unlink(missing_ok=True)
    except Exception:
        pass


def main() -> None:
    # Dev mode: python -m accountmgmt --port 8000
    # Skips single-instance lock and Unix socket; binds plain TCP instead.
    dev_port: int | None = None
    if "--port" in sys.argv:
        idx = sys.argv.index("--port")
        dev_port = int(sys.argv[idx + 1])

    if dev_port is not None:
        print(f"[accountmgmt] Dev mode — listening on 127.0.0.1:{dev_port}", file=sys.stderr)
        uvicorn.run(app, host="127.0.0.1", port=dev_port, log_level="info")
        return

    lock_fd = _acquire_lock()

    socket_path = runtime_socket_path()
    socket_path.parent.mkdir(parents=True, exist_ok=True)
    socket_path.unlink(missing_ok=True)  # remove stale socket

    _write_runtime_json(socket_path)

    def _handle_signal(signum, frame):  # noqa: ANN001
        _cleanup(socket_path)
        try:
            os.close(lock_fd)
        except OSError:
            pass
        sys.exit(0)

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    print(f"[accountmgmt] Starting on {socket_path}", file=sys.stderr)

    try:
        uvicorn.run(
            app,
            uds=str(socket_path),
            log_level="info",
        )
    finally:
        _cleanup(socket_path)
        try:
            os.close(lock_fd)
        except OSError:
            pass


if __name__ == "__main__":
    main()

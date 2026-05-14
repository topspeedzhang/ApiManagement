"""
FastAPI application factory.

The app does NOT start in an "unlocked" state. The frontend must POST /vault/unlock
(or /vault/create) before any key-management endpoints are accessible.

Vault state is stored in module-level state (`_vault_state`); the Tauri
sidecar runs a single-process server so this is safe.
"""

from __future__ import annotations

import hmac
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from accountmgmt.auto_lock import record_activity, start_auto_lock_task, stop_auto_lock_task
from accountmgmt.vault_state import vault_state

from accountmgmt.api.vault import router as vault_router
from accountmgmt.api.keys import router as keys_router
from accountmgmt.api.categories import router as categories_router
from accountmgmt.api.tags import router as tags_router
from accountmgmt.api.health import router as health_router
from accountmgmt.api.backup import router as backup_router
from accountmgmt.api.mcp_tokens import router as mcp_tokens_router
from accountmgmt.api.fields import router as fields_router
from accountmgmt.api.audit import router as audit_router


# Paths that do NOT require a session token (pre-auth or status-only endpoints)
_PUBLIC_PATHS = {
    "/ping",
    "/vault/status",
    "/vault/create",
    "/vault/unlock",
    "/vault/unlock-recovery",
    "/vault/unlock-biometric",
    "/vault/verify-recovery",
    "/vault/biometric-status",
}


@asynccontextmanager
async def _lifespan(app: FastAPI):  # noqa: ARG001
    start_auto_lock_task(idle_minutes=15)
    yield
    stop_auto_lock_task()


def create_app() -> FastAPI:
    app = FastAPI(
        title="AccountManagement API",
        description="Local encrypted API key vault — M1",
        version="0.1.0",
        lifespan=_lifespan,
        # Disable OpenAPI in production (Tauri IPC only, no external browser)
        docs_url="/docs",
        redoc_url=None,
    )

    # Allow requests from Tauri's localhost origin (the WebView uses a custom scheme)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "tauri://localhost",          # Tauri WebView (production)
            "http://localhost:1420",      # Vite dev server (tauri dev)
            "http://127.0.0.1:1420",
            "http://localhost:5173",      # Vite standalone (npm run dev)
            "http://127.0.0.1:5173",
            "http://localhost",           # generic fallback
            "http://127.0.0.1",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(vault_router, prefix="/vault", tags=["vault"])
    app.include_router(keys_router, prefix="/keys", tags=["keys"])
    app.include_router(categories_router, prefix="/categories", tags=["categories"])
    app.include_router(tags_router, prefix="/tags", tags=["tags"])
    app.include_router(health_router, prefix="/health", tags=["health"])
    app.include_router(backup_router, prefix="/backup", tags=["backup"])
    app.include_router(mcp_tokens_router, prefix="/mcp-tokens", tags=["mcp-tokens"])
    app.include_router(fields_router, prefix="/keys", tags=["fields"])
    app.include_router(audit_router, prefix="/audit-logs", tags=["audit"])

    # ---------------------------------------------------------------------------
    # Session token middleware — blocks unauthenticated local-process API calls.
    #
    # When the vault is unlocked a 32-byte random token is generated and
    # returned to the frontend via every unlock/create response.  All
    # subsequent requests must carry it as `X-Session-Token`.
    #
    # Rules:
    #   1. Public paths (see _PUBLIC_PATHS) → always allowed.
    #   2. CORS preflight (OPTIONS) → always allowed.
    #   3. Vault is locked (no token) → skip here; route handlers return 403.
    #   4. Request carries a valid X-Session-Token → allowed.
    #   5. Request carries X-MCP-Token → allowed (per-route MCP auth applies).
    #   6. Otherwise → 401.
    # ---------------------------------------------------------------------------

    @app.middleware("http")
    async def _session_token_middleware(request: Request, call_next):
        if request.method == "OPTIONS" or request.url.path in _PUBLIC_PATHS:
            return await call_next(request)

        expected = vault_state.get_session_token()
        if expected is not None:  # vault is unlocked — enforce caller identity
            provided = request.headers.get("X-Session-Token", "")
            has_mcp = bool(request.headers.get("X-MCP-Token", ""))
            if not has_mcp and not hmac.compare_digest(provided, expected):
                return JSONResponse(
                    {"detail": "Invalid session token — unlock the vault first."},
                    status_code=401,
                )

        return await call_next(request)

    # ---------------------------------------------------------------------------
    # Activity tracking middleware (feeds the idle auto-lock timer)
    # ---------------------------------------------------------------------------

    @app.middleware("http")
    async def _activity_middleware(request: Request, call_next):
        # Record activity on any request that touches key material
        if request.url.path not in ("/ping", "/vault/status"):
            record_activity()
        return await call_next(request)

    @app.get("/ping")
    def ping() -> dict:
        return {"ok": True, "version": "0.1.0"}

    return app


# Singleton app instance for uvicorn
app = create_app()

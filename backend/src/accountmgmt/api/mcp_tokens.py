"""
MCP access-token management.

Endpoints
---------
GET    /mcp-tokens                — list all tokens (no plaintext)
POST   /mcp-tokens                — create a token; returns plain token ONCE
PATCH  /mcp-tokens/{id}           — rename / enable / disable
DELETE /mcp-tokens/{id}           — permanently revoke

Security model
--------------
Tokens are 32-byte CSPRNG values encoded as hex with the prefix ``mcp_``.
Only the SHA-256 hash is stored in the DB; the plaintext is returned once and
never persisted.  Tokens grant **read-only metadata** access to the vault —
they can NEVER read plaintext key values.

Authentication middleware
-------------------------
Requests that carry an ``X-MCP-Token`` header are validated here.
The ``require_mcp_auth`` dependency is attached to any route the MCP bridge
uses so that revoked or unknown tokens are rejected with 403.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from accountmgmt.api.deps import get_session, require_unlocked_vault
from accountmgmt.models.mcp_token import McpToken

router = APIRouter()

TOKEN_PREFIX = "mcp_"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _generate_token() -> str:
    """Return a fresh plaintext token: ``mcp_`` + 64 hex chars (256-bit entropy)."""
    return TOKEN_PREFIX + secrets.token_hex(32)


def _hash_token(plain: str) -> str:
    """Return hex-encoded SHA-256 of the plaintext token."""
    return hashlib.sha256(plain.encode()).hexdigest()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# FastAPI dependency — validate the X-MCP-Token header
# ---------------------------------------------------------------------------


def require_mcp_auth(request: Request, db: Session = Depends(get_session)):
    """
    Dependency that validates the ``X-MCP-Token`` header.

    Usage::

        @router.get("/mcp/keys")
        def mcp_list_keys(db=Depends(get_session), _=Depends(require_mcp_auth)): ...

    If the vault has no active tokens, all requests are accepted (backward
    compatible with the pre-token setup).  Once at least one active token
    exists, an ``X-MCP-Token`` header becomes mandatory.
    """
    token_header = request.headers.get("X-MCP-Token", "").strip()

    active_tokens = db.query(McpToken).filter(McpToken.is_active == True).all()
    if not active_tokens:
        # No tokens configured — allow all (open mode, UDS security suffices)
        return None

    if not token_header:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="MCP token required. Generate one in Settings → MCP Access.",
        )

    token_hash = _hash_token(token_header)
    matched = next(
        (t for t in active_tokens if t.token_hash == token_hash), None
    )
    if matched is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or revoked MCP token.",
        )

    # Record last-used time (best-effort — ignore failures)
    try:
        matched.last_used_at = _now_iso()
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()

    return matched


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class TokenOut(BaseModel):
    id: int
    client_name: str
    description: str | None
    is_active: bool
    created_at: str
    last_used_at: str | None


class TokenCreatedOut(TokenOut):
    token: str  # plaintext — shown ONCE, not stored


class CreateTokenIn(BaseModel):
    client_name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=500)


class PatchTokenIn(BaseModel):
    client_name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    is_active: bool | None = None


def _token_out(t: McpToken) -> TokenOut:
    return TokenOut(
        id=t.id,
        client_name=t.client_name,
        description=t.description,
        is_active=t.is_active,
        created_at=t.created_at.isoformat(timespec="seconds"),
        last_used_at=t.last_used_at,
    )


# ---------------------------------------------------------------------------
# Routes (all require vault to be unlocked)
# ---------------------------------------------------------------------------


@router.get("", response_model=list[TokenOut])
def list_tokens(
    db: Session = Depends(get_session),
    _mk=Depends(require_unlocked_vault),
) -> list[TokenOut]:
    """List all MCP tokens (no plaintext — that is never stored)."""
    tokens = db.query(McpToken).order_by(McpToken.created_at.desc()).all()
    return [_token_out(t) for t in tokens]


@router.post("", response_model=TokenCreatedOut, status_code=status.HTTP_201_CREATED)
def create_token(
    body: CreateTokenIn,
    db: Session = Depends(get_session),
    _mk=Depends(require_unlocked_vault),
) -> TokenCreatedOut:
    """
    Generate a new MCP token for a named client.

    The plaintext token is returned **once** in ``token`` and is never stored.
    Store it immediately (e.g. in the MCP config file or env var).
    """
    plain = _generate_token()
    token = McpToken(
        client_name=body.client_name,
        description=body.description,
        token_hash=_hash_token(plain),
        is_active=True,
    )
    db.add(token)
    db.commit()
    db.refresh(token)

    out = _token_out(token)
    return TokenCreatedOut(token=plain, **out.model_dump())


@router.patch("/{token_id}", response_model=TokenOut)
def patch_token(
    token_id: int,
    body: PatchTokenIn,
    db: Session = Depends(get_session),
    _mk=Depends(require_unlocked_vault),
) -> TokenOut:
    """Rename, add a description, or enable/disable a token."""
    token = db.get(McpToken, token_id)
    if token is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found.")

    if body.client_name is not None:
        token.client_name = body.client_name
    if body.description is not None:
        token.description = body.description
    if body.is_active is not None:
        token.is_active = body.is_active

    db.commit()
    db.refresh(token)
    return _token_out(token)


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_token(
    token_id: int,
    db: Session = Depends(get_session),
    _mk=Depends(require_unlocked_vault),
) -> None:
    """Permanently delete a token (use PATCH to disable instead of delete)."""
    token = db.get(McpToken, token_id)
    if token is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found.")
    db.delete(token)
    db.commit()

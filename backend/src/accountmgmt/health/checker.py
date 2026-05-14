"""
Provider health-check engine.

Each provider has a `HealthProbe` that makes a lightweight authenticated HTTP
request and interprets the response. Results are:
  - "ok"      : key is valid and the endpoint responded 2xx
  - "invalid" : key is syntactically present but rejected (401/403)
  - "quota"   : key valid but rate-limited or quota exhausted (429)
  - "error"   : network error, timeout, or unexpected 5xx
  - "unknown" : no probe configured for this provider

The probe NEVER logs the key value. It uses the key only in HTTP headers.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Awaitable
from urllib.parse import urlparse

import httpx

PROBE_TIMEOUT = 10.0  # seconds

# ---------------------------------------------------------------------------
# SSRF protection
# ---------------------------------------------------------------------------

_PRIVATE_NETS = [
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),   # link-local / AWS metadata
    ipaddress.ip_network("127.0.0.0/8"),       # loopback
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),          # ULA
    ipaddress.ip_network("fe80::/10"),         # IPv6 link-local
]


def _is_private_ip(host: str) -> bool:
    """Return True if the host resolves to a private/reserved IP."""
    try:
        addr = ipaddress.ip_address(host)
        return any(addr in net for net in _PRIVATE_NETS)
    except ValueError:
        pass  # not a bare IP — resolve it
    try:
        info = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
        for _family, _type, _proto, _canonname, sockaddr in info:
            ip = ipaddress.ip_address(sockaddr[0])
            if any(ip in net for net in _PRIVATE_NETS):
                return True
    except OSError:
        pass
    return False


def validate_custom_url(url: str) -> str:
    """
    Validate a user-supplied health-check URL.

    Rules:
    - Must be https:// (not http://, file://, etc.)
    - Must not resolve to a private/loopback/link-local IP (SSRF guard)
    - Returns the URL if valid; raises ValueError otherwise.
    """
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(
            f"Custom URL must use https:// (got {parsed.scheme!r}). "
            "Plain http:// is disallowed to protect credentials in transit."
        )
    host = parsed.hostname or ""
    if not host:
        raise ValueError("Custom URL must include a hostname.")
    if _is_private_ip(host):
        raise ValueError(
            f"Custom URL host {host!r} resolves to a private/reserved address. "
            "Only public HTTPS endpoints are allowed."
        )
    return url


@dataclass
class HealthResult:
    status: str        # "ok" | "invalid" | "quota" | "error" | "unknown"
    http_code: int | None
    checked_at: str    # ISO-8601 UTC
    detail: str = ""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Provider probe definitions
# ---------------------------------------------------------------------------

ProbeFunc = Callable[[str], Awaitable[HealthResult]]


async def _probe_openai(key: str) -> HealthResult:
    """GET /v1/models — cheapest authenticated call that shows key validity."""
    url = "https://api.openai.com/v1/models"
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT) as client:
            r = await client.get(url, headers={"Authorization": f"Bearer {key}"})
        if r.status_code == 200:
            return HealthResult("ok", 200, _now_iso())
        if r.status_code in (401, 403):
            return HealthResult("invalid", r.status_code, _now_iso(), "Key rejected")
        if r.status_code == 429:
            return HealthResult("quota", 429, _now_iso(), "Rate limited / quota exceeded")
        return HealthResult("error", r.status_code, _now_iso(), r.text[:200])
    except httpx.TimeoutException:
        return HealthResult("error", None, _now_iso(), "Timeout")
    except Exception as e:
        return HealthResult("error", None, _now_iso(), str(e)[:200])


async def _probe_anthropic(key: str) -> HealthResult:
    """POST /v1/messages with a minimal 1-token prompt."""
    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "x-api-key": key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    payload = {
        "model": "claude-haiku-4-5",
        "max_tokens": 1,
        "messages": [{"role": "user", "content": "hi"}],
    }
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT) as client:
            r = await client.post(url, headers=headers, json=payload)
        # 200 or 400 (bad request but key is valid) both mean the key works
        if r.status_code in (200, 400):
            return HealthResult("ok", r.status_code, _now_iso())
        if r.status_code in (401, 403):
            return HealthResult("invalid", r.status_code, _now_iso(), "Key rejected")
        if r.status_code == 429:
            return HealthResult("quota", 429, _now_iso(), "Rate limited")
        return HealthResult("error", r.status_code, _now_iso(), r.text[:200])
    except httpx.TimeoutException:
        return HealthResult("error", None, _now_iso(), "Timeout")
    except Exception as e:
        return HealthResult("error", None, _now_iso(), str(e)[:200])


async def _probe_github(key: str) -> HealthResult:
    """GET /user — requires token with at least read:user scope."""
    url = "https://api.github.com/user"
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT) as client:
            r = await client.get(
                url,
                headers={
                    "Authorization": f"Bearer {key}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
        if r.status_code == 200:
            return HealthResult("ok", 200, _now_iso())
        if r.status_code in (401, 403):
            return HealthResult("invalid", r.status_code, _now_iso(), "Token rejected or missing scope")
        if r.status_code == 429:
            return HealthResult("quota", 429, _now_iso(), "Rate limited")
        return HealthResult("error", r.status_code, _now_iso(), r.text[:200])
    except httpx.TimeoutException:
        return HealthResult("error", None, _now_iso(), "Timeout")
    except Exception as e:
        return HealthResult("error", None, _now_iso(), str(e)[:200])


async def _probe_google_ai(key: str) -> HealthResult:
    """List Gemini models — lightest authenticated call."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={key}&pageSize=1"
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT) as client:
            r = await client.get(url)
        if r.status_code == 200:
            return HealthResult("ok", 200, _now_iso())
        if r.status_code in (400, 401, 403):
            return HealthResult("invalid", r.status_code, _now_iso(), "Key rejected")
        if r.status_code == 429:
            return HealthResult("quota", 429, _now_iso(), "Rate limited")
        return HealthResult("error", r.status_code, _now_iso(), r.text[:200])
    except Exception as e:
        return HealthResult("error", None, _now_iso(), str(e)[:200])


async def _probe_huggingface(key: str) -> HealthResult:
    """GET /api/whoami-v2 — quick identity check."""
    url = "https://huggingface.co/api/whoami-v2"
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT) as client:
            r = await client.get(url, headers={"Authorization": f"Bearer {key}"})
        if r.status_code == 200:
            return HealthResult("ok", 200, _now_iso())
        if r.status_code in (401, 403):
            return HealthResult("invalid", r.status_code, _now_iso(), "Token rejected")
        return HealthResult("error", r.status_code, _now_iso(), r.text[:200])
    except Exception as e:
        return HealthResult("error", None, _now_iso(), str(e)[:200])


async def _probe_cohere(key: str) -> HealthResult:
    """POST /v2/tokenize — cheapest Cohere authenticated call."""
    url = "https://api.cohere.com/v2/tokenize"
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT) as client:
            r = await client.post(
                url,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"text": "hi", "model": "command"},
            )
        if r.status_code in (200, 400):  # 400 = bad params but key valid
            return HealthResult("ok", r.status_code, _now_iso())
        if r.status_code in (401, 403):
            return HealthResult("invalid", r.status_code, _now_iso(), "Key rejected")
        if r.status_code == 429:
            return HealthResult("quota", 429, _now_iso(), "Rate limited")
        return HealthResult("error", r.status_code, _now_iso(), r.text[:200])
    except Exception as e:
        return HealthResult("error", None, _now_iso(), str(e)[:200])


async def _probe_mistral(key: str) -> HealthResult:
    """GET /v1/models — list Mistral models."""
    url = "https://api.mistral.ai/v1/models"
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT) as client:
            r = await client.get(url, headers={"Authorization": f"Bearer {key}"})
        if r.status_code == 200:
            return HealthResult("ok", 200, _now_iso())
        if r.status_code in (401, 403):
            return HealthResult("invalid", r.status_code, _now_iso(), "Key rejected")
        if r.status_code == 429:
            return HealthResult("quota", 429, _now_iso(), "Rate limited")
        return HealthResult("error", r.status_code, _now_iso(), r.text[:200])
    except Exception as e:
        return HealthResult("error", None, _now_iso(), str(e)[:200])


async def _probe_together(key: str) -> HealthResult:
    """GET /v1/models — Together AI model list."""
    url = "https://api.together.xyz/v1/models"
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT) as client:
            r = await client.get(url, headers={"Authorization": f"Bearer {key}"})
        if r.status_code == 200:
            return HealthResult("ok", 200, _now_iso())
        if r.status_code in (401, 403):
            return HealthResult("invalid", r.status_code, _now_iso(), "Key rejected")
        if r.status_code == 429:
            return HealthResult("quota", 429, _now_iso(), "Rate limited")
        return HealthResult("error", r.status_code, _now_iso(), r.text[:200])
    except Exception as e:
        return HealthResult("error", None, _now_iso(), str(e)[:200])


async def _probe_groq(key: str) -> HealthResult:
    """GET /openai/v1/models — Groq model list."""
    url = "https://api.groq.com/openai/v1/models"
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT) as client:
            r = await client.get(url, headers={"Authorization": f"Bearer {key}"})
        if r.status_code == 200:
            return HealthResult("ok", 200, _now_iso())
        if r.status_code in (401, 403):
            return HealthResult("invalid", r.status_code, _now_iso(), "Key rejected")
        if r.status_code == 429:
            return HealthResult("quota", 429, _now_iso(), "Rate limited")
        return HealthResult("error", r.status_code, _now_iso(), r.text[:200])
    except Exception as e:
        return HealthResult("error", None, _now_iso(), str(e)[:200])


async def _probe_openrouter(key: str) -> HealthResult:
    """GET /api/v1/auth/key — OpenRouter key info."""
    url = "https://openrouter.ai/api/v1/auth/key"
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT) as client:
            r = await client.get(url, headers={"Authorization": f"Bearer {key}"})
        if r.status_code == 200:
            return HealthResult("ok", 200, _now_iso())
        if r.status_code in (401, 403):
            return HealthResult("invalid", r.status_code, _now_iso(), "Key rejected")
        return HealthResult("error", r.status_code, _now_iso(), r.text[:200])
    except Exception as e:
        return HealthResult("error", None, _now_iso(), str(e)[:200])


async def _probe_stripe(key: str) -> HealthResult:
    """GET /v1/balance — lightest Stripe authenticated call."""
    url = "https://api.stripe.com/v1/balance"
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT) as client:
            r = await client.get(url, auth=(key, ""))
        if r.status_code == 200:
            return HealthResult("ok", 200, _now_iso())
        if r.status_code in (401, 403):
            return HealthResult("invalid", r.status_code, _now_iso(), "Key rejected")
        if r.status_code == 429:
            return HealthResult("quota", 429, _now_iso(), "Rate limited")
        return HealthResult("error", r.status_code, _now_iso(), r.text[:200])
    except Exception as e:
        return HealthResult("error", None, _now_iso(), str(e)[:200])


async def _probe_deepseek(key: str) -> HealthResult:
    """GET /v1/models — DeepSeek model list."""
    url = "https://api.deepseek.com/v1/models"
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT) as client:
            r = await client.get(url, headers={"Authorization": f"Bearer {key}"})
        if r.status_code == 200:
            return HealthResult("ok", 200, _now_iso())
        if r.status_code in (401, 403):
            return HealthResult("invalid", r.status_code, _now_iso(), "Key rejected")
        if r.status_code == 429:
            return HealthResult("quota", 429, _now_iso(), "Rate limited")
        return HealthResult("error", r.status_code, _now_iso(), r.text[:200])
    except Exception as e:
        return HealthResult("error", None, _now_iso(), str(e)[:200])


async def _probe_custom(key: str, *, url: str, header_name: str = "Authorization",
                         header_prefix: str = "Bearer ") -> HealthResult:
    """Generic probe: GET a URL with the key in a configurable header."""
    try:
        async with httpx.AsyncClient(timeout=PROBE_TIMEOUT) as client:
            r = await client.get(url, headers={header_name: f"{header_prefix}{key}"})
        if 200 <= r.status_code < 300:
            return HealthResult("ok", r.status_code, _now_iso())
        if r.status_code in (401, 403):
            return HealthResult("invalid", r.status_code, _now_iso())
        if r.status_code == 429:
            return HealthResult("quota", 429, _now_iso())
        return HealthResult("error", r.status_code, _now_iso(), r.text[:200])
    except Exception as e:
        return HealthResult("error", None, _now_iso(), str(e)[:200])


# ---------------------------------------------------------------------------
# Registry: map provider name (lower) → probe function
# ---------------------------------------------------------------------------

_PROBES: dict[str, ProbeFunc] = {
    # OpenAI
    "openai": _probe_openai,
    # Anthropic
    "anthropic": _probe_anthropic,
    "claude": _probe_anthropic,
    # GitHub
    "github": _probe_github,
    # Google
    "google": _probe_google_ai,
    "google ai": _probe_google_ai,
    "gemini": _probe_google_ai,
    "google gemini": _probe_google_ai,
    # HuggingFace
    "huggingface": _probe_huggingface,
    "hugging face": _probe_huggingface,
    # Cohere
    "cohere": _probe_cohere,
    # Mistral
    "mistral": _probe_mistral,
    "mistral ai": _probe_mistral,
    # Together AI
    "together": _probe_together,
    "together ai": _probe_together,
    # Groq
    "groq": _probe_groq,
    # OpenRouter
    "openrouter": _probe_openrouter,
    "open router": _probe_openrouter,
    # Stripe
    "stripe": _probe_stripe,
    # DeepSeek
    "deepseek": _probe_deepseek,
    "deep seek": _probe_deepseek,
}


async def check_key(provider: str, key_value: str, *, custom_url: str | None = None) -> HealthResult:
    """
    Run the appropriate health probe for `provider`.

    Falls back to `_probe_custom` if `custom_url` is provided, or returns
    status="unknown" if no probe and no URL.
    """
    if not key_value:
        return HealthResult("error", None, _now_iso(), "No key value stored")

    probe = _PROBES.get(provider.lower().strip())
    if probe is not None:
        return await probe(key_value)

    if custom_url:
        try:
            validate_custom_url(custom_url)
        except ValueError as exc:
            return HealthResult("error", None, _now_iso(), str(exc))
        return await _probe_custom(key_value, url=custom_url)

    return HealthResult("unknown", None, _now_iso(), f"No probe for provider '{provider}'")


async def check_keys_batch(
    items: list[tuple[int, str, str]],   # (id, provider, key_value)
) -> dict[int, HealthResult]:
    """Run probes for multiple keys concurrently (max 5 at a time)."""
    sem = asyncio.Semaphore(5)

    async def _bounded(key_id: int, provider: str, key_value: str) -> tuple[int, HealthResult]:
        async with sem:
            result = await check_key(provider, key_value)
            return key_id, result

    tasks = [_bounded(i, p, k) for i, p, k in items]
    results = await asyncio.gather(*tasks, return_exceptions=False)
    return dict(results)

"""Tests for health check logic (mocked HTTP calls)."""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from accountmgmt.health.checker import (
    HealthResult,
    check_key,
    check_keys_batch,
)


class TestHealthChecker:
    @pytest.mark.asyncio
    async def test_unknown_provider_no_url(self):
        result = await check_key("SomeUnknownProvider", "my-key")
        assert result.status == "unknown"

    @pytest.mark.asyncio
    async def test_empty_key_returns_error(self):
        result = await check_key("openai", "")
        assert result.status == "error"

    @pytest.mark.asyncio
    async def test_openai_200_returns_ok(self):
        mock_response = MagicMock()
        mock_response.status_code = 200

        with patch("accountmgmt.health.checker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            result = await check_key("openai", "sk-test-key")

        assert result.status == "ok"
        assert result.http_code == 200

    @pytest.mark.asyncio
    async def test_openai_401_returns_invalid(self):
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_response.text = "Unauthorized"

        with patch("accountmgmt.health.checker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            result = await check_key("openai", "sk-invalid-key")

        assert result.status == "invalid"
        assert result.http_code == 401

    @pytest.mark.asyncio
    async def test_openai_429_returns_quota(self):
        mock_response = MagicMock()
        mock_response.status_code = 429
        mock_response.text = "Rate limited"

        with patch("accountmgmt.health.checker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            result = await check_key("openai", "sk-rate-limited-key")

        assert result.status == "quota"

    @pytest.mark.asyncio
    async def test_timeout_returns_error(self):
        import httpx

        with patch("accountmgmt.health.checker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(side_effect=httpx.TimeoutException("timeout"))
            mock_client_cls.return_value = mock_client

            result = await check_key("openai", "sk-test")

        assert result.status == "error"
        assert "Timeout" in result.detail

    @pytest.mark.asyncio
    async def test_anthropic_200_ok(self):
        mock_response = MagicMock()
        mock_response.status_code = 200

        with patch("accountmgmt.health.checker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            result = await check_key("anthropic", "sk-ant-test")

        assert result.status == "ok"

    @pytest.mark.asyncio
    async def test_batch_runs_all(self):
        """batch must return a result for every key_id."""
        items = [(1, "unknown-provider", "key1"), (2, "unknown-provider", "key2")]
        results = await check_keys_batch(items)
        assert set(results.keys()) == {1, 2}

    @pytest.mark.asyncio
    async def test_case_insensitive_provider(self):
        """Provider name matching must be case-insensitive."""
        mock_response = MagicMock()
        mock_response.status_code = 200

        with patch("accountmgmt.health.checker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            result = await check_key("OpenAI", "sk-test")  # title-case

        assert result.status == "ok"

"""
backend/tests/test_api.py

Focused tests for PR #5.

Tests are split into two groups:
  - Pure unit tests (no HTTP, no event loop): always runnable in any environment.
  - HTTP integration tests: require the sandbox to allow ASGI/socket ops.
    These are marked with @pytest.mark.integration and skipped when the
    ASGI transport is not available.

Run from the project root:
    pip install -r backend/requirements.txt pytest
    pytest backend/tests/test_api.py -v
"""

import os
import sys
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

# Set the env var BEFORE importing the app so startup validation passes.
os.environ["GEMINI_API_KEY"] = "test-key-not-real"

from backend.main import (  # noqa: E402
    app,
    build_gemini_payload,
    GEMINI_MODEL,
    _PRO_SYSTEM,
    _GENZ_SYSTEM,
    call_gemini,
    FollowUpRequest,
    FollowUpResponse,
)

# ---------------------------------------------------------------------------
# Check if ASGI transport is usable in this environment
# ---------------------------------------------------------------------------
_ASGI_AVAILABLE = False
try:
    from starlette.testclient import TestClient
    import socket
    # Quick probe: can we create a TCP socket?
    s = socket.socket()
    s.close()
    _ASGI_AVAILABLE = True
except Exception:
    pass

integration = pytest.mark.skipif(
    not _ASGI_AVAILABLE,
    reason="ASGI/socket operations not available in this environment",
)


def make_mock_response(status: int, body: dict) -> MagicMock:
    m = MagicMock()
    m.status_code = status
    m.json.return_value = body
    m.text = str(body)
    return m


def make_mock_client(mock_resp):
    instance = AsyncMock()
    instance.post = AsyncMock(return_value=mock_resp)
    instance.__aenter__ = AsyncMock(return_value=instance)
    instance.__aexit__ = AsyncMock(return_value=False)
    return instance


# ===========================================================================
# SECTION 1: Pure unit tests — always run
# ===========================================================================

class TestPromptBuilding:
    """build_gemini_payload() tests."""

    def test_pro_and_genz_produce_different_system_prompts(self):
        pro  = build_gemini_payload("two-sum", "x=1", "pro")
        genz = build_gemini_payload("two-sum", "x=1", "genz")
        assert pro["system_instruction"]["parts"][0]["text"] != \
               genz["system_instruction"]["parts"][0]["text"]

    def test_user_text_contains_slug(self):
        payload   = build_gemini_payload("binary-search", "def bs(): ...", "pro")
        user_text = payload["contents"][0]["parts"][0]["text"]
        assert "binary-search" in user_text

    def test_user_text_contains_code(self):
        payload   = build_gemini_payload("two-sum", "def two_sum(): pass", "pro")
        user_text = payload["contents"][0]["parts"][0]["text"]
        assert "def two_sum(): pass" in user_text

    def test_pro_system_is_interview_focused(self):
        assert "interview" in _PRO_SYSTEM.lower()
        assert "senior software engineer" in _PRO_SYSTEM.lower()

    def test_genz_system_is_casual(self):
        assert any(w in _GENZ_SYSTEM.lower() for w in ["casual", "witty", "friend", "spicy"])

    def test_generation_config_bounds_output(self):
        payload = build_gemini_payload("x", "y", "pro")
        assert payload["generationConfig"]["maxOutputTokens"] == 256

    def test_tone_pro_uses_pro_system(self):
        payload = build_gemini_payload("x", "y", "pro")
        system  = payload["system_instruction"]["parts"][0]["text"]
        assert system == _PRO_SYSTEM

    def test_tone_genz_uses_genz_system(self):
        payload = build_gemini_payload("x", "y", "genz")
        system  = payload["system_instruction"]["parts"][0]["text"]
        assert system == _GENZ_SYSTEM


class TestInputValidation:
    """Pydantic model validation tests."""

    def test_empty_slug_raises(self):
        import backend.main as bm
        original = bm.GEMINI_API_KEY
        bm.GEMINI_API_KEY = "test-key"
        try:
            with pytest.raises(Exception):
                FollowUpRequest(slug="", code="x=1", tone="pro")
        finally:
            bm.GEMINI_API_KEY = original

    def test_whitespace_slug_raises(self):
        import backend.main as bm
        original = bm.GEMINI_API_KEY
        bm.GEMINI_API_KEY = "test-key"
        try:
            with pytest.raises(Exception):
                FollowUpRequest(slug="   ", code="x=1", tone="pro")
        finally:
            bm.GEMINI_API_KEY = original

    def test_empty_code_raises(self):
        import backend.main as bm
        original = bm.GEMINI_API_KEY
        bm.GEMINI_API_KEY = "test-key"
        try:
            with pytest.raises(Exception):
                FollowUpRequest(slug="two-sum", code="   ", tone="pro")
        finally:
            bm.GEMINI_API_KEY = original

    def test_code_too_long_raises(self):
        import backend.main as bm
        original = bm.GEMINI_API_KEY
        bm.GEMINI_API_KEY = "test-key"
        try:
            with pytest.raises(Exception):
                FollowUpRequest(slug="two-sum", code="x" * 30_001, tone="pro")
        finally:
            bm.GEMINI_API_KEY = original

    def test_slug_too_long_raises(self):
        import backend.main as bm
        original = bm.GEMINI_API_KEY
        bm.GEMINI_API_KEY = "test-key"
        try:
            with pytest.raises(Exception):
                FollowUpRequest(slug="a" * 201, code="x=1", tone="pro")
        finally:
            bm.GEMINI_API_KEY = original

    def test_invalid_tone_raises(self):
        import backend.main as bm
        original = bm.GEMINI_API_KEY
        bm.GEMINI_API_KEY = "test-key"
        try:
            with pytest.raises(Exception):
                FollowUpRequest(slug="two-sum", code="x=1", tone="yolo")
        finally:
            bm.GEMINI_API_KEY = original

    def test_missing_api_key_raises(self):
        import backend.main as bm
        original = bm.GEMINI_API_KEY
        bm.GEMINI_API_KEY = ""
        try:
            with pytest.raises(Exception):
                FollowUpRequest(slug="two-sum", code="x=1", tone="pro")
        finally:
            bm.GEMINI_API_KEY = original

    def test_valid_request_succeeds(self):
        import backend.main as bm
        original = bm.GEMINI_API_KEY
        bm.GEMINI_API_KEY = "test-key"
        try:
            req = FollowUpRequest(slug="two-sum", code="def f(): pass", tone="genz")
            assert req.slug == "two-sum"
            assert req.tone == "genz"
        finally:
            bm.GEMINI_API_KEY = original

    def test_slug_is_stripped(self):
        import backend.main as bm
        original = bm.GEMINI_API_KEY
        bm.GEMINI_API_KEY = "test-key"
        try:
            req = FollowUpRequest(slug="  two-sum  ", code="x=1", tone="pro")
            assert req.slug == "two-sum"
        finally:
            bm.GEMINI_API_KEY = original


class TestCallGeminiMocked:
    """call_gemini() with mocked httpx — tests the response parsing logic."""

    def test_successful_response_returns_question(self):
        body = {"candidates": [{"content": {"parts": [{"text": "What is O(N) space?"}]}}]}
        mock_resp = make_mock_response(200, body)

        with patch("backend.main.httpx.AsyncClient", return_value=make_mock_client(mock_resp)):
            import asyncio
            result = asyncio.run(call_gemini("two-sum", "x=1", "pro"))

        assert result == "What is O(N) space?"

    def test_empty_question_text_raises_http_exception(self):
        from fastapi import HTTPException
        body = {"candidates": [{"content": {"parts": [{"text": "   "}]}}]}
        mock_resp = make_mock_response(200, body)

        with patch("backend.main.httpx.AsyncClient", return_value=make_mock_client(mock_resp)):
            import asyncio
            with pytest.raises(HTTPException) as exc_info:
                asyncio.run(call_gemini("two-sum", "x=1", "pro"))
        assert exc_info.value.status_code == 502

    def test_provider_500_raises_502(self):
        from fastapi import HTTPException
        mock_resp = make_mock_response(500, {"error": "internal"})

        with patch("backend.main.httpx.AsyncClient", return_value=make_mock_client(mock_resp)):
            import asyncio
            with pytest.raises(HTTPException) as exc_info:
                asyncio.run(call_gemini("two-sum", "x=1", "pro"))
        assert exc_info.value.status_code == 502

    def test_empty_candidates_raises_502(self):
        from fastapi import HTTPException
        mock_resp = make_mock_response(200, {"candidates": []})

        with patch("backend.main.httpx.AsyncClient", return_value=make_mock_client(mock_resp)):
            import asyncio
            with pytest.raises(HTTPException) as exc_info:
                asyncio.run(call_gemini("two-sum", "x=1", "pro"))
        assert exc_info.value.status_code == 502

    def test_timeout_raises_504(self):
        import httpx as real_httpx
        from fastapi import HTTPException
        instance = make_mock_client(None)
        instance.post = AsyncMock(side_effect=real_httpx.TimeoutException("timeout"))

        with patch("backend.main.httpx.AsyncClient", return_value=instance):
            import asyncio
            with pytest.raises(HTTPException) as exc_info:
                asyncio.run(call_gemini("two-sum", "x=1", "pro"))
        assert exc_info.value.status_code == 504
        assert "timed out" in exc_info.value.detail.lower()

    def test_network_error_raises_502(self):
        import httpx as real_httpx
        from fastapi import HTTPException
        instance = make_mock_client(None)
        instance.post = AsyncMock(side_effect=real_httpx.RequestError("connection refused"))

        with patch("backend.main.httpx.AsyncClient", return_value=instance):
            import asyncio
            with pytest.raises(HTTPException) as exc_info:
                asyncio.run(call_gemini("two-sum", "x=1", "pro"))
        assert exc_info.value.status_code == 502

    def test_genz_tone_question_returned(self):
        body = {"candidates": [{"content": {"parts": [{"text": "No cap, can you skip the hashmap?"}]}}]}
        mock_resp = make_mock_response(200, body)

        with patch("backend.main.httpx.AsyncClient", return_value=make_mock_client(mock_resp)):
            import asyncio
            result = asyncio.run(call_gemini("two-sum", "x=1", "genz"))
        assert result == "No cap, can you skip the hashmap?"


class TestResponseModel:
    """FollowUpResponse model tests."""

    def test_response_has_required_fields(self):
        resp = FollowUpResponse(
            question="What is the complexity?",
            slug="two-sum",
            tone="pro",
            model="gemini-2.0-flash",
        )
        assert resp.question == "What is the complexity?"
        assert resp.slug == "two-sum"
        assert resp.tone == "pro"
        assert resp.model == "gemini-2.0-flash"


# ===========================================================================
# SECTION 2: HTTP integration tests (skipped if ASGI unavailable)
# ===========================================================================

@integration
class TestHTTPEndpoints:
    """HTTP-level tests via Starlette TestClient."""

    @pytest.fixture(autouse=True)
    def _client(self):
        from starlette.testclient import TestClient
        self.client = TestClient(app, raise_server_exceptions=False)

    def test_health_ok(self):
        r = self.client.get("/health")
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "ok"
        assert data["api_key_configured"] is True

    def test_followup_pro_success(self):
        body = {"candidates": [{"content": {"parts": [{"text": "What is the complexity?"}]}}]}
        with patch("backend.main.httpx.AsyncClient", return_value=make_mock_client(make_mock_response(200, body))):
            r = self.client.post("/followup", json={"slug": "two-sum", "code": "x=1", "tone": "pro"})
        assert r.status_code == 200
        assert r.json()["question"] == "What is the complexity?"

    def test_validation_error_returns_422(self):
        r = self.client.post("/followup", json={"slug": "", "code": "x=1", "tone": "pro"})
        assert r.status_code == 422

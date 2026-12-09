import json
from urllib.error import HTTPError
from unittest.mock import patch

import pytest

from backend.app.core.supabase_auth import (
    SupabaseAuthConfigurationError,
    SupabaseTokenError,
    verify_supabase_access_token,
)


class FakeResponse:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def test_verifies_token_with_supabase_auth_user_endpoint(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_demo")
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["authorization"] = request.get_header("Authorization")
        captured["apikey"] = request.get_header("Apikey")
        captured["timeout"] = timeout
        return FakeResponse({"id": "user-123", "email": "demo@example.invalid"})

    with patch("backend.app.core.supabase_auth.urlopen", fake_urlopen):
        result = verify_supabase_access_token("synthetic-access-token")

    assert result == {"user_id": "user-123", "email": "demo@example.invalid"}
    assert captured == {
        "url": "https://example.supabase.co/auth/v1/user",
        "authorization": "Bearer synthetic-access-token",
        "apikey": "sb_publishable_demo",
        "timeout": 5,
    }


def test_rejects_missing_supabase_configuration(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_PUBLISHABLE_KEY", raising=False)

    with pytest.raises(SupabaseAuthConfigurationError):
        verify_supabase_access_token("token")


def test_rejects_non_https_remote_url(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "http://example.com")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_demo")

    with pytest.raises(SupabaseAuthConfigurationError):
        verify_supabase_access_token("token")


def test_rejects_auth_service_unauthorized_response(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_demo")

    def reject(*_args, **_kwargs):
        raise HTTPError("https://example.supabase.co/auth/v1/user", 401, "Unauthorized", {}, None)

    with patch("backend.app.core.supabase_auth.urlopen", reject):
        with pytest.raises(SupabaseTokenError):
            verify_supabase_access_token("invalid-token")


def test_rejects_response_without_user_id(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_demo")

    with patch(
        "backend.app.core.supabase_auth.urlopen",
        lambda *_args, **_kwargs: FakeResponse({"email": "no-id@example.invalid"}),
    ):
        with pytest.raises(SupabaseTokenError):
            verify_supabase_access_token("token")


def test_session_route_requires_bearer_token():
    from fastapi import HTTPException
    from backend.app.api.routes.auth import verify_session

    with pytest.raises(HTTPException) as error:
        verify_session(None)
    assert error.value.status_code == 401


def test_session_route_returns_verified_identity(monkeypatch):
    from backend.app.api.routes import auth

    monkeypatch.setattr(
        auth,
        "verify_supabase_access_token",
        lambda token: {"user_id": "user-123", "email": "demo@example.invalid"},
    )
    assert auth.verify_session("Bearer valid-demo-token") == {
        "status": "authenticated",
        "user_id": "user-123",
        "email": "demo@example.invalid",
    }

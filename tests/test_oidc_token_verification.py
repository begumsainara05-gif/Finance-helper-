"""Focused tests for provider-neutral OIDC access-token verification.

All keys and claims are generated locally; no external identity provider is contacted.
"""
from __future__ import annotations

import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from jwt.exceptions import PyJWKClientError

from backend.app.auth import identity


ISSUER = "https://issuer.example.test/"
AUDIENCE = "finance-helper-api"
SUBJECT = "synthetic-user-123"


@pytest.fixture
def signing_keys():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private_key, private_key.public_key()


@pytest.fixture
def configured_verifier(monkeypatch, signing_keys):
    private_key, public_key = signing_keys
    monkeypatch.setattr(
        identity,
        "_auth_configuration",
        lambda: ("https://issuer.example.test/.well-known/jwks.json", ISSUER, AUDIENCE),
    )

    class FakeJwksClient:
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=public_key)

    monkeypatch.setattr(identity, "_jwks_client", lambda _url: FakeJwksClient())
    return private_key


def make_token(private_key, **overrides):
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": SUBJECT,
        "iat": now,
        "nbf": now - 1,
        "exp": now + 300,
    }
    claims.update(overrides)
    return jwt.encode(
        claims,
        private_key,
        algorithm="RS256",
        headers={"kid": "synthetic-key-1"},
    )


def assert_unauthorized(token):
    with pytest.raises(HTTPException) as raised:
        identity.verify_access_token(token)
    assert raised.value.status_code == 401
    assert raised.value.detail == "Invalid or expired access token."
    assert raised.value.headers == {"WWW-Authenticate": "Bearer"}


def test_valid_signed_access_token_returns_only_verified_issuer_and_subject(
    configured_verifier,
):
    token = make_token(configured_verifier)

    result = identity.verify_access_token(token)

    assert result.subject == SUBJECT
    assert result.issuer == ISSUER
    assert len(result.token_fingerprint) == 64
    assert result.token_fingerprint != token
    assert result.expires_at > int(time.time())


@pytest.mark.parametrize(
    "claim",
    [
        {"iss": "https://attacker.example.test/"},
        {"aud": "another-api"},
        {"sub": ""},
        {"sub": "x" * 256},
        {"exp": int(time.time()) - 60},
        {"nbf": int(time.time()) + 600},
    ],
)
def test_invalid_or_expired_claims_are_rejected(configured_verifier, claim):
    assert_unauthorized(make_token(configured_verifier, **claim))


@pytest.mark.parametrize(
    "header",
    [
        {"alg": "HS256", "kid": "synthetic-key-1"},
        {"alg": "none", "kid": "synthetic-key-1"},
        {"alg": "RS256"},
        {"alg": "RS256", "kid": "synthetic-key-1", "jku": "https://attacker.test/jwks"},
        {"alg": "RS256", "kid": "synthetic-key-1", "x5u": "https://attacker.test/cert"},
        {"alg": "RS256", "kid": "synthetic-key-1", "crit": ["b64"]},
    ],
)
def test_unsupported_token_headers_are_rejected(configured_verifier, header):
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": SUBJECT,
        "exp": now + 300,
        "nbf": now - 1,
    }
    algorithm = header["alg"]
    if algorithm == "HS256":
        signing_key = "synthetic-hmac-test-secret"
    elif algorithm == "none":
        signing_key = None
    else:
        signing_key = configured_verifier
    token = jwt.encode(
        claims,
        signing_key,
        algorithm=algorithm,
        headers=header,
    )
    assert_unauthorized(token)


def test_jwks_lookup_failure_is_returned_as_generic_unauthorized(
    configured_verifier, monkeypatch
):
    class BrokenJwksClient:
        def get_signing_key_from_jwt(self, token):
            raise PyJWKClientError("synthetic provider detail")

    monkeypatch.setattr(identity, "_jwks_client", lambda _url: BrokenJwksClient())
    assert_unauthorized(make_token(configured_verifier))


def test_missing_auth_configuration_fails_closed(monkeypatch):
    monkeypatch.delenv("FINANCE_HELPER_AUTH_JWKS_URL", raising=False)
    monkeypatch.delenv("FINANCE_HELPER_AUTH_ISSUER", raising=False)
    monkeypatch.delenv("FINANCE_HELPER_AUTH_AUDIENCE", raising=False)

    with pytest.raises(HTTPException) as raised:
        identity._auth_configuration()

    assert raised.value.status_code == 503
    assert raised.value.detail == "Authentication is not configured."


def test_remote_http_jwks_url_is_rejected_in_production(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_JWKS_URL", "http://issuer.example.test/jwks")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_ISSUER", ISSUER)
    monkeypatch.setenv("FINANCE_HELPER_AUTH_AUDIENCE", AUDIENCE)

    with pytest.raises(HTTPException) as raised:
        identity._auth_configuration()

    assert raised.value.status_code == 503
    assert raised.value.detail == "Authentication configuration is invalid."


def test_local_http_jwks_is_allowed_only_in_development(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_JWKS_URL", "http://localhost:9000/jwks")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_ISSUER", "http://localhost:9000/")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_AUDIENCE", AUDIENCE)

    assert identity._auth_configuration() == (
        "http://localhost:9000/jwks",
        "http://localhost:9000/",
        AUDIENCE,
    )


@pytest.mark.parametrize(
    "environment,issuer",
    [
        ("production", "ftp://issuer.example.test/"),
        ("development", "ftp://localhost:9000/"),
    ],
)
def test_unsupported_issuer_schemes_are_rejected_in_every_environment(
    monkeypatch, environment, issuer
):
    monkeypatch.setenv("FINANCE_HELPER_ENV", environment)
    monkeypatch.setenv("FINANCE_HELPER_AUTH_JWKS_URL", "https://issuer.example.test/jwks")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_ISSUER", issuer)
    monkeypatch.setenv("FINANCE_HELPER_AUTH_AUDIENCE", AUDIENCE)

    with pytest.raises(HTTPException) as raised:
        identity._auth_configuration()

    assert raised.value.status_code == 503
    assert raised.value.detail == "Authentication configuration is invalid."


def test_supabase_project_url_derives_exact_issuer_and_asymmetric_jwks(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    monkeypatch.setenv("FINANCE_HELPER_SUPABASE_URL", "https://synthetic-project.supabase.co")
    monkeypatch.delenv("FINANCE_HELPER_SUPABASE_AUDIENCE", raising=False)
    for key in (
        "FINANCE_HELPER_AUTH_JWKS_URL",
        "FINANCE_HELPER_AUTH_ISSUER",
        "FINANCE_HELPER_AUTH_AUDIENCE",
    ):
        monkeypatch.delenv(key, raising=False)

    assert identity._auth_configuration() == (
        "https://synthetic-project.supabase.co/auth/v1/.well-known/jwks.json",
        "https://synthetic-project.supabase.co/auth/v1",
        "authenticated",
    )


def test_explicit_supabase_audience_is_respected(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    monkeypatch.setenv("FINANCE_HELPER_SUPABASE_URL", "https://synthetic-project.supabase.co")
    monkeypatch.setenv("FINANCE_HELPER_SUPABASE_AUDIENCE", "finance-helper-api")
    for key in (
        "FINANCE_HELPER_AUTH_JWKS_URL",
        "FINANCE_HELPER_AUTH_ISSUER",
        "FINANCE_HELPER_AUTH_AUDIENCE",
    ):
        monkeypatch.delenv(key, raising=False)

    assert identity._auth_configuration()[2] == "finance-helper-api"


@pytest.mark.parametrize(
    "url",
    [
        "http://synthetic-project.supabase.co",
        "https://user:pass@synthetic-project.supabase.co",
        "https://synthetic-project.supabase.co/extra-path",
        "https://synthetic-project.supabase.co?redirect=attacker",
        "https://synthetic-project.supabase.co#fragment",
    ],
)
def test_supabase_project_url_rejects_unsafe_or_ambiguous_origins(monkeypatch, url):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    monkeypatch.setenv("FINANCE_HELPER_SUPABASE_URL", url)
    for key in (
        "FINANCE_HELPER_AUTH_JWKS_URL",
        "FINANCE_HELPER_AUTH_ISSUER",
        "FINANCE_HELPER_AUTH_AUDIENCE",
    ):
        monkeypatch.delenv(key, raising=False)

    with pytest.raises(HTTPException) as raised:
        identity._auth_configuration()
    assert raised.value.status_code == 503
    assert raised.value.detail == "Authentication configuration is invalid."


def test_partial_generic_oidc_configuration_does_not_fall_back_to_supabase(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    monkeypatch.setenv("FINANCE_HELPER_SUPABASE_URL", "https://synthetic-project.supabase.co")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_ISSUER", "https://wrong-issuer.example.test/")

    monkeypatch.delenv("FINANCE_HELPER_AUTH_JWKS_URL", raising=False)
    monkeypatch.delenv("FINANCE_HELPER_AUTH_AUDIENCE", raising=False)

    with pytest.raises(HTTPException) as raised:
        identity._auth_configuration()
    assert raised.value.status_code == 503
    assert raised.value.detail == "Authentication is not configured."

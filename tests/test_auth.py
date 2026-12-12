from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from backend.app.auth import identity
from backend.app.api.routes import auth as auth_routes
from backend.app.main import app

client = TestClient(app)


@pytest.fixture
def rsa_keys(monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()

    class FakeJwksClient:
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=public_key)

    monkeypatch.setattr(identity, "_jwks_client", lambda url: FakeJwksClient())
    monkeypatch.setenv("FINANCE_HELPER_AUTH_JWKS_URL", "https://identity.example/.well-known/jwks.json")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_ISSUER", "https://identity.example/")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_AUDIENCE", "finance-helper-api")
    return private_key


def make_token(private_key, **overrides):
    now = datetime.now(timezone.utc)
    claims = {
        "sub": "provider-subject-123",
        "iss": "https://identity.example/",
        "aud": "finance-helper-api",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    claims.update(overrides)
    return jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": "test-key"})


def test_logout_revokes_the_current_access_token(rsa_keys):
    token = make_token(rsa_keys)
    headers = {"Authorization": f"Bearer {token}"}

    logout_response = client.post("/api/v1/auth/logout", headers=headers)
    session_response = client.get("/api/v1/auth/session", headers=headers)

    assert logout_response.status_code == 200
    assert logout_response.json() == {"logged_out": True}
    assert session_response.status_code == 401
    assert session_response.json()["detail"] == "Invalid or expired access token."


def test_verified_identity_contains_only_a_one_way_token_fingerprint(rsa_keys):
    token = make_token(rsa_keys)
    verified = identity.verify_access_token(token)

    assert verified.token_fingerprint
    assert verified.token_fingerprint != token
    assert len(verified.token_fingerprint) == 64
    assert verified.expires_at > int(datetime.now(timezone.utc).timestamp())


def test_token_revocation_store_outage_fails_closed(rsa_keys, monkeypatch):
    class UnavailableRevocationStore:
        async def is_revoked(self, fingerprint):
            raise RuntimeError("private redis connection details")

    monkeypatch.setattr(app.state, "token_revocation_store", UnavailableRevocationStore(), raising=False)
    token = make_token(rsa_keys)
    response = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Token revocation protection is temporarily unavailable."
    assert "private redis" not in response.text


def test_session_endpoint_requires_bearer_token(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_AUTH_JWKS_URL", "https://identity.example/jwks")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_ISSUER", "https://identity.example/")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_AUDIENCE", "finance-helper-api")

    response = client.get("/api/v1/auth/session")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_session_endpoint_fails_closed_when_provider_is_not_configured(monkeypatch):
    monkeypatch.delenv("FINANCE_HELPER_AUTH_JWKS_URL", raising=False)
    monkeypatch.delenv("FINANCE_HELPER_AUTH_ISSUER", raising=False)
    monkeypatch.delenv("FINANCE_HELPER_AUTH_AUDIENCE", raising=False)

    response = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": "Bearer syntactically.valid.but.untrusted"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Authentication is not configured."


def test_valid_signed_access_token_is_verified(rsa_keys):
    token = make_token(rsa_keys)

    response = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {"authenticated": True}


@pytest.mark.parametrize(
    "claim_override",
    [
        {"iss": "https://attacker.example/"},
        {"aud": "different-api"},
        {"exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        {"sub": ""},
    ],
)
def test_invalid_claims_are_rejected(rsa_keys, claim_override):
    token = make_token(rsa_keys, **claim_override)

    response = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired access token."


def test_unsigned_token_is_rejected(monkeypatch, rsa_keys):
    token = jwt.encode(
        {"sub": "provider-subject-123", "iss": "https://identity.example/", "aud": "finance-helper-api"},
        key="",
        algorithm="none",
        headers={"kid": "test-key"},
    )

    response = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_identity_configuration_rejects_plain_http_in_production(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_JWKS_URL", "http://identity.example/jwks")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_ISSUER", "http://identity.example/")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_AUDIENCE", "finance-helper-api")

    with pytest.raises(Exception) as raised:
        identity.verify_access_token("not-a-jwt")

    assert getattr(raised.value, "status_code", None) == 503



@pytest.mark.parametrize(
    "claim_override",
    [
        pytest.param(
            {"nbf": datetime.now(timezone.utc) + timedelta(minutes=2)},
            id="not-before-in-future",
        ),
        pytest.param({"sub": "s" * 256}, id="subject-too-long"),
    ],
)
def test_tokens_with_invalid_temporal_or_subject_bounds_are_rejected(
    rsa_keys, claim_override
):
    token = make_token(rsa_keys, **claim_override)

    response = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired access token."


def test_token_missing_required_expiration_is_rejected(rsa_keys):
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "provider-subject-123",
            "iss": "https://identity.example/",
            "aud": "finance-helper-api",
            "iat": now,
        },
        rsa_keys,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )

    response = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired access token."


def test_token_missing_issued_at_is_rejected(rsa_keys):
    token = jwt.encode(
        {
            "sub": "provider-subject-123",
            "iss": "https://identity.example/",
            "aud": "finance-helper-api",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        rsa_keys,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )

    response = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired access token."


def test_token_without_key_id_is_rejected(rsa_keys):
    token = jwt.encode(
        {
            "sub": "provider-subject-123",
            "iss": "https://identity.example/",
            "aud": "finance-helper-api",
            "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        rsa_keys,
        algorithm="RS256",
    )

    response = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired access token."

@pytest.mark.parametrize(
    "untrusted_header",
    [
        pytest.param({"jku": "https://attacker.example/jwks"}, id="jku"),
        pytest.param({"x5u": "https://attacker.example/cert"}, id="x5u"),
        pytest.param({"crit": ["unrecognized-extension"]}, id="critical-header"),
    ],
)
def test_token_cannot_select_external_key_material(rsa_keys, untrusted_header):
    now = datetime.now(timezone.utc)
    claims = {
        "sub": "provider-subject-123",
        "iss": "https://identity.example/",
        "aud": "finance-helper-api",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    token = jwt.encode(
        claims,
        rsa_keys,
        algorithm="RS256",
        headers={"kid": "test-key", **untrusted_header},
    )

    response = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired access token."


def test_jwks_transport_outage_returns_generic_service_unavailable(rsa_keys, monkeypatch):
    token = make_token(rsa_keys)

    class UnavailableJwksClient:
        def get_signing_key_from_jwt(self, supplied_token):
            raise identity.PyJWKClientConnectionError("private upstream connection details")

    monkeypatch.setattr(identity, "_jwks_client", lambda url: UnavailableJwksClient())

    response = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Authentication provider is temporarily unavailable."
    assert "private upstream" not in response.text


def test_unknown_jwks_key_remains_an_unauthorized_token(rsa_keys, monkeypatch):
    token = make_token(rsa_keys)

    class UnknownKeyJwksClient:
        def get_signing_key_from_jwt(self, supplied_token):
            raise identity.PyJWKClientError("unknown signing key")

    monkeypatch.setattr(identity, "_jwks_client", lambda url: UnknownKeyJwksClient())

    response = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired access token."
    assert "unknown signing key" not in response.text



@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/auth/organizations",
        "/api/v1/auth/organizations/00000000-0000-4000-8000-000000000001/members",
    ],
)
def test_organization_directory_is_disabled_outside_development_before_pool_access(
    rsa_keys, monkeypatch, path
):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    token = make_token(rsa_keys)

    class AllowRateLimit:
        async def check(self, scope, *, client_host, limit, window_seconds):
            return SimpleNamespace(allowed=True, retry_after_seconds=0)

    monkeypatch.setattr(app.state, "rate_limiter", AllowRateLimit(), raising=False)

    def unexpected_pool_access(request):
        raise AssertionError("database pool must not be accessed outside the development POC")

    monkeypatch.setattr(auth_routes, "_pool_or_503", unexpected_pool_access)

    response = client.get(
        path,
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == (
        "Organization directory is disabled outside the development POC."
    )



def test_oversized_bearer_token_is_rejected_before_provider_access(monkeypatch):
    monkeypatch.delenv("FINANCE_HELPER_AUTH_JWKS_URL", raising=False)
    response = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": f"Bearer {'a' * (identity.MAX_ACCESS_TOKEN_LENGTH + 1)}"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired access token."


@pytest.mark.parametrize(
    "jwks_url,issuer",
    [
        pytest.param(
            "https://identity.example:99999/jwks",
            "https://identity.example/",
            id="out-of-range-jwks-port",
        ),
        pytest.param(
            "https://identity.example/jwks",
            "https://identity.example/?tenant=attacker",
            id="issuer-query-string",
        ),
        pytest.param(
            "https://user:password@identity.example/jwks",
            "https://identity.example/",
            id="jwks-userinfo",
        ),
        pytest.param(
            "https://[invalid-ipv6/jwks",
            "https://identity.example/",
            id="malformed-ipv6-host",
        ),
    ],
)
def test_malformed_provider_urls_fail_closed_without_server_error(
    monkeypatch, jwks_url, issuer
):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    monkeypatch.setenv("FINANCE_HELPER_AUTH_JWKS_URL", jwks_url)
    monkeypatch.setenv("FINANCE_HELPER_AUTH_ISSUER", issuer)
    monkeypatch.setenv("FINANCE_HELPER_AUTH_AUDIENCE", "finance-helper-api")

    with pytest.raises(Exception) as raised:
        identity.verify_access_token("not-a-jwt")

    assert getattr(raised.value, "status_code", None) == 503


def test_oversized_key_id_is_rejected(rsa_keys):
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "provider-subject-123",
            "iss": "https://identity.example/",
            "aud": "finance-helper-api",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        rsa_keys,
        algorithm="RS256",
        headers={"kid": "k" * (identity.MAX_KEY_ID_LENGTH + 1)},
    )

    response = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired access token."


def test_logout_revokes_only_the_token_fingerprint_and_session_rejects_it(rsa_keys, monkeypatch):
    import hashlib

    class RecordingRevocationStore:
        def __init__(self):
            self.revoked = set()
            self.recorded = None

        async def is_revoked(self, fingerprint):
            return fingerprint in self.revoked

        async def revoke(self, fingerprint, *, ttl_seconds):
            self.recorded = (fingerprint, ttl_seconds)
            self.revoked.add(fingerprint)

    store = RecordingRevocationStore()
    monkeypatch.setattr(app.state, "token_revocation_store", store, raising=False)
    token = make_token(rsa_keys)
    expected_fingerprint = hashlib.sha256(token.encode("utf-8")).hexdigest()

    response = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert store.recorded is not None
    fingerprint, ttl_seconds = store.recorded
    assert fingerprint == expected_fingerprint
    assert fingerprint != token
    assert 1 <= ttl_seconds <= 300
    assert token not in repr(store.recorded)

    after_logout = client.get(
        "/api/v1/auth/session",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert after_logout.status_code == 401
    assert after_logout.json()["detail"] == "Invalid or expired access token."


def test_logout_revocation_store_failure_fails_closed_without_leaking_details(rsa_keys, monkeypatch):
    class UnavailableRevocationStore:
        async def is_revoked(self, fingerprint):
            return False

        async def revoke(self, fingerprint, *, ttl_seconds):
            raise RuntimeError("private redis endpoint and credentials")

    monkeypatch.setattr(
        app.state, "token_revocation_store", UnavailableRevocationStore(), raising=False
    )
    token = make_token(rsa_keys)
    response = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Token revocation is temporarily unavailable."
    assert "private redis" not in response.text

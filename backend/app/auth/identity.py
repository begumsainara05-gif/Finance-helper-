"""Provider-neutral OIDC/JWKS access-token verification.

This module verifies cryptographic identity only. It does not establish an
internal user, organization membership, role or tenant authorization.
"""
from __future__ import annotations

import hashlib
import os
from functools import lru_cache
from urllib.parse import urlparse

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from jwt.exceptions import InvalidTokenError, PyJWKClientConnectionError, PyJWKClientError

from backend.app.auth.models import VerifiedIdentity
from backend.app.security.token_revocation import InMemoryTokenRevocationStore

bearer_scheme = HTTPBearer(auto_error=False)
ALLOWED_ALGORITHMS = ("RS256", "ES256")
CLOCK_SKEW_SECONDS = 30
MAX_ACCESS_TOKEN_LENGTH = 16 * 1024
MAX_JWKS_URL_LENGTH = 2048
MAX_ISSUER_LENGTH = 500
MAX_AUDIENCE_LENGTH = 255
MAX_KEY_ID_LENGTH = 256


def _supabase_auth_defaults() -> tuple[str, str, str] | None:
    """Derive public OIDC endpoints from an explicitly configured project URL.

    Supabase Auth's asymmetric-key JWKS endpoint and standard audience are
    documented provider values. This only constructs public URLs; it never
    accepts or handles a publishable, secret, service-role or database key.
    """
    raw_url = os.getenv("FINANCE_HELPER_SUPABASE_URL", "").strip()
    if not raw_url:
        return None
    try:
        parsed = urlparse(raw_url)
        parsed.port  # Force validation of malformed ports.
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication configuration is invalid.",
        ) from None

    environment = os.getenv("FINANCE_HELPER_ENV", "production").strip().lower()
    is_local_development = (
        environment == "development"
        and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        and parsed.scheme == "http"
    )
    if (
        parsed.scheme not in {"https", "http"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.params
        or parsed.query
        or parsed.fragment
        or (parsed.scheme != "https" and not is_local_development)
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication configuration is invalid.",
        )

    origin = f"{parsed.scheme}://{parsed.netloc}"
    issuer = f"{origin}/auth/v1"
    jwks_url = f"{issuer}/.well-known/jwks.json"
    audience = os.getenv("FINANCE_HELPER_SUPABASE_AUDIENCE", "authenticated").strip()
    return jwks_url, issuer, audience


def _auth_configuration() -> tuple[str, str, str]:
    jwks_url = os.getenv("FINANCE_HELPER_AUTH_JWKS_URL", "").strip()
    issuer = os.getenv("FINANCE_HELPER_AUTH_ISSUER", "").strip()
    audience = os.getenv("FINANCE_HELPER_AUTH_AUDIENCE", "").strip()

    # Explicit generic OIDC settings always win. If any are partially supplied,
    # fail closed rather than silently mixing them with provider-derived values.
    if not any((jwks_url, issuer, audience)):
        supabase_defaults = _supabase_auth_defaults()
        if supabase_defaults is not None:
            jwks_url, issuer, audience = supabase_defaults

    if not jwks_url or not issuer or not audience:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured.",
        )
    if (
        len(jwks_url) > MAX_JWKS_URL_LENGTH
        or len(issuer) > MAX_ISSUER_LENGTH
        or len(audience) > MAX_AUDIENCE_LENGTH
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication configuration is invalid.",
        )

    try:
        parsed = urlparse(jwks_url)
        issuer_url = urlparse(issuer)
        jwks_hostname = parsed.hostname
        issuer_hostname = issuer_url.hostname
        parsed.port
        issuer_url.port
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication configuration is invalid.",
        ) from None

    is_local_development = (
        os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() == "development"
        and jwks_hostname in {"localhost", "127.0.0.1", "::1"}
    )
    issuer_is_local_development = (
        os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() == "development"
        and issuer_hostname in {"localhost", "127.0.0.1", "::1"}
    )
    if (
        parsed.scheme not in {"https", "http"}
        or not jwks_hostname or parsed.username or parsed.password or parsed.fragment
        or issuer_url.scheme not in {"https", "http"}
        or not issuer_hostname or issuer_url.username or issuer_url.password
        or issuer_url.query or issuer_url.fragment
        or (issuer_url.scheme != "https" and not issuer_is_local_development)
        or (parsed.scheme != "https" and not is_local_development)
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication configuration is invalid.",
        )
    return jwks_url, issuer, audience


@lru_cache(maxsize=4)
def _jwks_client(jwks_url: str) -> PyJWKClient:
    # The URL is deployment configuration, never user-controlled request input.
    return PyJWKClient(jwks_url, cache_jwk_set=True, lifespan=300, timeout=5)


def verify_access_token(token: str) -> VerifiedIdentity:
    """Verify a signed access token against configured issuer/audience/JWKS."""
    if not isinstance(token, str) or not token or len(token) > MAX_ACCESS_TOKEN_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    jwks_url, issuer, audience = _auth_configuration()
    try:
        header = jwt.get_unverified_header(token)
        algorithm = header.get("alg")
        if (
            algorithm not in ALLOWED_ALGORITHMS
            or not isinstance(header.get("kid"), str)
            or not header.get("kid")
            or len(header["kid"]) > MAX_KEY_ID_LENGTH
            or "crit" in header
            or "jku" in header
            or "x5u" in header
        ):
            raise InvalidTokenError("Unsupported token header.")

        signing_key = _jwks_client(jwks_url).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=[algorithm],
            issuer=issuer,
            audience=audience,
            leeway=CLOCK_SKEW_SECONDS,
            options={
                "require": ["exp", "iat", "iss", "aud", "sub"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_iss": True,
                "verify_aud": True,
                "verify_nbf": True,
            },
        )
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject.strip() or len(subject) > 255:
            raise InvalidTokenError("Invalid subject.")
        return VerifiedIdentity(
            subject=subject,
            issuer=issuer,
            token_fingerprint=hashlib.sha256(token.encode("utf-8")).hexdigest(),
            expires_at=int(claims["exp"]),
        )
    except PyJWKClientConnectionError as exc:
        # A provider/JWKS transport outage is an availability failure, not proof
        # that the caller supplied an invalid credential. Keep details private.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication provider is temporarily unavailable.",
        ) from exc
    except (InvalidTokenError, PyJWKClientError, ValueError, TypeError) as exc:
        # Do not leak token, claims, key IDs or provider response details.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


async def require_verified_identity(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> VerifiedIdentity:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer authentication is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    identity = verify_access_token(credentials.credentials)
    store = getattr(request.app.state, "token_revocation_store", None)
    if store is None and os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() == "development":
        store = InMemoryTokenRevocationStore()
        request.app.state.token_revocation_store = store
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Token revocation protection is not configured.",
        )
    try:
        revoked = await store.is_revoked(identity.token_fingerprint)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Token revocation protection is temporarily unavailable.",
        ) from None
    if revoked:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return identity

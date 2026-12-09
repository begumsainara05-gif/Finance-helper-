"""Development proof-of-concept verification for Supabase Auth access tokens.

This calls Supabase Auth's /user endpoint so the Auth service validates the token.
It does not grant organization access; every future tenant-owned API must also
check active organization membership and role before touching data.
"""
from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class SupabaseAuthConfigurationError(RuntimeError):
    pass


class SupabaseTokenError(ValueError):
    pass


def verify_supabase_access_token(access_token: str) -> dict[str, str]:
    base_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    publishable_key = os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip()

    if not base_url or not publishable_key:
        raise SupabaseAuthConfigurationError(
            "SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY must be configured."
        )

    if not (
        base_url.startswith("https://")
        or base_url.startswith("http://127.0.0.1:")
        or base_url.startswith("http://localhost:")
    ):
        raise SupabaseAuthConfigurationError(
            "SUPABASE_URL must use HTTPS (HTTP is allowed only for local development)."
        )

    request = Request(
        f"{base_url}/auth/v1/user",
        headers={
            "apikey": publishable_key,
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        },
        method="GET",
    )

    try:
        with urlopen(request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        if exc.code in (400, 401, 403):
            raise SupabaseTokenError("Supabase rejected the access token.") from exc
        raise SupabaseAuthConfigurationError(
            f"Supabase Auth verification returned HTTP {exc.code}."
        ) from exc
    except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise SupabaseAuthConfigurationError(
            "Supabase Auth could not be reached or returned an invalid response."
        ) from exc

    user_id = payload.get("id") if isinstance(payload, dict) else None
    if not isinstance(user_id, str) or not user_id:
        raise SupabaseTokenError("Supabase returned no valid user identity.")

    return {
        "user_id": user_id,
        "email": payload.get("email", "") if isinstance(payload.get("email", ""), str) else "",
    }

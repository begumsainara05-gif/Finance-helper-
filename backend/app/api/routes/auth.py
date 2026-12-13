"""Verified identity status and restricted organization directory endpoints."""
import time
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from psycopg import Error as PsycopgError
from psycopg_pool import AsyncConnectionPool, PoolClosed, PoolTimeout, TooManyRequests

from backend.app.auth.identity import VerifiedIdentity, require_verified_identity
from backend.app.auth.repository import (
    get_active_membership,
    list_active_memberships,
    list_active_organization_members,
    resolve_internal_user_id,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


def _require_development_poc() -> None:
    import os

    if os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() != "development":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Organization directory is disabled outside the development POC.",
        )


def _pool_or_503(request: Request) -> AsyncConnectionPool:
    pool = getattr(request.app.state, "postgres_pool", None)
    if not isinstance(pool, AsyncConnectionPool):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Organization directory data access is not configured.",
        )
    return pool


async def _resolve_user(pool: AsyncConnectionPool, identity: VerifiedIdentity) -> str:
    try:
        user_id = await resolve_internal_user_id(pool, identity)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail="Verified identity is invalid.") from exc
    if user_id is None:
        raise HTTPException(
            status_code=403,
            detail="This verified identity is not linked to a Finance Helper account.",
        )
    return user_id


@router.post("/logout", summary="Revoke the current access token")
async def logout(
    request: Request,
    identity: VerifiedIdentity = Depends(require_verified_identity),
) -> dict[str, bool]:
    store = getattr(request.app.state, "token_revocation_store", None)
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Token revocation protection is not configured.",
        )
    ttl_seconds = max(1, identity.expires_at - int(time.time()))
    try:
        await store.revoke(identity.token_fingerprint, ttl_seconds=ttl_seconds)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Token revocation is temporarily unavailable.",
        ) from None
    return {"logged_out": True}


@router.get("/session", summary="Verify the current access-token identity")
async def verify_session(
    identity: VerifiedIdentity = Depends(require_verified_identity),
) -> dict[str, bool]:
    # Cryptographic verification only; account mapping and membership are separate.
    return {"authenticated": True}


@router.get("/organizations", summary="List organizations linked to the verified account")
async def list_organizations(
    request: Request,
    identity: VerifiedIdentity = Depends(require_verified_identity),
) -> dict:
    _require_development_poc()
    pool = _pool_or_503(request)
    try:
        user_id = await _resolve_user(pool, identity)
        memberships = await list_active_memberships(pool, internal_user_id=user_id)
    except (PsycopgError, PoolClosed, PoolTimeout, TooManyRequests) as exc:
        raise HTTPException(
            status_code=503,
            detail="Organization directory is temporarily unavailable.",
        ) from exc
    return {
        "items": [
            {
                "id": item.organization_id,
                "name": item.organization_name,
                "role": item.role,
            }
            for item in memberships
        ]
    }


@router.get(
    "/organizations/{organization_id}/members",
    summary="List active member identifiers for an owner/admin",
)
async def list_organization_members(
    organization_id: UUID,
    request: Request,
    identity: VerifiedIdentity = Depends(require_verified_identity),
) -> dict:
    _require_development_poc()
    pool = _pool_or_503(request)
    try:
        user_id = await _resolve_user(pool, identity)
        membership = await get_active_membership(
            pool, internal_user_id=user_id, organization_id=str(organization_id)
        )
    except (PsycopgError, PoolClosed, PoolTimeout, TooManyRequests) as exc:
        raise HTTPException(
            status_code=503,
            detail="Organization member directory is temporarily unavailable.",
        ) from exc
    if membership is None:
        raise HTTPException(status_code=403, detail="Organization access is not authorized.")
    if membership.role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403,
            detail="Only organization owners and admins can view the member directory.",
        )
    try:
        members = await list_active_organization_members(
            pool, internal_user_id=user_id, organization_id=str(organization_id)
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail="Organization selection is invalid.") from exc
    except (PsycopgError, PoolClosed, PoolTimeout, TooManyRequests) as exc:
        raise HTTPException(
            status_code=503,
            detail="Organization member directory is temporarily unavailable.",
        ) from exc
    return {
        "items": [
            {
                "user_id": item.user_id,
                "role": item.role,
                "label": f"{item.role.title()} · {item.user_id[-6:]}",
            }
            for item in members
        ]
    }

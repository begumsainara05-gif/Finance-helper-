"""FastAPI dependency for fail-closed, same-transaction tenant authorization.

This dependency is infrastructure only until a production database/provider is
selected and the POC schema is replaced with reviewed production migrations.
Routes must choose permissions in server code; organization ID is only a
requested target and is always checked against current database membership.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
import os
from typing import Callable

from fastapi import Depends, Header, HTTPException, Request, status
from psycopg import Error as PsycopgError
from psycopg_pool import AsyncConnectionPool, PoolClosed, PoolTimeout, TooManyRequests

from backend.app.auth.authorization import (
    ALLOWED_PERMISSIONS,
    ActiveMembershipRequiredError,
    AuthorizedTenantContext,
    IdentityNotMappedError,
    PermissionDeniedError,
    authorized_tenant_transaction,
)
from backend.app.auth.identity import require_verified_identity
from backend.app.auth.models import VerifiedIdentity


def require_authorized_tenant(
    required_permission: str,
) -> Callable[..., AsyncIterator[AuthorizedTenantContext]]:
    """Build a route dependency with a fixed, server-selected permission.

    Never pass a permission chosen by a request parameter, header or token claim.
    The X-Organization-ID header selects the organization the user is asking to
    access; the transaction helper independently verifies active membership and
    role permission before yielding the connection.
    """
    if required_permission not in ALLOWED_PERMISSIONS:
        raise ValueError("required_permission must be a supported server permission")

    async def dependency(
        request: Request,
        organization_id: str = Header(..., alias="X-Organization-ID"),
        identity: VerifiedIdentity = Depends(require_verified_identity),
    ) -> AsyncIterator[AuthorizedTenantContext]:
        # Every tenant-scoped persistence route is part of the synthetic POC.
        # Reject non-development deployments before inspecting or opening a DB pool.
        if os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() != "development":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Tenant persistence is disabled outside the development POC.",
            )

        pool = getattr(request.app.state, "postgres_pool", None)
        if not isinstance(pool, AsyncConnectionPool):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Tenant data access is not configured.",
            )

        transaction = authorized_tenant_transaction(
            pool,
            identity=identity,
            organization_id=organization_id,
            required_permission=required_permission,
        )
        try:
            context = await transaction.__aenter__()
        except (
            IdentityNotMappedError,
            ActiveMembershipRequiredError,
            PermissionDeniedError,
        ) as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Organization access is not authorized.",
            ) from exc
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The organization selection is invalid.",
            ) from exc
        except (PsycopgError, PoolClosed, PoolTimeout, TooManyRequests) as exc:
            # Do not expose DSNs, SQL, provider details or database error messages.
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Tenant data access is temporarily unavailable.",
            ) from exc

        try:
            yield context
        except GeneratorExit:
            # FastAPI closes a successfully completed dependency generator.
            # Treat that lifecycle close as normal completion, not a failed request.
            await transaction.__aexit__(None, None, None)
            raise
        except BaseException as exc:
            await transaction.__aexit__(type(exc), exc, exc.__traceback__)
            raise
        else:
            await transaction.__aexit__(None, None, None)

    # Expose the fixed server-side permission for route-inventory tests and
    # security tooling. The request can never override this attribute.
    setattr(dependency, "required_permission", required_permission)
    return dependency

"""Same-transaction identity, membership and permission gate for tenant work.

This is currently exercised only against the synthetic PostgreSQL POC schema.
A protected operation must execute its SQL using the yielded connection before
leaving this context manager, so the authorization check and data operation
share one transaction and transaction-local RLS context.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import AsyncIterator
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from backend.app.auth.models import VerifiedIdentity


ALLOWED_PERMISSIONS = frozenset(
    {
        "org.members.manage",
        "clients.read",
        "clients.manage",
        "reconciliation.read",
        "reconciliation.run",
        "imports.create",
        "imports.manage",
        "exceptions.read",
        "exceptions.review",
        "audit.read",
    }
)


class IdentityNotMappedError(PermissionError):
    """The verified external identity has no internal Finance Helper account."""


class ActiveMembershipRequiredError(PermissionError):
    """The resolved user has no active membership in the requested organization."""


class PermissionDeniedError(PermissionError):
    """The active membership role does not grant the requested operation."""


@dataclass(frozen=True)
class AuthorizedTenantContext:
    internal_user_id: str
    organization_id: str
    role: str
    connection: AsyncConnection


def _canonical_uuid(value: str, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a server-derived UUID string")
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError(f"{field} must be a valid UUID") from exc


def _verified_claims(identity: VerifiedIdentity) -> tuple[str, str]:
    if not isinstance(identity, VerifiedIdentity):
        raise TypeError("identity must come from verified access-token validation")
    issuer, subject = identity.issuer, identity.subject
    if (
        not isinstance(issuer, str)
        or not issuer.startswith("https://")
        or len(issuer) > 500
        or not isinstance(subject, str)
        or not subject.strip()
        or len(subject) > 255
    ):
        raise ValueError("verified identity is invalid")
    return issuer, subject


@asynccontextmanager
async def authorized_tenant_transaction(
    pool: AsyncConnectionPool,
    *,
    identity: VerifiedIdentity,
    organization_id: str,
    required_permission: str,
) -> AsyncIterator[AuthorizedTenantContext]:
    """Authorize a protected tenant operation and yield its scoped transaction.

    The verified issuer+subject is resolved under the restricted resolver role.
    The transaction then switches to the least-privilege application role,
    establishes server-derived tenant context, re-checks active membership and
    checks the database permission catalog. The caller's protected SQL must use
    this same yielded connection and remain inside the context manager.
    """
    issuer, subject = _verified_claims(identity)
    org_id = _canonical_uuid(organization_id, "organization_id")
    if required_permission not in ALLOWED_PERMISSIONS:
        raise ValueError("unsupported permission")

    async with pool.connection() as connection:
        async with connection.transaction():
            # Phase 1: resolve only the exact identity already verified by FastAPI.
            await connection.execute("SET LOCAL ROLE finance_helper_identity_resolver")
            await connection.execute(
                "SELECT set_config('app.verified_issuer', %s, true), "
                "set_config('app.verified_subject', %s, true)",
                (issuer, subject),
            )
            cursor = await connection.execute(
                """
                SELECT user_id::text
                FROM finance_helper_poc.external_identities
                WHERE issuer = %s AND subject = %s
                """,
                (issuer, subject),
            )
            mapped_rows = await cursor.fetchall()
            if not mapped_rows:
                raise IdentityNotMappedError("No internal account is linked to this identity.")
            if len(mapped_rows) != 1:
                raise RuntimeError("identity uniqueness invariant was violated")
            internal_user_id = _canonical_uuid(mapped_rows[0][0], "internal_user_id")

            # Clear verified provider claims before switching to the ordinary
            # application role; only the resolved internal user/org context remains.
            await connection.execute(
                "SELECT set_config('app.verified_issuer', '', true), "
                "set_config('app.verified_subject', '', true)"
            )

            # Phase 2: switch directly to the ordinary RLS-enforced application
            # role using transaction-local state only. Avoid RESET ROLE / session-
            # scoped SET so this transaction remains safe behind transaction poolers.
            # The deployment login principal must be explicitly granted membership
            # in both non-login roles; that runtime role is not created by this POC.
            await connection.execute("SET LOCAL ROLE finance_helper_app")
            await connection.execute(
                "SELECT set_config('app.current_user_id', %s, true), "
                "set_config('app.current_organization_id', %s, true)",
                (internal_user_id, org_id),
            )

            cursor = await connection.execute(
                """
                SELECT membership.role
                FROM finance_helper_poc.memberships AS membership
                JOIN finance_helper_poc.organizations AS organization
                  ON organization.id = membership.organization_id
                 AND organization.status = 'active'
                WHERE membership.user_id = %s
                  AND membership.organization_id = %s
                  AND membership.status = 'active'
                """,
                (internal_user_id, org_id),
            )
            membership = await cursor.fetchone()
            if membership is None:
                raise ActiveMembershipRequiredError(
                    "An active organization membership is required."
                )

            cursor = await connection.execute(
                "SELECT finance_helper_poc.has_permission(%s)",
                (required_permission,),
            )
            permission_row = await cursor.fetchone()
            if permission_row is None or permission_row[0] is not True:
                raise PermissionDeniedError("The organization role cannot perform this action.")

            yield AuthorizedTenantContext(
                internal_user_id=internal_user_id,
                organization_id=org_id,
                role=membership[0],
                connection=connection,
            )

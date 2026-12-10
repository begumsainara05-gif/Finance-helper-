"""Restricted server-side identity and organization-membership lookups.

These functions require the dedicated non-login PostgreSQL resolver role.
They accept only VerifiedIdentity values produced by cryptographic token
verification; never construct these values from browser-supplied claims.
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

from backend.app.auth.models import VerifiedIdentity


@dataclass(frozen=True)
class OrganizationMembership:
    organization_id: str
    organization_name: str
    role: str


def _validate_verified_identity(identity: VerifiedIdentity) -> tuple[str, str]:
    if not isinstance(identity, VerifiedIdentity):
        raise TypeError("identity must be produced by verified access-token validation")
    issuer = identity.issuer
    subject = identity.subject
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


def _canonical_user_id(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("internal user ID must be a server-resolved UUID")
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("internal user ID must be a valid UUID") from exc


async def resolve_internal_user_id(
    pool: AsyncConnectionPool,
    identity: VerifiedIdentity,
) -> str | None:
    """Resolve exact verified issuer+subject; return no provider data to callers."""
    issuer, subject = _validate_verified_identity(identity)
    async with pool.connection() as connection:
        async with connection.transaction():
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
            rows = await cursor.fetchall()
            if len(rows) > 1:
                raise RuntimeError("identity uniqueness invariant was violated")
            return rows[0][0] if rows else None


async def list_active_memberships(
    pool: AsyncConnectionPool,
    *,
    internal_user_id: str,
) -> list[OrganizationMembership]:
    """List only active organizations for a server-resolved internal user ID."""
    user_id = _canonical_user_id(internal_user_id)
    async with pool.connection() as connection:
        async with connection.transaction():
            await connection.execute("SET LOCAL ROLE finance_helper_identity_resolver")
            await connection.execute(
                "SELECT set_config('app.current_user_id', %s, true)",
                (user_id,),
            )
            cursor = await connection.execute(
                """
                SELECT membership.organization_id::text, organization.name, membership.role
                FROM finance_helper_poc.memberships AS membership
                JOIN finance_helper_poc.organizations AS organization
                  ON organization.id = membership.organization_id
                WHERE membership.user_id = %s
                  AND membership.status = 'active'
                ORDER BY organization.name, membership.organization_id
                """,
                (user_id,),
            )
            rows = await cursor.fetchall()
            return [
                OrganizationMembership(
                    organization_id=row[0],
                    organization_name=row[1],
                    role=row[2],
                )
                for row in rows
            ]


async def get_active_membership(
    pool: AsyncConnectionPool,
    *,
    internal_user_id: str,
    organization_id: str,
) -> OrganizationMembership | None:
    """Check one requested organization against current active membership."""
    org_id = _canonical_user_id(organization_id)
    memberships = await list_active_memberships(
        pool,
        internal_user_id=internal_user_id,
    )
    return next(
        (membership for membership in memberships if membership.organization_id == org_id),
        None,
    )


@dataclass(frozen=True)
class OrganizationMember:
    user_id: str
    role: str


async def list_active_organization_members(
    pool: AsyncConnectionPool,
    *,
    internal_user_id: str,
    organization_id: str,
) -> list[OrganizationMember]:
    """List active member IDs/roles only when caller is owner/admin in that organization."""
    user_id = _canonical_user_id(internal_user_id)
    org_id = _canonical_user_id(organization_id)
    async with pool.connection() as connection:
        async with connection.transaction():
            await connection.execute("SET LOCAL ROLE finance_helper_identity_resolver")
            await connection.execute(
                "SELECT set_config('app.current_user_id', %s, true), "
                "set_config('app.current_organization_id', %s, true)",
                (user_id, org_id),
            )
            cursor = await connection.execute(
                """
                SELECT user_id::text, role
                FROM finance_helper_poc.memberships
                WHERE organization_id = %s AND status = 'active'
                ORDER BY role, user_id
                """,
                (org_id,),
            )
            return [OrganizationMember(user_id=row[0], role=row[1]) for row in await cursor.fetchall()]


async def list_active_organization_members(
    pool: AsyncConnectionPool,
    *,
    internal_user_id: str,
    organization_id: str,
) -> list[OrganizationMember]:
    """List active member IDs/roles only when caller is owner/admin in that org."""
    user_id = _canonical_user_id(internal_user_id)
    org_id = _canonical_user_id(organization_id)
    async with pool.connection() as connection:
        async with connection.transaction():
            await connection.execute("SET LOCAL ROLE finance_helper_identity_resolver")
            await connection.execute(
                "SELECT set_config('app.current_user_id', %s, true), "
                "set_config('app.current_organization_id', %s, true)",
                (user_id, org_id),
            )
            cursor = await connection.execute(
                """
                SELECT user_id::text, role
                FROM finance_helper_poc.memberships
                WHERE organization_id = %s AND status = 'active'
                ORDER BY role, user_id
                """,
                (org_id,),
            )
            return [
                OrganizationMember(user_id=row[0], role=row[1])
                for row in await cursor.fetchall()
            ]

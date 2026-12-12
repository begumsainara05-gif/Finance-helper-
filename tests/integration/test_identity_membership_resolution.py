"""Real PostgreSQL tests for restricted identity and membership resolution."""
from __future__ import annotations

import asyncio
import os

import psycopg
import pytest

from backend.app.auth.authorization import (
    ActiveMembershipRequiredError,
    PermissionDeniedError,
    authorized_tenant_transaction,
)
from backend.app.auth.models import VerifiedIdentity
from backend.app.auth.repository import (
    get_active_membership,
    list_active_memberships,
    list_active_organization_members,
    resolve_internal_user_id,
)
from backend.app.db.postgres import PostgresSettings, open_postgres_pool

ISSUER = "https://identity.example.test/"
ORG_A = "41000000-0000-4000-8000-000000000001"
ORG_B = "41000000-0000-4000-8000-000000000002"
USER_A = "42000000-0000-4000-8000-000000000001"
USER_B = "42000000-0000-4000-8000-000000000002"
USER_REVOKED = "42000000-0000-4000-8000-000000000003"


@pytest.fixture(scope="module")
def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.skip("DATABASE_URL is required for disposable PostgreSQL integration tests")
    return value


@pytest.fixture(scope="module", autouse=True)
def seed_identity_fixtures(database_url: str) -> None:
    """Seed only fabricated identity and organization records."""
    with psycopg.connect(database_url) as connection:
        with connection.transaction():
            connection.execute(
                """
                INSERT INTO finance_helper_poc.organizations (id, name)
                VALUES (%s, 'Resolver Organization A'), (%s, 'Resolver Organization B')
                ON CONFLICT (id) DO NOTHING
                """,
                (ORG_A, ORG_B),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.users (id)
                VALUES (%s), (%s), (%s)
                ON CONFLICT (id) DO NOTHING
                """,
                (USER_A, USER_B, USER_REVOKED),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.memberships
                    (organization_id, user_id, role, status)
                VALUES
                    (%s, %s, 'owner', 'active'),
                    (%s, %s, 'reviewer', 'active'),
                    (%s, %s, 'viewer', 'active'),
                    (%s, %s, 'admin', 'revoked')
                ON CONFLICT (organization_id, user_id)
                DO UPDATE SET role = EXCLUDED.role, status = EXCLUDED.status
                """,
                (ORG_A, USER_A, ORG_B, USER_A, ORG_B, USER_B, ORG_A, USER_REVOKED),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject)
                VALUES (%s, %s, 'resolver-user-a'),
                       (%s, %s, 'resolver-user-b'),
                       (%s, %s, 'resolver-revoked-user')
                ON CONFLICT (issuer, subject)
                DO UPDATE SET user_id = EXCLUDED.user_id
                """,
                (USER_A, ISSUER, USER_B, ISSUER, USER_REVOKED, ISSUER),
            )


async def _open_pool(database_url: str):
    return await open_postgres_pool(
        PostgresSettings(conninfo=database_url, min_size=1, max_size=3, timeout=5.0)
    )


def test_verified_identity_resolves_exact_internal_user(database_url: str) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            user_a, user_b, missing = await asyncio.gather(
                resolve_internal_user_id(pool, VerifiedIdentity("resolver-user-a", ISSUER)),
                resolve_internal_user_id(pool, VerifiedIdentity("resolver-user-b", ISSUER)),
                resolve_internal_user_id(pool, VerifiedIdentity("unknown-subject", ISSUER)),
            )
            assert user_a == USER_A
            assert user_b == USER_B
            assert missing is None
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_membership_listing_returns_only_active_organizations(database_url: str) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            memberships = await list_active_memberships(pool, internal_user_id=USER_A)
            assert [(item.organization_id, item.role) for item in memberships] == [
                (ORG_A, "owner"),
                (ORG_B, "reviewer"),
            ]
            assert await list_active_memberships(pool, internal_user_id=USER_REVOKED) == []
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_requested_organization_membership_is_not_inferred_from_another_tenant(database_url: str) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            allowed = await get_active_membership(
                pool, internal_user_id=USER_A, organization_id=ORG_B
            )
            denied = await get_active_membership(
                pool, internal_user_id=USER_B, organization_id=ORG_A
            )
            assert allowed is not None
            assert allowed.role == "reviewer"
            assert denied is None
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_repository_rejects_unverified_or_malformed_identity_and_user_id(database_url: str) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            with pytest.raises(TypeError):
                await resolve_internal_user_id(pool, {"subject": "resolver-user-a", "issuer": ISSUER})
            with pytest.raises(ValueError):
                await resolve_internal_user_id(pool, VerifiedIdentity("resolver-user-a", "http://identity.example.test/"))
            with pytest.raises(ValueError):
                await list_active_memberships(pool, internal_user_id="not-a-uuid")
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_membership_listing_hides_suspended_and_closed_organizations(database_url: str) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            with psycopg.connect(database_url) as connection:
                connection.execute(
                    "UPDATE finance_helper_poc.organizations SET status = 'suspended' WHERE id = %s",
                    (ORG_B,),
                )
            try:
                memberships = await list_active_memberships(pool, internal_user_id=USER_A)
                assert [(item.organization_id, item.role) for item in memberships] == [
                    (ORG_A, "owner"),
                ]
                assert await get_active_membership(
                    pool, internal_user_id=USER_A, organization_id=ORG_B
                ) is None
            finally:
                with psycopg.connect(database_url) as connection:
                    connection.execute(
                        "UPDATE finance_helper_poc.organizations SET status = 'active' WHERE id = %s",
                        (ORG_B,),
                    )

            with psycopg.connect(database_url) as connection:
                connection.execute(
                    "UPDATE finance_helper_poc.organizations SET status = 'closed' WHERE id = %s",
                    (ORG_B,),
                )
            try:
                memberships = await list_active_memberships(pool, internal_user_id=USER_A)
                assert [(item.organization_id, item.role) for item in memberships] == [
                    (ORG_A, "owner"),
                ]
            finally:
                with psycopg.connect(database_url) as connection:
                    connection.execute(
                        "UPDATE finance_helper_poc.organizations SET status = 'active' WHERE id = %s",
                        (ORG_B,),
                    )
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_member_directory_hides_members_when_organization_is_suspended_or_closed(
    database_url: str,
) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            for inactive_status in ("suspended", "closed"):
                with psycopg.connect(database_url) as connection:
                    connection.execute(
                        "UPDATE finance_helper_poc.organizations SET status = %s WHERE id = %s",
                        (inactive_status, ORG_A),
                    )
                try:
                    members = await list_active_organization_members(
                        pool,
                        internal_user_id=USER_A,
                        organization_id=ORG_A,
                    )
                    assert members == []
                finally:
                    with psycopg.connect(database_url) as connection:
                        connection.execute(
                            "UPDATE finance_helper_poc.organizations SET status = 'active' WHERE id = %s",
                            (ORG_A,),
                        )
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_member_directory_requires_current_owner_or_admin_membership(
    database_url: str,
) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            owner_members = await list_active_organization_members(
                pool, internal_user_id=USER_A, organization_id=ORG_A
            )
            assert {member.user_id for member in owner_members} == {USER_A}

            # USER_A is a reviewer in ORG_B, so must not enumerate its members.
            reviewer_members = await list_active_organization_members(
                pool, internal_user_id=USER_A, organization_id=ORG_B
            )
            assert reviewer_members == []

            # A revoked former admin must not retain directory access.
            revoked_admin_members = await list_active_organization_members(
                pool, internal_user_id=USER_REVOKED, organization_id=ORG_A
            )
            assert revoked_admin_members == []
        finally:
            await pool.close()

    asyncio.run(scenario())



def test_membership_revocation_blocks_the_next_protected_transaction(
    database_url: str,
) -> None:
    """A previously valid identity loses tenant access after membership revocation."""
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            identity = VerifiedIdentity("resolver-user-a", ISSUER)
            # Prove the synthetic account is initially authorized.
            async with authorized_tenant_transaction(
                pool,
                identity=identity,
                organization_id=ORG_A,
                required_permission="clients.read",
            ) as context:
                assert context.internal_user_id == USER_A
                assert context.role == "owner"

            with psycopg.connect(database_url) as connection:
                connection.execute(
                    """
                    UPDATE finance_helper_poc.memberships
                    SET status = 'revoked'
                    WHERE organization_id = %s AND user_id = %s
                    """,
                    (ORG_A, USER_A),
                )
            try:
                with pytest.raises(ActiveMembershipRequiredError):
                    async with authorized_tenant_transaction(
                        pool,
                        identity=identity,
                        organization_id=ORG_A,
                        required_permission="clients.read",
                    ):
                        pytest.fail("revoked membership unexpectedly authorized")
            finally:
                with psycopg.connect(database_url) as connection:
                    connection.execute(
                        """
                        UPDATE finance_helper_poc.memberships
                        SET status = 'active', role = 'owner'
                        WHERE organization_id = %s AND user_id = %s
                        """,
                        (ORG_A, USER_A),
                    )
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_role_demotion_blocks_previously_allowed_mutation(
    database_url: str,
) -> None:
    """Permission is recalculated from the current role on every new transaction."""
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            identity = VerifiedIdentity("resolver-user-a", ISSUER)
            with psycopg.connect(database_url) as connection:
                connection.execute(
                    """
                    UPDATE finance_helper_poc.memberships
                    SET role = 'viewer', status = 'active'
                    WHERE organization_id = %s AND user_id = %s
                    """,
                    (ORG_A, USER_A),
                )
            try:
                with pytest.raises(PermissionDeniedError):
                    async with authorized_tenant_transaction(
                        pool,
                        identity=identity,
                        organization_id=ORG_A,
                        required_permission="clients.manage",
                    ):
                        pytest.fail("viewer unexpectedly retained client mutation permission")
            finally:
                with psycopg.connect(database_url) as connection:
                    connection.execute(
                        """
                        UPDATE finance_helper_poc.memberships
                        SET role = 'owner', status = 'active'
                        WHERE organization_id = %s AND user_id = %s
                        """,
                        (ORG_A, USER_A),
                    )
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_role_from_another_organization_cannot_escalate_current_tenant(
    database_url: str,
) -> None:
    """An owner role in ORG_A does not transfer to reviewer membership in ORG_B."""
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            identity = VerifiedIdentity("resolver-user-a", ISSUER)
            with pytest.raises(PermissionDeniedError):
                async with authorized_tenant_transaction(
                    pool,
                    identity=identity,
                    organization_id=ORG_B,
                    required_permission="clients.manage",
                ):
                    pytest.fail("ORG_A owner privilege leaked into ORG_B")
        finally:
            await pool.close()

    asyncio.run(scenario())

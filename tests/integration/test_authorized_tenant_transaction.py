"""Integration tests for same-transaction tenant authorization."""
from __future__ import annotations

import asyncio
import os

import psycopg
import pytest
from fastapi import FastAPI, HTTPException
from starlette.requests import Request

from backend.app.auth.dependencies import require_authorized_tenant
from backend.app.auth.authorization import (
    ALLOWED_PERMISSIONS,
    ActiveMembershipRequiredError,
    IdentityNotMappedError,
    PermissionDeniedError,
    authorized_tenant_transaction,
)
from backend.app.auth.models import VerifiedIdentity
from backend.app.db.postgres import PostgresSettings, open_postgres_pool

ISSUER = "https://transaction-auth.example.test/"
ORG_A = "51000000-0000-4000-8000-000000000001"
ORG_B = "51000000-0000-4000-8000-000000000002"
USER_A = "52000000-0000-4000-8000-000000000001"
USER_B = "52000000-0000-4000-8000-000000000002"
USER_REVOKED = "52000000-0000-4000-8000-000000000003"
USER_ADMIN = "52000000-0000-4000-8000-000000000004"
USER_PREPARER = "52000000-0000-4000-8000-000000000005"
CLIENT_A = "53000000-0000-4000-8000-000000000001"
CLIENT_B = "53000000-0000-4000-8000-000000000002"


@pytest.fixture(scope="module")
def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.skip("DATABASE_URL is required for disposable PostgreSQL integration tests")
    return value


@pytest.fixture(scope="module", autouse=True)
def seed_authorization_fixtures(database_url: str) -> None:
    """Seed only fabricated identities, organizations, memberships and clients."""
    with psycopg.connect(database_url) as connection:
        with connection.transaction():
            connection.execute(
                """
                INSERT INTO finance_helper_poc.organizations (id, name)
                VALUES (%s, 'Atomic Authorization Org A'), (%s, 'Atomic Authorization Org B')
                ON CONFLICT (id) DO NOTHING
                """,
                (ORG_A, ORG_B),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.users (id)
                VALUES (%s), (%s), (%s), (%s), (%s)
                ON CONFLICT (id) DO NOTHING
                """,
                (USER_A, USER_B, USER_REVOKED, USER_ADMIN, USER_PREPARER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.memberships
                    (organization_id, user_id, role, status)
                VALUES
                    (%s, %s, 'owner', 'active'),
                    (%s, %s, 'reviewer', 'active'),
                    (%s, %s, 'viewer', 'active'),
                    (%s, %s, 'admin', 'revoked'),
                    (%s, %s, 'admin', 'active'),
                    (%s, %s, 'preparer', 'active')
                ON CONFLICT (organization_id, user_id)
                DO UPDATE SET role = EXCLUDED.role, status = EXCLUDED.status
                """,
                (ORG_A, USER_A, ORG_B, USER_A, ORG_B, USER_B, ORG_A, USER_REVOKED, ORG_B, USER_ADMIN, ORG_B, USER_PREPARER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.clients (id, organization_id, display_name)
                VALUES (%s, %s, 'Atomic Authorization Client A'),
                       (%s, %s, 'Atomic Authorization Client B')
                ON CONFLICT (id) DO NOTHING
                """,
                (CLIENT_A, ORG_A, CLIENT_B, ORG_B),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject)
                VALUES (%s, %s, 'atomic-user-a'),
                       (%s, %s, 'atomic-user-b'),
                       (%s, %s, 'atomic-revoked-user'),
                       (%s, %s, 'atomic-admin'),
                       (%s, %s, 'atomic-preparer')
                ON CONFLICT (issuer, subject)
                DO UPDATE SET user_id = EXCLUDED.user_id
                """,
                (USER_A, ISSUER, USER_B, ISSUER, USER_REVOKED, ISSUER, USER_ADMIN, ISSUER, USER_PREPARER, ISSUER),
            )


async def _open_pool(database_url: str):
    return await open_postgres_pool(
        PostgresSettings(conninfo=database_url, min_size=1, max_size=3, timeout=5.0)
    )


def test_authorized_transaction_scopes_read_to_verified_user_and_org(database_url: str) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity("atomic-user-a", ISSUER),
                organization_id=ORG_A,
                required_permission="clients.read",
            ) as context:
                cursor = await context.connection.execute(
                    "SELECT id::text FROM finance_helper_poc.clients ORDER BY id"
                )
                visible = [row[0] for row in await cursor.fetchall()]
                assert context.internal_user_id == USER_A
                assert context.organization_id == ORG_A
                assert context.role == "owner"
                role_cursor = await context.connection.execute(
                    "SELECT current_user, current_setting('app.current_user_id', true), "
                    "current_setting('app.current_organization_id', true)"
                )
                assert await role_cursor.fetchone() == ("finance_helper_app", USER_A, ORG_A)
                assert visible == [CLIENT_A]
                cursor = await context.connection.execute(
                    "SELECT current_setting('app.verified_issuer', true), "
                    "current_setting('app.verified_subject', true)"
                )
                assert await cursor.fetchone() == ("", "")
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_reviewer_can_review_but_cannot_create_imports(database_url: str) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity("atomic-user-a", ISSUER),
                organization_id=ORG_B,
                required_permission="exceptions.review",
            ) as context:
                assert context.role == "reviewer"

            with pytest.raises(PermissionDeniedError):
                async with authorized_tenant_transaction(
                    pool,
                    identity=VerifiedIdentity("atomic-user-a", ISSUER),
                    organization_id=ORG_B,
                    required_permission="imports.create",
                ):
                    pass
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_complete_role_permission_matrix_matches_server_authorization(database_url: str) -> None:
    role_cases = (
        (
            "owner",
            "atomic-user-a",
            ORG_A,
            set(ALLOWED_PERMISSIONS),
        ),
        (
            "admin",
            "atomic-admin",
            ORG_B,
            set(ALLOWED_PERMISSIONS),
        ),
        (
            "reviewer",
            "atomic-user-a",
            ORG_B,
            {"clients.read", "reconciliation.read", "exceptions.read", "exceptions.review"},
        ),
        (
            "preparer",
            "atomic-preparer",
            ORG_B,
            {"clients.read", "reconciliation.read", "reconciliation.run", "imports.create", "imports.manage"},
        ),
        (
            "viewer",
            "atomic-user-b",
            ORG_B,
            {"clients.read", "reconciliation.read", "exceptions.read"},
        ),
    )

    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            for expected_role, subject, organization_id, allowed in role_cases:
                for permission in sorted(ALLOWED_PERMISSIONS):
                    if permission in allowed:
                        async with authorized_tenant_transaction(
                            pool,
                            identity=VerifiedIdentity(subject, ISSUER),
                            organization_id=organization_id,
                            required_permission=permission,
                        ) as context:
                            assert context.role == expected_role
                    else:
                        with pytest.raises(PermissionDeniedError):
                            async with authorized_tenant_transaction(
                                pool,
                                identity=VerifiedIdentity(subject, ISSUER),
                                organization_id=organization_id,
                                required_permission=permission,
                            ):
                                pass
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_missing_or_revoked_membership_and_unmapped_identity_are_denied(database_url: str) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            with pytest.raises(ActiveMembershipRequiredError):
                async with authorized_tenant_transaction(
                    pool,
                    identity=VerifiedIdentity("atomic-user-b", ISSUER),
                    organization_id=ORG_A,
                    required_permission="clients.read",
                ):
                    pass

            with pytest.raises(ActiveMembershipRequiredError):
                async with authorized_tenant_transaction(
                    pool,
                    identity=VerifiedIdentity("atomic-revoked-user", ISSUER),
                    organization_id=ORG_A,
                    required_permission="clients.read",
                ):
                    pass

            with pytest.raises(IdentityNotMappedError):
                async with authorized_tenant_transaction(
                    pool,
                    identity=VerifiedIdentity("not-linked", ISSUER),
                    organization_id=ORG_A,
                    required_permission="clients.read",
                ):
                    pass
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_concurrent_authorized_transactions_do_not_cross_tenants(database_url: str) -> None:
    async def read_client(pool, subject: str, org_id: str) -> list[str]:
        async with authorized_tenant_transaction(
            pool,
            identity=VerifiedIdentity(subject, ISSUER),
            organization_id=org_id,
            required_permission="clients.read",
        ) as context:
            cursor = await context.connection.execute(
                "SELECT id::text FROM finance_helper_poc.clients ORDER BY id"
            )
            await asyncio.sleep(0.05)
            return [row[0] for row in await cursor.fetchall()]

    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            result_a, result_b = await asyncio.gather(
                read_client(pool, "atomic-user-a", ORG_A),
                read_client(pool, "atomic-user-b", ORG_B),
            )
            assert result_a == [CLIENT_A]
            assert result_b == [CLIENT_B]
        finally:
            await pool.close()

    asyncio.run(scenario())



def _request_with_pool(pool) -> Request:
    app = FastAPI()
    app.state.postgres_pool = pool
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/synthetic-protected-test",
        "raw_path": b"/synthetic-protected-test",
        "query_string": b"",
        "headers": [],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
        "app": app,
    }
    return Request(scope)


def test_fastapi_dependency_yields_only_authorized_same_transaction_connection(
    database_url: str,
) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            dependency = require_authorized_tenant("clients.read")
            generated = dependency(
                request=_request_with_pool(pool),
                organization_id=ORG_A,
                identity=VerifiedIdentity("atomic-user-a", ISSUER),
            )
            context = await anext(generated)
            assert context.internal_user_id == USER_A
            assert context.organization_id == ORG_A
            cursor = await context.connection.execute(
                "SELECT id::text FROM finance_helper_poc.clients ORDER BY id"
            )
            assert [row[0] for row in await cursor.fetchall()] == [CLIENT_A]
            # Closing a normally completed FastAPI dependency commits and releases
            # the same transaction; endpoint exceptions instead roll it back.
            await generated.aclose()
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_fastapi_dependency_maps_unmapped_identity_to_forbidden(
    database_url: str,
) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            dependency = require_authorized_tenant("clients.read")
            generated = dependency(
                request=_request_with_pool(pool),
                organization_id=ORG_A,
                identity=VerifiedIdentity("not-linked", ISSUER),
            )
            with pytest.raises(HTTPException) as raised:
                await anext(generated)
            assert raised.value.status_code == 403
            assert raised.value.detail == "Organization access is not authorized."
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_suspended_or_closed_organization_cannot_authorize_members(database_url: str) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            with psycopg.connect(database_url) as connection:
                connection.execute(
                    "UPDATE finance_helper_poc.organizations SET status = 'suspended' WHERE id = %s",
                    (ORG_A,),
                )
            try:
                with pytest.raises(ActiveMembershipRequiredError):
                    async with authorized_tenant_transaction(
                        pool,
                        identity=VerifiedIdentity("atomic-user-a", ISSUER),
                        organization_id=ORG_A,
                        required_permission="clients.read",
                    ):
                        pytest.fail("suspended organization must not yield an authorized context")
            finally:
                with psycopg.connect(database_url) as connection:
                    connection.execute(
                        "UPDATE finance_helper_poc.organizations SET status = 'active' WHERE id = %s",
                        (ORG_A,),
                    )

            with psycopg.connect(database_url) as connection:
                connection.execute(
                    "UPDATE finance_helper_poc.organizations SET status = 'closed' WHERE id = %s",
                    (ORG_A,),
                )
            try:
                with pytest.raises(ActiveMembershipRequiredError):
                    async with authorized_tenant_transaction(
                        pool,
                        identity=VerifiedIdentity("atomic-user-a", ISSUER),
                        organization_id=ORG_A,
                        required_permission="clients.read",
                    ):
                        pytest.fail("closed organization must not yield an authorized context")
            finally:
                with psycopg.connect(database_url) as connection:
                    connection.execute(
                        "UPDATE finance_helper_poc.organizations SET status = 'active' WHERE id = %s",
                        (ORG_A,),
                    )
        finally:
            await pool.close()

    asyncio.run(scenario())

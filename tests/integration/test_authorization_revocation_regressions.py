"""Regression tests for revocation, cross-tenant isolation and privileged boundaries.

All fixtures are fabricated and run only against the disposable PostgreSQL POC.
"""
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
from backend.app.db.postgres import PostgresSettings, open_postgres_pool

ISSUER = "https://authorization-regression.example.test/"
ORG_A = "71000000-0000-4000-8000-000000000001"
ORG_B = "71000000-0000-4000-8000-000000000002"
USER_A = "72000000-0000-4000-8000-000000000001"
USER_B = "72000000-0000-4000-8000-000000000002"
USER_VIEWER = "72000000-0000-4000-8000-000000000003"
CLIENT_A = "73000000-0000-4000-8000-000000000001"
CLIENT_B = "73000000-0000-4000-8000-000000000002"
IMPORT_A = "74000000-0000-4000-8000-000000000001"
IMPORT_B = "74000000-0000-4000-8000-000000000002"
FILE_A = "75000000-0000-4000-8000-000000000001"
FILE_B = "75000000-0000-4000-8000-000000000002"


@pytest.fixture(scope="module")
def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.skip("DATABASE_URL is required for disposable PostgreSQL integration tests")
    return value


@pytest.fixture(scope="module", autouse=True)
def seed_authorization_regression_fixtures(database_url: str) -> None:
    """Create deterministic, synthetic records in two isolated organizations."""
    with psycopg.connect(database_url) as connection:
        with connection.transaction():
            connection.execute(
                """
                INSERT INTO finance_helper_poc.organizations (id, name, status)
                VALUES (%s, 'Authorization Regression A', 'active'),
                       (%s, 'Authorization Regression B', 'active')
                ON CONFLICT (id) DO UPDATE SET status = 'active'
                """,
                (ORG_A, ORG_B),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.users (id)
                VALUES (%s), (%s), (%s)
                ON CONFLICT (id) DO NOTHING
                """,
                (USER_A, USER_B, USER_VIEWER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.memberships
                    (organization_id, user_id, role, status)
                VALUES (%s, %s, 'admin', 'active'),
                       (%s, %s, 'owner', 'active'),
                       (%s, %s, 'viewer', 'active')
                ON CONFLICT (organization_id, user_id)
                DO UPDATE SET role = EXCLUDED.role, status = 'active'
                """,
                (ORG_A, USER_A, ORG_B, USER_B, ORG_A, USER_VIEWER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject)
                VALUES (%s, %s, 'regression-admin-a'),
                       (%s, %s, 'regression-owner-b'),
                       (%s, %s, 'regression-viewer-a')
                ON CONFLICT (issuer, subject) DO UPDATE SET user_id = EXCLUDED.user_id
                """,
                (USER_A, ISSUER, USER_B, ISSUER, USER_VIEWER, ISSUER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.clients (id, organization_id, display_name)
                VALUES (%s, %s, 'Regression Client A'),
                       (%s, %s, 'Regression Client B')
                ON CONFLICT (id) DO NOTHING
                """,
                (CLIENT_A, ORG_A, CLIENT_B, ORG_B),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.source_files
                    (id, organization_id, client_id, storage_key, content_sha256,
                     byte_size, detected_content_type, scan_state)
                VALUES
                    (%s, %s, %s, 'synthetic/quarantine/regression-a.csv', %s, 128, 'text/csv', 'quarantined'),
                    (%s, %s, %s, 'synthetic/quarantine/regression-b.csv', %s, 128, 'text/csv', 'quarantined')
                ON CONFLICT (id) DO NOTHING
                """,
                (FILE_A, ORG_A, CLIENT_A, "a" * 64, FILE_B, ORG_B, CLIENT_B, "b" * 64),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.import_jobs
                    (id, organization_id, client_id, idempotency_key, status)
                VALUES (%s, %s, %s, 'regression-import-a', 'queued'),
                       (%s, %s, %s, 'regression-import-b', 'queued')
                ON CONFLICT (id) DO NOTHING
                """,
                (IMPORT_A, ORG_A, CLIENT_A, IMPORT_B, ORG_B, CLIENT_B),
            )


async def open_test_pool(database_url: str):
    return await open_postgres_pool(
        PostgresSettings(conninfo=database_url, min_size=1, max_size=3, timeout=5.0)
    )


def test_membership_revocation_blocks_the_next_authorized_transaction(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_test_pool(database_url)
        identity = VerifiedIdentity("regression-admin-a", ISSUER)
        try:
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="clients.read",
            ) as context:
                assert context.role == "admin"

            with psycopg.connect(database_url) as connection:
                connection.execute(
                    "UPDATE finance_helper_poc.memberships SET status = 'revoked' "
                    "WHERE organization_id = %s AND user_id = %s",
                    (ORG_A, USER_A),
                )
            try:
                with pytest.raises(ActiveMembershipRequiredError):
                    async with authorized_tenant_transaction(
                        pool, identity=identity, organization_id=ORG_A,
                        required_permission="clients.read",
                    ):
                        pytest.fail("revoked membership must not authorize a subsequent request")
            finally:
                with psycopg.connect(database_url) as connection:
                    connection.execute(
                        "UPDATE finance_helper_poc.memberships SET status = 'active' "
                        "WHERE organization_id = %s AND user_id = %s",
                        (ORG_A, USER_A),
                    )
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_role_downgrade_removes_privileged_access_on_the_next_transaction(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_test_pool(database_url)
        identity = VerifiedIdentity("regression-admin-a", ISSUER)
        try:
            with psycopg.connect(database_url) as connection:
                connection.execute(
                    "UPDATE finance_helper_poc.memberships SET role = 'viewer' "
                    "WHERE organization_id = %s AND user_id = %s",
                    (ORG_A, USER_A),
                )
            try:
                async with authorized_tenant_transaction(
                    pool, identity=identity, organization_id=ORG_A,
                    required_permission="clients.read",
                ) as context:
                    assert context.role == "viewer"

                with pytest.raises(PermissionDeniedError):
                    async with authorized_tenant_transaction(
                        pool, identity=identity, organization_id=ORG_A,
                        required_permission="imports.create",
                    ):
                        pytest.fail("downgraded viewer must not create imports")
                with pytest.raises(PermissionDeniedError):
                    async with authorized_tenant_transaction(
                        pool, identity=identity, organization_id=ORG_A,
                        required_permission="org.members.manage",
                    ):
                        pytest.fail("downgraded viewer must not manage memberships")
            finally:
                with psycopg.connect(database_url) as connection:
                    connection.execute(
                        "UPDATE finance_helper_poc.memberships SET role = 'admin' "
                        "WHERE organization_id = %s AND user_id = %s",
                        (ORG_A, USER_A),
                    )
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_imports_and_quarantined_files_are_isolated_by_organization(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_test_pool(database_url)
        try:
            identity = VerifiedIdentity("regression-admin-a", ISSUER)
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="imports.manage",
            ) as context:
                cursor = await context.connection.execute(
                    "SELECT id::text FROM finance_helper_poc.source_files ORDER BY id"
                )
                assert [row[0] for row in await cursor.fetchall()] == [FILE_A]

                cursor = await context.connection.execute(
                    "UPDATE finance_helper_poc.source_files "
                    "SET retention_expires_at = now() + interval '1 day' WHERE id = %s",
                    (FILE_B,),
                )
                assert cursor.rowcount == 0

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="reconciliation.read",
            ) as context:
                cursor = await context.connection.execute(
                    "SELECT id::text FROM finance_helper_poc.import_jobs ORDER BY id"
                )
                assert [row[0] for row in await cursor.fetchall()] == [IMPORT_A]

                cursor = await context.connection.execute(
                    "UPDATE finance_helper_poc.import_jobs SET status = 'cancelled' WHERE id = %s",
                    (IMPORT_B,),
                )
                assert cursor.rowcount == 0
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_application_role_cannot_escalate_membership_roles(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_test_pool(database_url)
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity("regression-viewer-a", ISSUER),
                organization_id=ORG_A,
                required_permission="clients.read",
            ) as context:
                cursor = await context.connection.execute(
                    "SELECT has_table_privilege(current_user, "
                    "'finance_helper_poc.memberships', 'UPDATE')"
                )
                assert await cursor.fetchone() == (False,)

                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    async with context.connection.transaction():
                        await context.connection.execute(
                            "UPDATE finance_helper_poc.memberships SET role = 'owner' "
                            "WHERE organization_id = %s AND user_id = %s",
                            (ORG_A, USER_VIEWER),
                        )

                cursor = await context.connection.execute(
                    "SELECT finance_helper_poc.has_permission('org.members.manage')"
                )
                assert await cursor.fetchone() == (False,)
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_audit_events_are_actor_attributed_and_append_only(database_url: str) -> None:
    async def scenario() -> str:
        pool = await open_test_pool(database_url)
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity("regression-admin-a", ISSUER),
                organization_id=ORG_A,
                required_permission="clients.manage",
            ) as context:
                cursor = await context.connection.execute(
                    """
                    INSERT INTO finance_helper_poc.audit_events
                        (organization_id, actor_user_id, event_type, entity_type, entity_id, event_data)
                    VALUES (%s, %s, 'security.regression_event', 'client', %s, '{"synthetic":true}'::jsonb)
                    RETURNING id::text
                    """,
                    (ORG_A, context.internal_user_id, CLIENT_A),
                )
                event_id = (await cursor.fetchone())[0]
                cursor = await context.connection.execute(
                    "SELECT actor_user_id::text FROM finance_helper_poc.audit_events WHERE id = %s",
                    (event_id,),
                )
                assert await cursor.fetchone() == (USER_A,)
                return event_id
        finally:
            await pool.close()

    event_id = asyncio.run(scenario())
    with pytest.raises(psycopg.Error) as update_error:
        with psycopg.connect(database_url) as connection:
            connection.execute(
                "UPDATE finance_helper_poc.audit_events SET event_data = jsonb_build_object('tampered', true) WHERE id = %s",
                (event_id,),
            )
    assert update_error.value.sqlstate == "55000"

    with pytest.raises(psycopg.Error) as delete_error:
        with psycopg.connect(database_url) as connection:
            connection.execute("DELETE FROM finance_helper_poc.audit_events WHERE id = %s", (event_id,))
    assert delete_error.value.sqlstate == "55000"



def test_cross_tenant_file_insert_is_rejected_and_foreign_metadata_stays_hidden(database_url: str) -> None:
    """The application role cannot forge another tenant's file metadata."""
    async def scenario() -> None:
        pool = await open_test_pool(database_url)
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity("regression-admin-a", ISSUER),
                organization_id=ORG_A,
                required_permission="imports.manage",
            ) as context:
                foreign = await context.connection.execute(
                    "SELECT id::text, storage_key FROM finance_helper_poc.source_files WHERE id = %s",
                    (FILE_B,),
                )
                assert await foreign.fetchone() is None

                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    async with context.connection.transaction():
                        await context.connection.execute(
                            """
                            INSERT INTO finance_helper_poc.source_files
                                (id, organization_id, client_id, storage_key, content_sha256,
                                 byte_size, detected_content_type, scan_state)
                            VALUES (%s, %s, %s, 'synthetic/forged/foreign.csv', %s, 64,
                                    'text/csv', 'quarantined')
                            """,
                            (
                                "75000000-0000-4000-8000-000000000003",
                                ORG_B,
                                CLIENT_B,
                                "c" * 64,
                            ),
                        )

                hidden_after_attempt = await context.connection.execute(
                    "SELECT id FROM finance_helper_poc.source_files WHERE id = %s",
                    (FILE_B,),
                )
                assert await hidden_after_attempt.fetchone() is None
        finally:
            await pool.close()

    asyncio.run(scenario())

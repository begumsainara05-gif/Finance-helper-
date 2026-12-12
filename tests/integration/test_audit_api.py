"""Synthetic PostgreSQL tests for tenant-scoped read-only audit history."""
from __future__ import annotations

import asyncio
import os

import psycopg
import pytest
from fastapi import HTTPException

from backend.app.api.routes.audit import list_audit_events
from backend.app.auth.authorization import PermissionDeniedError, authorized_tenant_transaction
from backend.app.auth.models import VerifiedIdentity
from backend.app.db.postgres import PostgresSettings, open_postgres_pool

ISSUER = "https://audit-api.example.test/"
ORG = "91000000-0000-4000-8000-000000000001"
ORG_B = "91000000-0000-4000-8000-000000000002"
CLIENT_B = "93000000-0000-4000-8000-000000000002"
OWNER = "92000000-0000-4000-8000-000000000001"
VIEWER = "92000000-0000-4000-8000-000000000002"
CLIENT = "93000000-0000-4000-8000-000000000001"


@pytest.fixture(scope="module")
def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.skip("DATABASE_URL is required for audit API PostgreSQL integration tests")
    return value


@pytest.fixture(scope="module", autouse=True)
def seed_audit_fixtures(database_url: str) -> None:
    with psycopg.connect(database_url) as connection:
        with connection.transaction():
            connection.execute(
                "INSERT INTO finance_helper_poc.organizations (id, name) VALUES (%s, 'Audit API Org') ON CONFLICT DO NOTHING",
                (ORG,),
            )
            connection.execute(
                "INSERT INTO finance_helper_poc.organizations (id, name) VALUES (%s, 'Audit API Other Org') ON CONFLICT DO NOTHING",
                (ORG_B,),
            )
            connection.execute(
                "INSERT INTO finance_helper_poc.users (id) VALUES (%s), (%s) ON CONFLICT DO NOTHING",
                (OWNER, VIEWER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.memberships (organization_id, user_id, role, status)
                VALUES (%s, %s, 'owner', 'active'), (%s, %s, 'viewer', 'active')
                ON CONFLICT (organization_id, user_id)
                DO UPDATE SET role = EXCLUDED.role, status = EXCLUDED.status
                """,
                (ORG, OWNER, ORG, VIEWER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.memberships (organization_id, user_id, role, status)
                VALUES (%s, %s, 'owner', 'active')
                ON CONFLICT (organization_id, user_id)
                DO UPDATE SET role = EXCLUDED.role, status = EXCLUDED.status
                """,
                (ORG_B, OWNER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject)
                VALUES (%s, %s, 'audit-owner'), (%s, %s, 'audit-viewer')
                ON CONFLICT (issuer, subject) DO UPDATE SET user_id = EXCLUDED.user_id
                """,
                (OWNER, ISSUER, VIEWER, ISSUER),
            )
            connection.execute(
                "INSERT INTO finance_helper_poc.clients (id, organization_id, display_name) VALUES (%s, %s, 'Audit Client') ON CONFLICT DO NOTHING",
                (CLIENT, ORG),
            )
            connection.execute(
                "INSERT INTO finance_helper_poc.clients (id, organization_id, display_name) VALUES (%s, %s, 'Other Tenant Audit Client') ON CONFLICT DO NOTHING",
                (CLIENT_B, ORG_B),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.audit_events
                    (organization_id, actor_user_id, event_type, entity_type, entity_id, event_data)
                VALUES (%s, %s, 'audit.foreign_synthetic', 'client', %s, '{"fixture":true}'::jsonb)
                """,
                (ORG_B, OWNER, CLIENT_B),
            )


def test_owner_reads_only_tenant_audit_events_with_filters(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        identity = VerifiedIdentity("audit-owner", ISSUER)
        try:
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG, required_permission="clients.manage"
            ) as context:
                await context.connection.execute(
                    """
                    INSERT INTO finance_helper_poc.audit_events
                        (organization_id, actor_user_id, event_type, entity_type, entity_id, event_data)
                    VALUES (%s, %s, 'audit.synthetic_test', 'client', %s, '{"fixture":true}'::jsonb)
                    """,
                    (ORG, context.internal_user_id, CLIENT),
                )
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG, required_permission="audit.read"
            ) as context:
                result = await list_audit_events(
                    event_type="audit.synthetic_test",
                    entity_type="client",
                    limit=20,
                    offset=0,
                    context=context,
                )
            assert any(item["entity_id"] == CLIENT for item in result["items"])
            assert all(item["event_type"] == "audit.synthetic_test" for item in result["items"])
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_viewer_cannot_read_audit_history(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        try:
            with pytest.raises(PermissionDeniedError):
                async with authorized_tenant_transaction(
                    pool,
                    identity=VerifiedIdentity("audit-viewer", ISSUER),
                    organization_id=ORG,
                    required_permission="audit.read",
                ):
                    pass
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_audit_filters_reject_invalid_event_type(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity("audit-owner", ISSUER),
                organization_id=ORG,
                required_permission="audit.read",
            ) as context:
                with pytest.raises(HTTPException) as raised:
                    await list_audit_events(
                        event_type="bad event ; DROP TABLE",
                        entity_type=None,
                        limit=50,
                        offset=0,
                        context=context,
                    )
                assert raised.value.status_code == 422
        finally:
            await pool.close()

    asyncio.run(scenario())


async def open_pool(database_url: str):
    return await open_postgres_pool(
        PostgresSettings(conninfo=database_url, min_size=1, max_size=3, timeout=5.0)
    )


def test_audit_history_and_pagination_never_expose_another_tenant(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity("audit-owner", ISSUER),
                organization_id=ORG,
                required_permission="audit.read",
            ) as context:
                foreign_event = await list_audit_events(
                    event_type="audit.foreign_synthetic",
                    entity_type="client",
                    limit=1,
                    offset=0,
                    context=context,
                )
                later_page = await list_audit_events(
                    event_type=None,
                    entity_type=None,
                    limit=1,
                    offset=10_000,
                    context=context,
                )
                assert foreign_event["items"] == []
                assert all(item["entity_id"] != CLIENT_B for item in later_page["items"])
        finally:
            await pool.close()

    asyncio.run(scenario())

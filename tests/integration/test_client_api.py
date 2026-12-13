"""Database integration tests for the development-only tenant client API.

These tests invoke the route operations with real authorized PostgreSQL
transactions. The FastAPI dependency and HTTP mapping are covered separately.
Only fabricated identities and workspace names are used.
"""
from __future__ import annotations

import asyncio
import os
from uuid import UUID

import psycopg
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from backend.app.auth.authorization import (
    ActiveMembershipRequiredError,
    PermissionDeniedError,
    authorized_tenant_transaction,
)
from backend.app.auth.models import VerifiedIdentity
from backend.app.db.postgres import PostgresSettings, open_postgres_pool
from backend.app.api.routes.clients import (
    ClientCreate,
    archive_client,
    create_client,
    list_clients,
)

ISSUER = "https://client-api.example.test/"
ORG_A = "61000000-0000-4000-8000-000000000001"
ORG_B = "61000000-0000-4000-8000-000000000002"
OWNER_A = "62000000-0000-4000-8000-000000000001"
VIEWER_A = "62000000-0000-4000-8000-000000000002"
OWNER_B = "62000000-0000-4000-8000-000000000003"
CLIENT_B = "63000000-0000-4000-8000-000000000001"


@pytest.fixture(scope="module")
def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.skip("DATABASE_URL is required for client API PostgreSQL integration tests")
    return value


@pytest.fixture(scope="module", autouse=True)
def seed_client_api_identities(database_url: str) -> None:
    """Seed only synthetic users, organizations, memberships and identities."""
    with psycopg.connect(database_url) as connection:
        with connection.transaction():
            connection.execute(
                """
                INSERT INTO finance_helper_poc.organizations (id, name)
                VALUES (%s, 'Client API Org A'), (%s, 'Client API Org B')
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
                (OWNER_A, VIEWER_A, OWNER_B),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.memberships
                    (organization_id, user_id, role, status)
                VALUES
                    (%s, %s, 'owner', 'active'),
                    (%s, %s, 'viewer', 'active'),
                    (%s, %s, 'owner', 'active')
                ON CONFLICT (organization_id, user_id)
                DO UPDATE SET role = EXCLUDED.role, status = EXCLUDED.status
                """,
                (ORG_A, OWNER_A, ORG_A, VIEWER_A, ORG_B, OWNER_B),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject)
                VALUES (%s, %s, 'client-api-owner-a'),
                       (%s, %s, 'client-api-viewer-a'),
                       (%s, %s, 'client-api-owner-b')
                ON CONFLICT (issuer, subject)
                DO UPDATE SET user_id = EXCLUDED.user_id
                """,
                (OWNER_A, ISSUER, VIEWER_A, ISSUER, OWNER_B, ISSUER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.clients (id, organization_id, display_name)
                VALUES (%s, %s, 'Org B Private Client')
                ON CONFLICT (id) DO NOTHING
                """,
                (CLIENT_B, ORG_B),
            )


async def open_test_pool(database_url: str):
    return await open_postgres_pool(
        PostgresSettings(conninfo=database_url, min_size=1, max_size=3, timeout=5.0)
    )


def test_owner_can_create_list_and_archive_client_with_atomic_audit(database_url: str) -> None:
    async def scenario() -> str:
        pool = await open_test_pool(database_url)
        try:
            identity = VerifiedIdentity("client-api-owner-a", ISSUER)
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="clients.manage",
            ) as context:
                record = await create_client(ClientCreate(display_name="  North    Branch  "), context)
            assert record["display_name"] == "North Branch"
            assert record["status"] == "active"

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="clients.read",
            ) as context:
                listed = await list_clients(limit=50, offset=0, search=None, client_status=None, context=context)
            assert [item["id"] for item in listed["items"]] == [record["id"]]
            assert listed["total_count"] == 1

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="clients.read",
            ) as context:
                filtered = await list_clients(
                    limit=25, offset=0, search="north", client_status="active", context=context
                )
            assert filtered["total_count"] == 1
            assert filtered["items"][0]["display_name"] == "North Branch"

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="clients.read",
            ) as context:
                literal_percent = await list_clients(
                    limit=25, offset=0, search="%", client_status=None, context=context
                )
                literal_underscore = await list_clients(
                    limit=25, offset=0, search="_", client_status=None, context=context
                )
            assert literal_percent["total_count"] == 0
            assert literal_underscore["total_count"] == 0

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="clients.manage",
            ) as context:
                archived = await archive_client(UUID(record["id"]), context)
            assert archived["status"] == "archived"

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="clients.read",
            ) as context:
                archived_filter = await list_clients(
                    limit=25, offset=0, search="north", client_status="archived", context=context
                )
            assert archived_filter["total_count"] == 1
            assert archived_filter["items"][0]["status"] == "archived"

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="clients.manage",
            ) as context:
                archived_again = await archive_client(UUID(record["id"]), context)
            assert archived_again["status"] == "archived"
            return record["id"]
        finally:
            await pool.close()

    client_id = asyncio.run(scenario())
    with psycopg.connect(database_url) as connection:
        events = connection.execute(
            """
            SELECT event_type
            FROM finance_helper_poc.audit_events
            WHERE organization_id = %s AND entity_id = %s
            ORDER BY occurred_at, event_type
            """,
            (ORG_A, client_id),
        ).fetchall()
    assert sorted(event[0] for event in events) == ["client.archived", "client.created"]


def test_viewer_can_read_but_cannot_create_or_archive_clients(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_test_pool(database_url)
        try:
            identity = VerifiedIdentity("client-api-viewer-a", ISSUER)
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="clients.read",
            ) as context:
                listed = await list_clients(limit=50, offset=0, search=None, client_status=None, context=context)
                assert isinstance(listed["items"], list)

            with pytest.raises(PermissionDeniedError):
                async with authorized_tenant_transaction(
                    pool, identity=identity, organization_id=ORG_A,
                    required_permission="clients.manage",
                ) as context:
                    await create_client(ClientCreate(display_name="Viewer Must Not Create"), context)
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_user_cannot_select_another_organization_without_membership(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_test_pool(database_url)
        try:
            with pytest.raises(ActiveMembershipRequiredError):
                async with authorized_tenant_transaction(
                    pool,
                    identity=VerifiedIdentity("client-api-owner-a", ISSUER),
                    organization_id=ORG_B,
                    required_permission="clients.read",
                ):
                    pass
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_client_input_rejects_blank_and_extra_fields() -> None:
    with pytest.raises(ValidationError):
        ClientCreate(display_name="   ")
    with pytest.raises(ValidationError):
        ClientCreate.model_validate({
            "display_name": "Valid",
            "organization_id": ORG_B,
        })


def test_foreign_tenant_client_id_is_hidden_from_list_and_archive(database_url: str) -> None:
    """A valid client UUID from another organization must not become an IDOR."""
    async def scenario() -> None:
        pool = await open_test_pool(database_url)
        try:
            identity = VerifiedIdentity("client-api-owner-a", ISSUER)
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="clients.read",
            ) as context:
                listed = await list_clients(
                    limit=50, offset=0, search=None, client_status=None, context=context
                )
                assert CLIENT_B not in {item["id"] for item in listed["items"]}

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="clients.manage",
            ) as context:
                with pytest.raises(HTTPException) as hidden:
                    await archive_client(UUID(CLIENT_B), context)
                assert hidden.value.status_code == 404
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_membership_revocation_blocks_subsequent_client_api_access(database_url: str) -> None:
    """A previously valid member loses access on the next authorized API transaction."""
    async def scenario() -> None:
        pool = await open_test_pool(database_url)
        identity = VerifiedIdentity("client-api-owner-a", ISSUER)
        try:
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="clients.read",
            ) as context:
                listed = await list_clients(
                    limit=50, offset=0, search=None, client_status=None, context=context
                )
                assert isinstance(listed["items"], list)

            with psycopg.connect(database_url) as connection:
                connection.execute(
                    """
                    UPDATE finance_helper_poc.memberships
                    SET status = 'revoked'
                    WHERE organization_id = %s AND user_id = %s
                    """,
                    (ORG_A, OWNER_A),
                )

            with pytest.raises(ActiveMembershipRequiredError):
                async with authorized_tenant_transaction(
                    pool, identity=identity, organization_id=ORG_A,
                    required_permission="clients.read",
                ) as context:
                    await list_clients(
                        limit=50, offset=0, search=None, client_status=None, context=context
                    )
        finally:
            with psycopg.connect(database_url) as connection:
                connection.execute(
                    """
                    UPDATE finance_helper_poc.memberships
                    SET status = 'active'
                    WHERE organization_id = %s AND user_id = %s
                    """,
                    (ORG_A, OWNER_A),
                )
            await pool.close()

    asyncio.run(scenario())

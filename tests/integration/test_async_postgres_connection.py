"""Integration tests for Finance Helper's async PostgreSQL connection helper.

These tests use only fixed synthetic rows in the disposable PostgreSQL CI service.
They prove the helper's transaction context works with the POC RLS application role;
they do not implement or verify FastAPI identity/membership authorization.
"""
from __future__ import annotations

import asyncio
import os

import psycopg
import pytest

from backend.app.db.postgres import PostgresSettings, open_postgres_pool, tenant_transaction

ORG_A = "31000000-0000-4000-8000-000000000001"
ORG_B = "31000000-0000-4000-8000-000000000002"
USER_A = "32000000-0000-4000-8000-000000000001"
USER_B = "32000000-0000-4000-8000-000000000002"
CLIENT_A = "33000000-0000-4000-8000-000000000001"
CLIENT_B = "33000000-0000-4000-8000-000000000002"


@pytest.fixture(scope="module")
def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.skip("DATABASE_URL is required for the disposable PostgreSQL integration tests")
    return value


@pytest.fixture(scope="module", autouse=True)
def synthetic_rows(database_url: str) -> None:
    """Seed isolated test-only rows after the POC identity migration has run."""
    with psycopg.connect(database_url) as conn:
        with conn.transaction():
            conn.execute(
                """
                INSERT INTO finance_helper_poc.organizations (id, name)
                VALUES (%s, 'Async Pool Org A'), (%s, 'Async Pool Org B')
                ON CONFLICT (id) DO NOTHING
                """,
                (ORG_A, ORG_B),
            )
            # The provider-identity POC has removed the old identity_subject column.
            conn.execute(
                """
                INSERT INTO finance_helper_poc.users (id)
                VALUES (%s), (%s)
                ON CONFLICT (id) DO NOTHING
                """,
                (USER_A, USER_B),
            )
            conn.execute(
                """
                INSERT INTO finance_helper_poc.memberships
                    (organization_id, user_id, role, status)
                VALUES (%s, %s, 'owner', 'active'), (%s, %s, 'owner', 'active')
                ON CONFLICT (organization_id, user_id)
                DO UPDATE SET status = 'active', role = EXCLUDED.role
                """,
                (ORG_A, USER_A, ORG_B, USER_B),
            )
            conn.execute(
                """
                INSERT INTO finance_helper_poc.clients (id, organization_id, display_name)
                VALUES (%s, %s, 'Async Pool Client A'), (%s, %s, 'Async Pool Client B')
                ON CONFLICT (id) DO NOTHING
                """,
                (CLIENT_A, ORG_A, CLIENT_B, ORG_B),
            )


async def _open_pool(database_url: str):
    settings = PostgresSettings(
        conninfo=database_url,
        min_size=1,
        max_size=2,
        timeout=5.0,
    )
    return await open_postgres_pool(settings)


async def _visible_client_ids(pool, *, user_id: str, organization_id: str, pause: bool = False) -> list[str]:
    async with tenant_transaction(
        pool,
        internal_user_id=user_id,
        organization_id=organization_id,
    ) as connection:
        # The disposable CI DSN is an administrator; explicitly assume the
        # non-login application role for each test transaction.
        await connection.execute("SET LOCAL ROLE finance_helper_app")
        if pause:
            await asyncio.sleep(0.05)
        cursor = await connection.execute(
            "SELECT id::text FROM finance_helper_poc.clients ORDER BY id"
        )
        return [row[0] for row in await cursor.fetchall()]


async def _visible_without_tenant_context(pool) -> list[str]:
    async with pool.connection() as connection:
        async with connection.transaction():
            await connection.execute("SET LOCAL ROLE finance_helper_app")
            cursor = await connection.execute(
                "SELECT id::text FROM finance_helper_poc.clients ORDER BY id"
            )
            return [row[0] for row in await cursor.fetchall()]


def test_async_pool_reuse_clears_tenant_context(database_url: str) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            assert await _visible_client_ids(pool, user_id=USER_A, organization_id=ORG_A) == [CLIENT_A]
            assert await _visible_without_tenant_context(pool) == []
            assert await _visible_client_ids(pool, user_id=USER_B, organization_id=ORG_B) == [CLIENT_B]
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_async_concurrent_tenants_remain_isolated(database_url: str) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            result_a, result_b = await asyncio.gather(
                _visible_client_ids(pool, user_id=USER_A, organization_id=ORG_A, pause=True),
                _visible_client_ids(pool, user_id=USER_B, organization_id=ORG_B, pause=True),
            )
            assert result_a == [CLIENT_A]
            assert result_b == [CLIENT_B]
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_async_pool_rolls_back_context_after_exception(database_url: str) -> None:
    async def scenario() -> None:
        pool = await _open_pool(database_url)
        try:
            with pytest.raises(RuntimeError, match="synthetic rollback"):
                async with tenant_transaction(
                    pool,
                    internal_user_id=USER_A,
                    organization_id=ORG_A,
                ) as connection:
                    await connection.execute("SET LOCAL ROLE finance_helper_app")
                    raise RuntimeError("synthetic rollback")
            assert await _visible_without_tenant_context(pool) == []
        finally:
            await pool.close()

    asyncio.run(scenario())

"""Synthetic PostgreSQL RLS and connection-pool tests.

These tests exercise the database boundary only. They do not verify JWTs,
FastAPI authentication middleware, or production authorization.
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
import pytest
from psycopg_pool import ConnectionPool

ORG_A = "21000000-0000-4000-8000-000000000001"
ORG_B = "21000000-0000-4000-8000-000000000002"
USER_A = "22000000-0000-4000-8000-000000000001"
USER_B = "22000000-0000-4000-8000-000000000002"
CLIENT_A = "23000000-0000-4000-8000-000000000001"
CLIENT_B = "23000000-0000-4000-8000-000000000002"


@pytest.fixture(scope="module")
def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.skip("DATABASE_URL is required for the disposable PostgreSQL integration harness")
    return value


@pytest.fixture(scope="module", autouse=True)
def synthetic_members(database_url: str) -> None:
    """Seed isolated test identities as the disposable database administrator."""
    with psycopg.connect(database_url) as conn:
        with conn.transaction():
            conn.execute(
                """
                INSERT INTO finance_helper_poc.organizations (id, name)
                VALUES (%s, 'Pool Harness Org A'), (%s, 'Pool Harness Org B')
                ON CONFLICT (id) DO NOTHING
                """,
                (ORG_A, ORG_B),
            )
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
                INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject)
                VALUES
                    (%s, 'https://finance-helper.invalid/pool-harness', 'pool-harness-user-a'),
                    (%s, 'https://finance-helper.invalid/pool-harness', 'pool-harness-user-b')
                ON CONFLICT (issuer, subject) DO NOTHING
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
                VALUES (%s, %s, 'Pool Harness Client A'), (%s, %s, 'Pool Harness Client B')
                ON CONFLICT (id) DO NOTHING
                """,
                (CLIENT_A, ORG_A, CLIENT_B, ORG_B),
            )


def _open_pool(database_url: str, *, max_size: int) -> ConnectionPool:
    pool = ConnectionPool(
        conninfo=database_url,
        min_size=1,
        max_size=max_size,
        timeout=10,
        max_idle=30,
        open=True,
    )
    pool.wait(timeout=10)
    return pool


def _visible_client_ids(
    pool: ConnectionPool,
    *,
    user_id: str | None = None,
    organization_id: str | None = None,
    barrier: Barrier | None = None,
) -> list[str]:
    with pool.connection() as conn:
        with conn.transaction():
            conn.execute("SET LOCAL ROLE finance_helper_app")
            if user_id is not None:
                conn.execute(
                    "SELECT set_config('app.current_user_id', %s, true)",
                    (user_id,),
                )
            if organization_id is not None:
                conn.execute(
                    "SELECT set_config('app.current_organization_id', %s, true)",
                    (organization_id,),
                )
            if barrier is not None:
                barrier.wait(timeout=8)
            rows = conn.execute(
                "SELECT id::text FROM finance_helper_poc.clients ORDER BY id"
            ).fetchall()
            return [row[0] for row in rows]


def test_application_role_is_not_privileged(database_url: str) -> None:
    with psycopg.connect(database_url) as conn:
        role = conn.execute(
            """
            SELECT rolcanlogin, rolsuper, rolbypassrls, rolinherit
            FROM pg_roles WHERE rolname = 'finance_helper_app'
            """
        ).fetchone()

    assert role is not None
    can_login, is_superuser, bypasses_rls, inherits = role
    assert can_login is False
    assert is_superuser is False
    assert bypasses_rls is False
    assert inherits is False


def test_pool_reuse_does_not_leak_transaction_local_tenant_context(database_url: str) -> None:
    with _open_pool(database_url, max_size=1) as pool:
        assert _visible_client_ids(pool, user_id=USER_A, organization_id=ORG_A) == [CLIENT_A]
        assert _visible_client_ids(pool) == []
        assert _visible_client_ids(pool, user_id=USER_B, organization_id=ORG_B) == [CLIENT_B]


def test_concurrent_tenants_remain_isolated_across_pool_connections(database_url: str) -> None:
    barrier = Barrier(2)
    with _open_pool(database_url, max_size=2) as pool:
        with ThreadPoolExecutor(max_workers=2) as executor:
            a = executor.submit(
                _visible_client_ids,
                pool,
                user_id=USER_A,
                organization_id=ORG_A,
                barrier=barrier,
            )
            b = executor.submit(
                _visible_client_ids,
                pool,
                user_id=USER_B,
                organization_id=ORG_B,
                barrier=barrier,
            )
            assert a.result(timeout=15) == [CLIENT_A]
            assert b.result(timeout=15) == [CLIENT_B]


def test_revoked_membership_is_denied_on_the_next_pooled_request(database_url: str) -> None:
    with psycopg.connect(database_url) as admin:
        admin.execute(
            """
            UPDATE finance_helper_poc.memberships SET status = 'revoked'
            WHERE organization_id = %s AND user_id = %s
            """,
            (ORG_A, USER_A),
        )
    try:
        with _open_pool(database_url, max_size=1) as pool:
            assert _visible_client_ids(pool, user_id=USER_A, organization_id=ORG_A) == []
    finally:
        with psycopg.connect(database_url) as admin:
            admin.execute(
                """
                UPDATE finance_helper_poc.memberships SET status = 'active'
                WHERE organization_id = %s AND user_id = %s
                """,
                (ORG_A, USER_A),
            )


def test_rls_rejects_cross_tenant_insert_and_hides_foreign_update(database_url: str) -> None:
    with _open_pool(database_url, max_size=1) as pool:
        with pool.connection() as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with conn.transaction():
                    conn.execute("SET LOCAL ROLE finance_helper_app")
                    conn.execute("SELECT set_config('app.current_user_id', %s, true)", (USER_A,))
                    conn.execute("SELECT set_config('app.current_organization_id', %s, true)", (ORG_A,))
                    conn.execute(
                        """
                        INSERT INTO finance_helper_poc.clients (organization_id, display_name)
                        VALUES (%s, 'Forbidden pool-harness cross-tenant row')
                        """,
                        (ORG_B,),
                    )

        with pool.connection() as conn:
            with conn.transaction():
                conn.execute("SET LOCAL ROLE finance_helper_app")
                conn.execute("SELECT set_config('app.current_user_id', %s, true)", (USER_A,))
                conn.execute("SELECT set_config('app.current_organization_id', %s, true)", (ORG_A,))
                result = conn.execute(
                    """
                    UPDATE finance_helper_poc.clients
                    SET display_name = 'Must not change'
                    WHERE id = %s
                    """,
                    (CLIENT_B,),
                )
                assert result.rowcount == 0

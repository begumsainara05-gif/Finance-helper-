"""PostgreSQL integration tests for tenant-scoped exception review operations."""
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
from backend.app.api.routes.exceptions import (
    CommentCreate,
    ExceptionStatusUpdate,
    add_exception_comment,
    assign_exception_to_self,
    list_exceptions,
    update_exception_status,
)

ISSUER = "https://exception-api.example.test/"
ORG_A = "71000000-0000-4000-8000-000000000001"
ORG_B = "71000000-0000-4000-8000-000000000002"
REVIEWER = "72000000-0000-4000-8000-000000000001"
VIEWER = "72000000-0000-4000-8000-000000000002"
CLIENT_A = "73000000-0000-4000-8000-000000000001"
RUN_A = "74000000-0000-4000-8000-000000000001"
CASE_A = "75000000-0000-4000-8000-000000000001"


@pytest.fixture(scope="module")
def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.skip("DATABASE_URL is required for exception API PostgreSQL integration tests")
    return value


@pytest.fixture(scope="module", autouse=True)
def seed_exception_api_data(database_url: str) -> None:
    """Seed fabricated orgs, users, memberships, one client, run and exception."""
    with psycopg.connect(database_url) as connection:
        with connection.transaction():
            connection.execute(
                """
                INSERT INTO finance_helper_poc.organizations (id, name)
                VALUES (%s, 'Exception API Org A'), (%s, 'Exception API Org B')
                ON CONFLICT (id) DO NOTHING
                """,
                (ORG_A, ORG_B),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.users (id)
                VALUES (%s), (%s)
                ON CONFLICT (id) DO NOTHING
                """,
                (REVIEWER, VIEWER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.memberships
                    (organization_id, user_id, role, status)
                VALUES
                    (%s, %s, 'reviewer', 'active'),
                    (%s, %s, 'viewer', 'active')
                ON CONFLICT (organization_id, user_id)
                DO UPDATE SET role = EXCLUDED.role, status = EXCLUDED.status
                """,
                (ORG_A, REVIEWER, ORG_A, VIEWER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject)
                VALUES (%s, %s, 'exception-api-reviewer'),
                       (%s, %s, 'exception-api-viewer')
                ON CONFLICT (issuer, subject)
                DO UPDATE SET user_id = EXCLUDED.user_id
                """,
                (REVIEWER, ISSUER, VIEWER, ISSUER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.clients (id, organization_id, display_name)
                VALUES (%s, %s, 'Exception API Synthetic Client')
                ON CONFLICT (id) DO NOTHING
                """,
                (CLIENT_A, ORG_A),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.reconciliation_runs
                    (id, organization_id, client_id, idempotency_key, rules_version, status)
                VALUES (%s, %s, %s, 'exception-api-run-001', 'synthetic-rules-v0', 'completed')
                ON CONFLICT (id) DO NOTHING
                """,
                (RUN_A, ORG_A, CLIENT_A),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.exception_cases
                    (id, organization_id, client_id, reconciliation_run_id, case_key, status)
                VALUES (%s, %s, %s, %s, 'synthetic-case-001', 'open')
                ON CONFLICT (id) DO NOTHING
                """,
                (CASE_A, ORG_A, CLIENT_A, RUN_A),
            )


async def open_test_pool(database_url: str):
    return await open_postgres_pool(
        PostgresSettings(conninfo=database_url, min_size=1, max_size=3, timeout=5.0)
    )


def test_reviewer_can_comment_change_status_and_assign_self_atomically(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_test_pool(database_url)
        try:
            identity = VerifiedIdentity("exception-api-reviewer", ISSUER)
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="exceptions.read",
            ) as context:
                listed = await list_exceptions(client_id=None, case_status=None, limit=50, offset=0, context=context)
            assert [item["id"] for item in listed["items"]] == [CASE_A]

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="exceptions.review",
            ) as context:
                comment = await add_exception_comment(
                    UUID(CASE_A),
                    CommentCreate(body="  Please verify the synthetic invoice row.  "),
                    context,
                )
            assert comment["body"] == "Please verify the synthetic invoice row."

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="exceptions.review",
            ) as context:
                changed = await update_exception_status(
                    UUID(CASE_A), ExceptionStatusUpdate(status="in_review"), context
                )
            assert changed["status"] == "in_review"

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="exceptions.review",
            ) as context:
                assigned = await assign_exception_to_self(UUID(CASE_A), context)
            assert assigned["assigned_user_id"] == REVIEWER
            assert assigned["status"] == "active"

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="exceptions.review",
            ) as context:
                assigned_again = await assign_exception_to_self(UUID(CASE_A), context)
            assert assigned_again["id"] == assigned["id"]

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="exceptions.review",
            ) as context:
                resolved = await update_exception_status(
                    UUID(CASE_A), ExceptionStatusUpdate(status="resolved"), context
                )
            assert resolved["status"] == "resolved"

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="exceptions.review",
            ) as context:
                with pytest.raises(HTTPException) as raised:
                    await update_exception_status(
                        UUID(CASE_A), ExceptionStatusUpdate(status="open"), context
                    )
            assert raised.value.status_code == 409
        finally:
            await pool.close()

    asyncio.run(scenario())

    with psycopg.connect(database_url) as connection:
        events = connection.execute(
            """
            SELECT event_type
            FROM finance_helper_poc.audit_events
            WHERE organization_id = %s AND entity_id = %s
            ORDER BY occurred_at, event_type
            """,
            (ORG_A, CASE_A),
        ).fetchall()
        comments = connection.execute(
            """
            SELECT count(*) FROM finance_helper_poc.case_comments
            WHERE organization_id = %s AND exception_case_id = %s
            """,
            (ORG_A, CASE_A),
        ).fetchone()[0]
        assignments = connection.execute(
            """
            SELECT count(*) FROM finance_helper_poc.exception_assignments
            WHERE organization_id = %s AND exception_case_id = %s AND status = 'active'
            """,
            (ORG_A, CASE_A),
        ).fetchone()[0]
    assert sorted(event[0] for event in events) == [
        "exception.assigned_to_self",
        "exception.comment_added",
        "exception.status_changed",
        "exception.status_changed",
    ]
    assert comments == 1
    assert assignments == 1


def test_viewer_can_read_but_cannot_review_or_assign(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_test_pool(database_url)
        try:
            identity = VerifiedIdentity("exception-api-viewer", ISSUER)
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG_A,
                required_permission="exceptions.read",
            ) as context:
                listed = await list_exceptions(client_id=None, case_status=None, limit=50, offset=0, context=context)
            assert isinstance(listed["items"], list)

            with pytest.raises(PermissionDeniedError):
                async with authorized_tenant_transaction(
                    pool, identity=identity, organization_id=ORG_A,
                    required_permission="exceptions.review",
                ) as context:
                    await add_exception_comment(
                        UUID(CASE_A), CommentCreate(body="Viewer cannot review"), context
                    )
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_exception_access_requires_active_organization_membership(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_test_pool(database_url)
        try:
            with pytest.raises(ActiveMembershipRequiredError):
                async with authorized_tenant_transaction(
                    pool,
                    identity=VerifiedIdentity("exception-api-reviewer", ISSUER),
                    organization_id=ORG_B,
                    required_permission="exceptions.read",
                ):
                    pass
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_exception_input_validation_rejects_blank_or_extra_fields() -> None:
    with pytest.raises(ValidationError):
        CommentCreate(body="   ")
    with pytest.raises(ValidationError):
        CommentCreate.model_validate({"body": "Valid", "author_user_id": REVIEWER})
    with pytest.raises(ValidationError):
        ExceptionStatusUpdate.model_validate({"status": "unknown"})

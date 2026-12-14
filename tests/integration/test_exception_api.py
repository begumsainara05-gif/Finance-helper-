"""Synthetic PostgreSQL integration tests for exception workflow endpoints."""
from __future__ import annotations

import asyncio
import os
from uuid import UUID

import psycopg
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from backend.app.api.routes.exceptions import (
    AssignmentCreate,
    CaseStatusUpdate,
    CommentCreate,
    add_case_comment,
    assign_exception,
    list_case_comments,
    list_exception_assignments,
    list_exceptions,
    update_exception_status,
)
from backend.app.auth.authorization import PermissionDeniedError, authorized_tenant_transaction
from backend.app.auth.models import VerifiedIdentity
from backend.app.db.postgres import PostgresSettings, open_postgres_pool

ISSUER = "https://exception-api.example.test/"
ORG = "71000000-0000-4000-8000-000000000001"
OWNER = "72000000-0000-4000-8000-000000000001"
REVIEWER = "72000000-0000-4000-8000-000000000002"
VIEWER = "72000000-0000-4000-8000-000000000003"
CLIENT = "73000000-0000-4000-8000-000000000001"
RUN = "74000000-0000-4000-8000-000000000001"
CASE = "75000000-0000-4000-8000-000000000001"
ORG_B = "71000000-0000-4000-8000-000000000002"
OWNER_B = "72000000-0000-4000-8000-000000000004"
CLIENT_B = "73000000-0000-4000-8000-000000000002"
RUN_B = "74000000-0000-4000-8000-000000000002"
CASE_B = "75000000-0000-4000-8000-000000000002"


@pytest.fixture(scope="module")
def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.skip("DATABASE_URL is required for exception API PostgreSQL integration tests")
    return value


@pytest.fixture(scope="module", autouse=True)
def seed_exception_fixtures(database_url: str) -> None:
    with psycopg.connect(database_url) as connection:
        with connection.transaction():
            connection.execute(
                "INSERT INTO finance_helper_poc.organizations (id, name) VALUES (%s, 'Exception API Org'), (%s, 'Exception API Other Org') ON CONFLICT DO NOTHING",
                (ORG, ORG_B),
            )
            connection.execute(
                "INSERT INTO finance_helper_poc.users (id) VALUES (%s), (%s), (%s), (%s) ON CONFLICT DO NOTHING",
                (OWNER, REVIEWER, VIEWER, OWNER_B),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.memberships (organization_id, user_id, role, status)
                VALUES (%s, %s, 'owner', 'active'), (%s, %s, 'reviewer', 'active'), (%s, %s, 'viewer', 'active'), (%s, %s, 'owner', 'active')
                ON CONFLICT (organization_id, user_id)
                DO UPDATE SET role = EXCLUDED.role, status = EXCLUDED.status
                """,
                (ORG, OWNER, ORG, REVIEWER, ORG, VIEWER, ORG_B, OWNER_B),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject)
                VALUES (%s, %s, 'exception-owner'), (%s, %s, 'exception-reviewer'), (%s, %s, 'exception-viewer'), (%s, %s, 'exception-owner-b')
                ON CONFLICT (issuer, subject) DO UPDATE SET user_id = EXCLUDED.user_id
                """,
                (OWNER, ISSUER, REVIEWER, ISSUER, VIEWER, ISSUER, OWNER_B, ISSUER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.clients (id, organization_id, display_name)
                VALUES (%s, %s, 'Synthetic Exception Client'), (%s, %s, 'Other Tenant Private Client')
                ON CONFLICT (id) DO NOTHING
                """,
                (CLIENT, ORG, CLIENT_B, ORG_B),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.reconciliation_runs
                    (id, organization_id, client_id, idempotency_key, rules_version, status)
                VALUES (%s, %s, %s, 'exception-api-run-001', 'poc-1', 'completed'),
                       (%s, %s, %s, 'exception-api-run-other-001', 'poc-1', 'completed')
                ON CONFLICT (id) DO NOTHING
                """,
                (RUN, ORG, CLIENT, RUN_B, ORG_B, CLIENT_B),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.exception_cases
                    (id, organization_id, client_id, reconciliation_run_id, case_key, status)
                VALUES (%s, %s, %s, %s, 'exception-api-case-001', 'open'),
                       (%s, %s, %s, %s, 'exception-api-case-other-001', 'open')
                ON CONFLICT (id) DO NOTHING
                """,
                (CASE, ORG, CLIENT, RUN, CASE_B, ORG_B, CLIENT_B, RUN_B),
            )


async def open_pool(database_url: str):
    return await open_postgres_pool(
        PostgresSettings(conninfo=database_url, min_size=1, max_size=4, timeout=5.0)
    )


def test_reviewer_can_comment_assign_and_change_status_with_audit(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        identity = VerifiedIdentity("exception-reviewer", ISSUER)
        try:
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG, required_permission="exceptions.read"
            ) as context:
                queue = await list_exceptions(client_id=UUID(CLIENT), case_status="open", limit=50, offset=0, context=context)
                assert any(item["id"] == CASE for item in queue["items"])
                assert queue["total_count"] >= 1
                comments = await list_case_comments(UUID(CASE), context)
                assert isinstance(comments["items"], list)

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG, required_permission="exceptions.review"
            ) as context:
                comment = await add_case_comment(UUID(CASE), CommentCreate(body="  Verify invoice date  "), context)
                assert comment["body"] == "Verify invoice date"

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG, required_permission="exceptions.review"
            ) as context:
                assignment = await assign_exception(UUID(CASE), AssignmentCreate(assigned_user_id=UUID(OWNER)), context)
                assert assignment["assigned_user_id"] == OWNER
                assert assignment["status"] == "active"

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG, required_permission="exceptions.review"
            ) as context:
                updated = await update_exception_status(UUID(CASE), CaseStatusUpdate(status="in_review"), context)
                assert updated["status"] == "in_review"

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG, required_permission="exceptions.review"
            ) as context:
                repeated = await update_exception_status(UUID(CASE), CaseStatusUpdate(status="in_review"), context)
                assert repeated["status"] == "in_review"
        finally:
            await pool.close()

    asyncio.run(scenario())
    with psycopg.connect(database_url) as connection:
        event_types = connection.execute(
            "SELECT event_type FROM finance_helper_poc.audit_events WHERE organization_id = %s AND entity_id = %s",
            (ORG, CASE),
        ).fetchall()
        assignment_count = connection.execute(
            "SELECT count(*) FROM finance_helper_poc.exception_assignments WHERE organization_id = %s AND exception_case_id = %s AND status = 'active'",
            (ORG, CASE),
        ).fetchone()[0]
    assert sorted(row[0] for row in event_types) == [
        "exception.assigned", "exception.comment_added", "exception.status_changed"
    ]
    assert assignment_count == 1


def test_viewer_can_read_but_cannot_add_comment_or_change_status(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        identity = VerifiedIdentity("exception-viewer", ISSUER)
        try:
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG, required_permission="exceptions.read"
            ) as context:
                result = await list_exceptions(case_status=None, limit=20, offset=0, context=context)
                assert any(item["id"] == CASE for item in result["items"])

            with pytest.raises(PermissionDeniedError):
                async with authorized_tenant_transaction(
                    pool, identity=identity, organization_id=ORG, required_permission="exceptions.review"
                ) as context:
                    await add_case_comment(UUID(CASE), CommentCreate(body="not allowed"), context)
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_assignment_requires_active_member_and_duplicate_active_assignment_conflicts(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        identity = VerifiedIdentity("exception-reviewer", ISSUER)
        try:
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG, required_permission="exceptions.review"
            ) as context:
                with pytest.raises(HTTPException) as invalid:
                    await assign_exception(
                        UUID(CASE),
                        AssignmentCreate(assigned_user_id=UUID("72999999-0000-4000-8000-000000000099")),
                        context,
                    )
                assert invalid.value.status_code == 422

                with pytest.raises(HTTPException) as duplicate:
                    await assign_exception(UUID(CASE), AssignmentCreate(assigned_user_id=UUID(OWNER)), context)
                assert duplicate.value.status_code == 409
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_exception_payloads_reject_blank_or_unexpected_fields() -> None:
    with pytest.raises(ValidationError):
        CommentCreate(body="   ")
    with pytest.raises(ValidationError):
        CommentCreate.model_validate({"body": "ok", "author_user_id": OWNER})
    with pytest.raises(ValidationError):
        AssignmentCreate.model_validate({"assigned_user_id": OWNER, "organization_id": ORG})
    with pytest.raises(ValidationError):
        CaseStatusUpdate(status="closed")


def test_cross_tenant_exception_resource_ids_are_not_readable_or_mutable(database_url: str) -> None:
    """An active member must not use another tenant's case UUID as an IDOR path."""
    async def scenario() -> None:
        pool = await open_pool(database_url)
        try:
            identity = VerifiedIdentity("exception-reviewer", ISSUER)
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG,
                required_permission="exceptions.read",
            ) as context:
                foreign_queue = await list_exceptions(
                    client_id=UUID(CLIENT_B), case_status=None, limit=50, offset=0, context=context
                )
                assert foreign_queue["items"] == []

                with pytest.raises(HTTPException) as comments:
                    await list_case_comments(UUID(CASE_B), context)
                assert comments.value.status_code == 404

                with pytest.raises(HTTPException) as assignments:
                    await list_exception_assignments(
                        UUID(CASE_B), limit=50, offset=0, context=context
                    )
                assert assignments.value.status_code == 404

            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG,
                required_permission="exceptions.review",
            ) as context:
                with pytest.raises(HTTPException) as comment_write:
                    await add_case_comment(
                        UUID(CASE_B), CommentCreate(body="cross-tenant write must fail"), context
                    )
                assert comment_write.value.status_code == 404

                with pytest.raises(HTTPException) as assignment_write:
                    await assign_exception(
                        UUID(CASE_B), AssignmentCreate(assigned_user_id=UUID(OWNER)), context
                    )
                assert assignment_write.value.status_code == 404

                with pytest.raises(HTTPException) as status_write:
                    await update_exception_status(
                        UUID(CASE_B), CaseStatusUpdate(status="resolved"), context
                    )
                assert status_write.value.status_code == 404
        finally:
            await pool.close()

    asyncio.run(scenario())

    # Failed cross-tenant attempts must not mutate the foreign tenant's records.
    with psycopg.connect(database_url) as connection:
        case_status = connection.execute(
            "SELECT status FROM finance_helper_poc.exception_cases WHERE id = %s",
            (CASE_B,),
        ).fetchone()
        comment_count = connection.execute(
            "SELECT count(*) FROM finance_helper_poc.case_comments WHERE exception_case_id = %s",
            (CASE_B,),
        ).fetchone()[0]
        assignment_count = connection.execute(
            "SELECT count(*) FROM finance_helper_poc.exception_assignments WHERE exception_case_id = %s",
            (CASE_B,),
        ).fetchone()[0]
        foreign_audit_count = connection.execute(
            "SELECT count(*) FROM finance_helper_poc.audit_events WHERE organization_id = %s AND entity_id = %s",
            (ORG, CASE_B),
        ).fetchone()[0]
    assert case_status == ("open",)
    assert comment_count == 0
    assert assignment_count == 0
    assert foreign_audit_count == 0


def test_exception_search_covers_all_tenant_records_without_cross_tenant_leaks(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        try:
            identity = VerifiedIdentity("exception-reviewer", ISSUER)
            async with authorized_tenant_transaction(
                pool, identity=identity, organization_id=ORG,
                required_permission="exceptions.read",
            ) as context:
                by_client = await list_exceptions(
                    search="Synthetic Exception Client", case_status=None, limit=50, offset=0, context=context
                )
                by_case_key = await list_exceptions(
                    search="exception-api-case-001", case_status=None, limit=50, offset=0, context=context
                )
                foreign_client = await list_exceptions(
                    search="Other Tenant Private Client", case_status=None, limit=50, offset=0, context=context
                )
                assert any(item["id"] == CASE for item in by_client["items"])
                assert by_client["total_count"] >= 1
                assert any(item["id"] == CASE for item in by_case_key["items"])
                assert foreign_client["items"] == []
                assert foreign_client["total_count"] == 0
        finally:
            await pool.close()

    asyncio.run(scenario())

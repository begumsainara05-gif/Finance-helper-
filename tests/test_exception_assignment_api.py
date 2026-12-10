"""Unit tests for tenant-scoped, auditable exception assignment revocation."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from uuid import UUID

import pytest
from fastapi import HTTPException

from backend.app.api.routes.exceptions import revoke_exception_assignment
from backend.app.auth.authorization import AuthorizedTenantContext

CASE_ID = UUID("25000000-0000-4000-8000-000000000001")
ASSIGNMENT_ID = UUID("26000000-0000-4000-8000-000000000001")
CLIENT_ID = "24000000-0000-4000-8000-000000000001"
ASSIGNEE_ID = "23000000-0000-4000-8000-000000000002"
ASSIGNER_ID = "23000000-0000-4000-8000-000000000001"


class FakeCursor:
    def __init__(self, row):
        self.row = row

    async def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, *, updated_row=None, existing_row=None):
        self.updated_row = updated_row
        self.existing_row = existing_row
        self.statements = []

    async def execute(self, query, params=None):
        normalized = " ".join(query.split())
        self.statements.append((normalized, params))
        if "SELECT client_id::text FROM finance_helper_poc.exception_cases" in normalized:
            return FakeCursor((CLIENT_ID,))
        if normalized.startswith("UPDATE finance_helper_poc.exception_assignments"):
            return FakeCursor(self.updated_row)
        if normalized.startswith("SELECT id::text, assigned_user_id::text"):
            return FakeCursor(self.existing_row)
        return FakeCursor(None)


def _context(connection):
    return AuthorizedTenantContext(
        internal_user_id=ASSIGNER_ID,
        organization_id="22000000-0000-4000-8000-000000000001",
        role="reviewer",
        connection=connection,
    )


def test_revocation_updates_only_the_assignment_for_the_requested_case(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    revoked_at = datetime(2026, 12, 11, tzinfo=timezone.utc)
    row = (
        str(ASSIGNMENT_ID), ASSIGNEE_ID, ASSIGNER_ID, "revoked",
        revoked_at, revoked_at,
    )
    connection = FakeConnection(updated_row=row)

    result = asyncio.run(
        revoke_exception_assignment(CASE_ID, ASSIGNMENT_ID, _context(connection))
    )

    assert result["status"] == "revoked"
    assert result["assigned_user_id"] == ASSIGNEE_ID
    update_query, params = connection.statements[1]
    assert "WHERE id = %s AND exception_case_id = %s AND status = 'active'" in update_query
    assert params == (str(ASSIGNMENT_ID), str(CASE_ID))
    audit_query, audit_params = connection.statements[2]
    assert "INSERT INTO finance_helper_poc.audit_events" in audit_query
    assert audit_params[2] == "exception.assignment_revoked"


def test_repeated_revocation_is_idempotent_and_does_not_duplicate_audit(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    revoked_at = datetime(2026, 12, 10, tzinfo=timezone.utc)
    row = (
        str(ASSIGNMENT_ID), ASSIGNEE_ID, ASSIGNER_ID, "revoked",
        revoked_at, revoked_at,
    )
    connection = FakeConnection(existing_row=row)

    result = asyncio.run(
        revoke_exception_assignment(CASE_ID, ASSIGNMENT_ID, _context(connection))
    )

    assert result["status"] == "revoked"
    assert len(connection.statements) == 3
    assert not any("INSERT INTO finance_helper_poc.audit_events" in q for q, _ in connection.statements)


def test_assignment_from_another_case_is_not_disclosed(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    connection = FakeConnection(existing_row=None)

    with pytest.raises(HTTPException) as denied:
        asyncio.run(revoke_exception_assignment(CASE_ID, ASSIGNMENT_ID, _context(connection)))

    assert denied.value.status_code == 404
    assert len(connection.statements) == 3


def test_revocation_is_disabled_outside_development_poc(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    connection = FakeConnection()

    with pytest.raises(HTTPException) as disabled:
        asyncio.run(revoke_exception_assignment(CASE_ID, ASSIGNMENT_ID, _context(connection)))

    assert disabled.value.status_code == 503
    assert connection.statements == []

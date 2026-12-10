"""HTTP integration tests for the development-only tenant client API.

Only fabricated identities and workspace names are used. The tests run against
the disposable PostgreSQL service configured by the CI workflow.
"""
from __future__ import annotations

import os
from contextlib import contextmanager

import psycopg
import pytest
from fastapi.testclient import TestClient

from backend.app.auth.identity import require_verified_identity
from backend.app.auth.models import VerifiedIdentity
from backend.app.main import app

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


@contextmanager
def api_client(database_url: str, subject: str):
    """Use real tenant DB authorization while isolating JWT cryptography in this suite."""
    from backend.app import main

    os.environ["FINANCE_HELPER_DATABASE_URL"] = database_url
    identity = VerifiedIdentity(subject=subject, issuer=ISSUER)
    app.dependency_overrides[require_verified_identity] = lambda: identity
    try:
        with TestClient(main.app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(require_verified_identity, None)


def test_owner_can_create_list_and_archive_client_with_atomic_audit(database_url: str) -> None:
    with api_client(database_url, "client-api-owner-a") as client:
        headers = {"X-Organization-ID": ORG_A}
        created = client.post(
            "/api/v1/clients",
            headers=headers,
            json={"display_name": "  North    Branch  "},
        )
        assert created.status_code == 201
        record = created.json()
        assert record["display_name"] == "North Branch"
        assert record["status"] == "active"

        listed = client.get("/api/v1/clients", headers=headers)
        assert listed.status_code == 200
        assert [item["id"] for item in listed.json()["items"]] == [record["id"]]

        archived = client.post(
            f"/api/v1/clients/{record['id']}/archive",
            headers=headers,
        )
        assert archived.status_code == 200
        assert archived.json()["status"] == "archived"

        # Archiving an already archived client is safe and does not duplicate audit events.
        archived_again = client.post(
            f"/api/v1/clients/{record['id']}/archive",
            headers=headers,
        )
        assert archived_again.status_code == 200
        assert archived_again.json()["status"] == "archived"

    with psycopg.connect(database_url) as connection:
        events = connection.execute(
            """
            SELECT event_type
            FROM finance_helper_poc.audit_events
            WHERE organization_id = %s AND entity_id = %s
            ORDER BY occurred_at, event_type
            """,
            (ORG_A, record["id"]),
        ).fetchall()
    assert sorted(event[0] for event in events) == ["client.archived", "client.created"]


def test_viewer_can_read_but_cannot_create_or_archive_clients(database_url: str) -> None:
    with api_client(database_url, "client-api-viewer-a") as client:
        headers = {"X-Organization-ID": ORG_A}
        listed = client.get("/api/v1/clients", headers=headers)
        assert listed.status_code == 200

        created = client.post(
            "/api/v1/clients",
            headers=headers,
            json={"display_name": "Viewer Must Not Create"},
        )
        assert created.status_code == 403

        denied_archive = client.post(
            f"/api/v1/clients/{CLIENT_B}/archive",
            headers=headers,
        )
        assert denied_archive.status_code == 403


def test_user_cannot_select_another_organization_without_membership(database_url: str) -> None:
    with api_client(database_url, "client-api-owner-a") as client:
        response = client.get(
            "/api/v1/clients",
            headers={"X-Organization-ID": ORG_B},
        )
    assert response.status_code == 403


def test_client_input_rejects_blank_and_extra_fields(database_url: str) -> None:
    with api_client(database_url, "client-api-owner-a") as client:
        headers = {"X-Organization-ID": ORG_A}
        blank = client.post("/api/v1/clients", headers=headers, json={"display_name": "   "})
        extra = client.post(
            "/api/v1/clients",
            headers=headers,
            json={"display_name": "Valid", "organization_id": ORG_B},
        )
    assert blank.status_code == 422
    assert extra.status_code == 422

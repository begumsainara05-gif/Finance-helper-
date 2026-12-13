"""Integration coverage for verified organization and owner/admin member directories."""
from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace
from uuid import UUID

import psycopg
import pytest
from fastapi import HTTPException

from backend.app.api.routes.auth import list_organization_members, list_organizations
from backend.app.auth.models import VerifiedIdentity
from backend.app.db.postgres import PostgresSettings, open_postgres_pool

ISSUER = "https://organization-directory.example.test/"
ORG = "18000000-0000-4000-8000-000000000001"
OWNER = "18100000-0000-4000-8000-000000000001"
REVIEWER = "18100000-0000-4000-8000-000000000002"
REVOKED = "18100000-0000-4000-8000-000000000003"


@pytest.fixture(scope="module")
def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.skip("DATABASE_URL is required for organization directory integration tests")
    return value


@pytest.fixture(scope="module", autouse=True)
def seed_directory_fixtures(database_url: str) -> None:
    with psycopg.connect(database_url) as connection:
        with connection.transaction():
            connection.execute(
                "INSERT INTO finance_helper_poc.organizations (id,name) VALUES (%s,'Directory API Org') ON CONFLICT (id) DO NOTHING",
                (ORG,),
            )
            connection.execute(
                "INSERT INTO finance_helper_poc.users (id) VALUES (%s),(%s),(%s) ON CONFLICT (id) DO NOTHING",
                (OWNER, REVIEWER, REVOKED),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.memberships (organization_id,user_id,role,status)
                VALUES (%s,%s,'owner','active'),(%s,%s,'reviewer','active'),(%s,%s,'admin','revoked')
                ON CONFLICT (organization_id,user_id) DO UPDATE SET role=EXCLUDED.role,status=EXCLUDED.status
                """,
                (ORG, OWNER, ORG, REVIEWER, ORG, REVOKED),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.external_identities (user_id,issuer,subject)
                VALUES (%s,%s,'directory-owner'),(%s,%s,'directory-reviewer')
                ON CONFLICT (issuer,subject) DO UPDATE SET user_id=EXCLUDED.user_id
                """,
                (OWNER, ISSUER, REVIEWER, ISSUER),
            )


async def open_test_pool(database_url: str):
    return await open_postgres_pool(
        PostgresSettings(conninfo=database_url, min_size=1, max_size=3, timeout=5.0)
    )


def _request(pool):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(postgres_pool=pool)))


def test_verified_user_sees_only_active_linked_organizations(database_url: str, monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")

    async def scenario():
        pool = await open_test_pool(database_url)
        try:
            result = await list_organizations(_request(pool), VerifiedIdentity("directory-owner", ISSUER))
            assert result == {"items": [{"id": ORG, "name": "Directory API Org", "role": "owner"}]}
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_only_owner_admin_can_list_active_member_ids(database_url: str, monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")

    async def scenario():
        pool = await open_test_pool(database_url)
        try:
            owner_result = await list_organization_members(
                UUID(ORG), _request(pool), VerifiedIdentity("directory-owner", ISSUER)
            )
            assert {item["user_id"] for item in owner_result["items"]} == {OWNER, REVIEWER}
            assert all(item["role"] in {"owner", "reviewer"} for item in owner_result["items"])
            assert all("@" not in item["label"] for item in owner_result["items"])

            with pytest.raises(HTTPException) as denied:
                await list_organization_members(
                    UUID(ORG), _request(pool), VerifiedIdentity("directory-reviewer", ISSUER)
                )
            assert denied.value.status_code == 403
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_unmapped_identity_cannot_enumerate_organizations(database_url: str, monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")

    async def scenario():
        pool = await open_test_pool(database_url)
        try:
            with pytest.raises(HTTPException) as denied:
                await list_organizations(_request(pool), VerifiedIdentity("unknown-directory-subject", ISSUER))
            assert denied.value.status_code == 403
        finally:
            await pool.close()

    asyncio.run(scenario())

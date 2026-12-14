"""Synthetic PostgreSQL tests for persistent CSV imports and idempotency."""
from __future__ import annotations

import asyncio
import os
from uuid import UUID

import psycopg
import pytest
from fastapi import HTTPException

from backend.app.api.routes.imports import get_import, list_imports, persist_csv_import
from backend.app.auth.authorization import authorized_tenant_transaction
from backend.app.auth.models import VerifiedIdentity
from backend.app.db.postgres import PostgresSettings, open_postgres_pool

ISSUER = "https://persistent-import.example.test/"
ORG = "a1000000-0000-4000-8000-000000000001"
USER = "a2000000-0000-4000-8000-000000000001"
CLIENT = "a3000000-0000-4000-8000-000000000001"
SUBJECT = "persistent-import-preparer"
OTHER_ORG = "b1000000-0000-4000-8000-000000000002"
OTHER_USER = "b2000000-0000-4000-8000-000000000002"
OTHER_SUBJECT = "persistent-import-other-tenant"


@pytest.fixture(scope="module")
def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.skip("DATABASE_URL is required for import API PostgreSQL integration tests")
    return value


@pytest.fixture(scope="module", autouse=True)
def seed_import_fixtures(database_url: str) -> None:
    with psycopg.connect(database_url) as connection:
        with connection.transaction():
            connection.execute(
                "INSERT INTO finance_helper_poc.organizations (id, name) VALUES (%s, 'Persistent Import Test Org') ON CONFLICT DO NOTHING",
                (ORG,),
            )
            connection.execute(
                "INSERT INTO finance_helper_poc.users (id) VALUES (%s) ON CONFLICT DO NOTHING",
                (USER,),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.memberships (organization_id, user_id, role, status)
                VALUES (%s, %s, 'preparer', 'active')
                ON CONFLICT (organization_id, user_id)
                DO UPDATE SET role = EXCLUDED.role, status = EXCLUDED.status
                """,
                (ORG, USER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject)
                VALUES (%s, %s, %s)
                ON CONFLICT (issuer, subject) DO UPDATE SET user_id = EXCLUDED.user_id
                """,
                (USER, ISSUER, SUBJECT),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.clients (id, organization_id, display_name, status)
                VALUES (%s, %s, 'Persistent Import Client', 'active')
                ON CONFLICT (id) DO UPDATE SET status = 'active'
                """,
                (CLIENT, ORG),
            )
            connection.execute(
                "INSERT INTO finance_helper_poc.organizations (id, name) VALUES (%s, 'Persistent Import Other Org') ON CONFLICT DO NOTHING",
                (OTHER_ORG,),
            )
            connection.execute(
                "INSERT INTO finance_helper_poc.users (id) VALUES (%s) ON CONFLICT DO NOTHING",
                (OTHER_USER,),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.memberships (organization_id, user_id, role, status)
                VALUES (%s, %s, 'reviewer', 'active')
                ON CONFLICT (organization_id, user_id)
                DO UPDATE SET role = EXCLUDED.role, status = EXCLUDED.status
                """,
                (OTHER_ORG, OTHER_USER),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject)
                VALUES (%s, %s, %s)
                ON CONFLICT (issuer, subject) DO UPDATE SET user_id = EXCLUDED.user_id
                """,
                (OTHER_USER, ISSUER, OTHER_SUBJECT),
            )


def open_pool(database_url: str):
    return open_postgres_pool(
        PostgresSettings(conninfo=database_url, min_size=1, max_size=3, timeout=5.0)
    )


def csv_text(invoice_number: str = "INV-100", taxable_value: str = "125.00") -> bytes:
    return (
        "supplier_gstin,recipient_gstin,document_type,invoice_number,invoice_date,"
        "taxable_value,igst,cgst,sgst,cess\n"
        f"22AAAAA0000A1Z5,22BBBBB0000B1Z5,invoice,{invoice_number},2026-01-15,"
        f"{taxable_value},0,0,0,0\n"
    ).encode("utf-8")


def test_import_persists_normalized_rows_and_enforces_idempotency(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(SUBJECT, ISSUER),
                organization_id=ORG,
                required_permission="imports.create",
            ) as context:
                first = await persist_csv_import(
                    csv_text(), client_id=UUID(CLIENT), source_type="gstr2b",
                    idempotency_key="persistent-import-once", context=context,
                )
                replay = await persist_csv_import(
                    csv_text(), client_id=UUID(CLIENT), source_type="gstr2b",
                    idempotency_key="persistent-import-once", context=context,
                )
                assert first["id"] == replay["id"]
                assert replay["idempotent_replay"] is True
                assert first["status"] == "completed"
                assert first["valid_record_count"] == 1
                assert first["invalid_record_count"] == 0
                assert first["original_file_bytes_retained"] is False

                with pytest.raises(HTTPException) as conflict:
                    await persist_csv_import(
                        csv_text(invoice_number="INV-CHANGED"),
                        client_id=UUID(CLIENT), source_type="gstr2b",
                        idempotency_key="persistent-import-once", context=context,
                    )
                assert conflict.value.status_code == 409

                cursor = await context.connection.execute(
                    """
                    SELECT source_row_number, record_data->>'invoice_number'
                    FROM finance_helper_poc.source_records
                    WHERE import_job_id = %s
                    """,
                    (first["id"],),
                )
                rows = await cursor.fetchall()
                assert rows == [(2, "INV-100")]
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_all_invalid_csv_is_recorded_as_failed_import_without_source_rows(database_url: str) -> None:
    bad = csv_text().replace(b"22AAAAA0000A1Z5", b"NOT-A-GSTIN")
    async def scenario() -> None:
        pool = await open_pool(database_url)
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(SUBJECT, ISSUER),
                organization_id=ORG,
                required_permission="imports.create",
            ) as context:
                result = await persist_csv_import(
                    bad, client_id=UUID(CLIENT), source_type="purchase_register",
                    idempotency_key="persistent-import-invalid", context=context,
                )
                assert result["status"] == "failed"
                assert result["failure_code"] == "no_valid_records"
                assert result["valid_record_count"] == 0
                assert result["invalid_record_count"] == 1
                assert len(result["validation_summary"]["errors"]) == 1
                cursor = await context.connection.execute(
                    "SELECT count(*) FROM finance_helper_poc.source_records WHERE import_job_id = %s",
                    (result["id"],),
                )
                assert (await cursor.fetchone())[0] == 0
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_import_rejects_archived_client(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        try:
            with psycopg.connect(database_url) as connection:
                connection.execute(
                    "UPDATE finance_helper_poc.clients SET status = 'archived' WHERE id = %s",
                    (CLIENT,),
                )
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(SUBJECT, ISSUER),
                organization_id=ORG,
                required_permission="imports.create",
            ) as context:
                with pytest.raises(HTTPException) as rejected:
                    await persist_csv_import(
                        csv_text(), client_id=UUID(CLIENT), source_type="gstr2b",
                        idempotency_key="persistent-import-archived", context=context,
                    )
                assert rejected.value.status_code == 409
        finally:
            with psycopg.connect(database_url) as connection:
                connection.execute(
                    "UPDATE finance_helper_poc.clients SET status = 'active' WHERE id = %s",
                    (CLIENT,),
                )
            await pool.close()

    asyncio.run(scenario())

def test_concurrent_first_requests_with_same_idempotency_key_create_one_import(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        try:
            async def submit():
                async with authorized_tenant_transaction(
                    pool,
                    identity=VerifiedIdentity(SUBJECT, ISSUER),
                    organization_id=ORG,
                    required_permission="imports.create",
                ) as context:
                    return await persist_csv_import(
                        csv_text(invoice_number="INV-CONCURRENT"),
                        client_id=UUID(CLIENT),
                        source_type="gstr2b",
                        idempotency_key="persistent-import-concurrent-first-request",
                        context=context,
                    )

            first, second = await asyncio.gather(submit(), submit())
            assert first["id"] == second["id"]
            assert sorted([first["idempotent_replay"], second["idempotent_replay"]]) == [False, True]

            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(SUBJECT, ISSUER),
                organization_id=ORG,
                required_permission="reconciliation.read",
            ) as context:
                cursor = await context.connection.execute(
                    """
                    SELECT count(*)
                    FROM finance_helper_poc.import_jobs
                    WHERE organization_id = %s
                      AND idempotency_key = %s
                    """,
                    (ORG, "persistent-import-concurrent-first-request"),
                )
                assert (await cursor.fetchone())[0] == 1
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_import_rows_are_invisible_to_a_different_active_tenant(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(SUBJECT, ISSUER),
                organization_id=ORG,
                required_permission="imports.create",
            ) as owner_context:
                created = await persist_csv_import(
                    csv_text(invoice_number="INV-TENANT-BOUNDARY"),
                    client_id=UUID(CLIENT),
                    source_type="gstr2b",
                    idempotency_key="persistent-import-tenant-boundary",
                    context=owner_context,
                )

            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(OTHER_SUBJECT, ISSUER),
                organization_id=OTHER_ORG,
                required_permission="reconciliation.read",
            ) as other_context:
                hidden_job = await other_context.connection.execute(
                    "SELECT id FROM finance_helper_poc.import_jobs WHERE id = %s",
                    (created["id"],),
                )
                assert await hidden_job.fetchone() is None

                hidden_rows = await other_context.connection.execute(
                    "SELECT count(*) FROM finance_helper_poc.source_records WHERE import_job_id = %s",
                    (created["id"],),
                )
                assert (await hidden_rows.fetchone())[0] == 0

                # Exercise the actual read operations as well as direct RLS visibility.
                history = await list_imports(
                    client_id=None, limit=1, offset=0, context=other_context
                )
                later_page = await list_imports(
                    client_id=None, limit=1, offset=10_000, context=other_context
                )
                assert created["id"] not in {item["id"] for item in history["items"]}
                assert later_page["items"] == []
                with pytest.raises(HTTPException) as hidden_detail:
                    await get_import(UUID(created["id"]), other_context)
                assert hidden_detail.value.status_code == 404

        finally:
            await pool.close()

    asyncio.run(scenario())



def test_import_helper_enforces_empty_and_oversized_content_limits(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(SUBJECT, ISSUER),
                organization_id=ORG,
                required_permission="imports.create",
            ) as context:
                with pytest.raises(HTTPException) as empty:
                    await persist_csv_import(
                        b"", client_id=UUID(CLIENT), source_type="gstr2b",
                        idempotency_key="persistent-import-empty-helper", context=context,
                    )
                assert empty.value.status_code == 422
                assert empty.value.detail == "CSV file is empty."

                with pytest.raises(HTTPException) as oversized:
                    await persist_csv_import(
                        b"x" * (4 * 1024 * 1024 + 1), client_id=UUID(CLIENT),
                        source_type="gstr2b",
                        idempotency_key="persistent-import-oversized-helper", context=context,
                    )
                assert oversized.value.status_code == 413
                assert oversized.value.detail == "CSV exceeds the 4 MB limit."

                cursor = await context.connection.execute(
                    "SELECT count(*) FROM finance_helper_poc.import_jobs WHERE organization_id = %s AND idempotency_key IN (%s, %s)",
                    (ORG, "persistent-import-empty-helper", "persistent-import-oversized-helper"),
                )
                assert (await cursor.fetchone())[0] == 0
        finally:
            await pool.close()

    asyncio.run(scenario())

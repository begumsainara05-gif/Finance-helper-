"""Synthetic PostgreSQL tests for persisted reconciliation runs and lineage."""
from __future__ import annotations

import asyncio
import os
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi import HTTPException

from backend.app.api.routes.imports import persist_csv_import
from backend.app.api.routes.reconciliation_runs import (
    ReconciliationRunCreate,
    create_persistent_reconciliation_run,
    get_reconciliation_run,
    list_reconciliation_runs,
)
from backend.app.auth.authorization import authorized_tenant_transaction
from backend.app.auth.models import VerifiedIdentity
from backend.app.db.postgres import PostgresSettings, open_postgres_pool

ISSUER = "https://persistent-run.example.test/"
ORG = "b1000000-0000-4000-8000-000000000001"
OTHER_ORG = "b1000000-0000-4000-8000-000000000002"
OTHER_USER = "b2000000-0000-4000-8000-000000000002"
OTHER_CLIENT = "b3000000-0000-4000-8000-000000000002"
OTHER_SUBJECT = "persistent-run-other-tenant"
USER = "b2000000-0000-4000-8000-000000000001"
CLIENT = "b3000000-0000-4000-8000-000000000001"
SUBJECT = "persistent-run-preparer"


@pytest.fixture(scope="module")
def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.skip("DATABASE_URL is required for reconciliation API PostgreSQL integration tests")
    return value


@pytest.fixture(scope="module", autouse=True)
def seed_run_fixtures(database_url: str) -> None:
    with psycopg.connect(database_url) as connection:
        with connection.transaction():
            connection.execute(
                "INSERT INTO finance_helper_poc.organizations (id, name) VALUES (%s, 'Persistent Run Test Org') ON CONFLICT DO NOTHING",
                (ORG,),
            )
            connection.execute(
                "INSERT INTO finance_helper_poc.organizations (id, name) VALUES (%s, 'Persistent Run Other Org') ON CONFLICT DO NOTHING",
                (OTHER_ORG,),
            )
            connection.execute(
                "INSERT INTO finance_helper_poc.users (id) VALUES (%s), (%s) ON CONFLICT DO NOTHING",
                (USER, OTHER_USER),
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
                (USER, ISSUER, SUBJECT),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.external_identities (user_id, issuer, subject)
                VALUES (%s, %s, %s)
                ON CONFLICT (issuer, subject) DO UPDATE SET user_id = EXCLUDED.user_id
                """,
                (OTHER_USER, ISSUER, OTHER_SUBJECT),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.clients (id, organization_id, display_name, status)
                VALUES (%s, %s, 'Persistent Run Client', 'active')
                ON CONFLICT (id) DO UPDATE SET status = 'active'
                """,
                (CLIENT, ORG),
            )
            connection.execute(
                """
                INSERT INTO finance_helper_poc.clients (id, organization_id, display_name, status)
                VALUES (%s, %s, 'Persistent Run Other Client', 'active')
                ON CONFLICT (id) DO UPDATE SET status = 'active'
                """,
                (OTHER_CLIENT, OTHER_ORG),
            )


def open_pool(database_url: str):
    return open_postgres_pool(
        PostgresSettings(conninfo=database_url, min_size=1, max_size=4, timeout=5.0)
    )


def csv_bytes(rows: list[tuple[str, str]]) -> bytes:
    header = (
        "supplier_gstin,recipient_gstin,document_type,invoice_number,invoice_date,"
        "taxable_value,igst,cgst,sgst,cess\n"
    )
    lines = [
        f"22AAAAA0000A1Z5,22BBBBB0000B1Z5,invoice,{number},2026-01-15,{amount},0,0,0,0"
        for number, amount in rows
    ]
    return (header + "\n".join(lines) + "\n").encode("utf-8")


def test_reconciliation_persists_results_exceptions_and_idempotent_replay(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(SUBJECT, ISSUER),
                organization_id=ORG,
                required_permission="imports.create",
            ) as context:
                gstr = await persist_csv_import(
                    csv_bytes([("INV-1", "100.00"), ("INV-2", "200.00")]),
                    client_id=UUID(CLIENT), source_type="gstr2b",
                    idempotency_key="run-gstr-import", context=context,
                )
                purchase = await persist_csv_import(
                    csv_bytes([("INV-1", "110.00")]),
                    client_id=UUID(CLIENT), source_type="purchase_register",
                    idempotency_key="run-purchase-import", context=context,
                )
                assert gstr["status"] == "completed"
                assert purchase["status"] == "completed"

            payload = ReconciliationRunCreate(
                client_id=UUID(CLIENT),
                gstr2b_import_job_id=UUID(gstr["id"]),
                purchase_register_import_job_id=UUID(purchase["id"]),
            )
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(SUBJECT, ISSUER),
                organization_id=ORG,
                required_permission="reconciliation.run",
            ) as context:
                first = await create_persistent_reconciliation_run(
                    payload, idempotency_key="persistent-run-once", context=context
                )
                replay = await create_persistent_reconciliation_run(
                    payload, idempotency_key="persistent-run-once", context=context
                )
                assert first["id"] == replay["id"]
                assert replay["idempotent_replay"] is True
                assert first["status"] == "completed"
                assert first["result_count"] == 2
                assert first["category_counts"]["partial"] == 1
                assert first["category_counts"]["missing_purchase_register"] == 1
                assert first["exception_count"] == 2

                from backend.app.api.routes.reconciliation_runs import list_reconciliation_runs
                history = await list_reconciliation_runs(
                    client_id=UUID(CLIENT), limit=50, offset=0, context=context
                )
                assert any(item["id"] == first["id"] for item in history["items"])
                assert history["total_count"] >= 1

                detail = await get_reconciliation_run(
                    UUID(first["id"]), limit=100, offset=0, context=context
                )
                assert len(detail["matches"]) == 2
                assert all(item["difference_summary"]["gstr2b_source_record_ids"] for item in detail["matches"])

                with pytest.raises(HTTPException) as conflict:
                    await create_persistent_reconciliation_run(
                        ReconciliationRunCreate(
                            client_id=UUID("b3000000-0000-4000-8000-000000000099"),
                            gstr2b_import_job_id=UUID(gstr["id"]),
                            purchase_register_import_job_id=UUID(purchase["id"]),
                        ),
                        idempotency_key="persistent-run-once",
                        context=context,
                    )
                assert conflict.value.status_code == 409

            # A separate active tenant must not see the run in any page or by UUID.
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(OTHER_SUBJECT, ISSUER),
                organization_id=OTHER_ORG,
                required_permission="reconciliation.read",
            ) as other_context:
                foreign_history = await list_reconciliation_runs(
                    client_id=None, limit=1, offset=0, context=other_context
                )
                foreign_later_page = await list_reconciliation_runs(
                    client_id=None, limit=1, offset=10_000, context=other_context
                )
                assert first["id"] not in {item["id"] for item in foreign_history["items"]}
                assert foreign_later_page["items"] == []
                with pytest.raises(HTTPException) as hidden_run:
                    await get_reconciliation_run(
                        UUID(first["id"]), limit=100, offset=0, context=other_context
                    )
                assert hidden_run.value.status_code == 404
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_reconciliation_rejects_imports_for_different_clients(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        try:
            with psycopg.connect(database_url) as connection:
                cursor = connection.execute(
                    """
                    INSERT INTO finance_helper_poc.clients (organization_id, display_name, status)
                    VALUES (%s, 'Other Import Client', 'active')
                    RETURNING id::text
                    """,
                    (ORG,),
                )
                other_client_id = cursor.fetchone()[0]
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(SUBJECT, ISSUER),
                organization_id=ORG,
                required_permission="imports.create",
            ) as context:
                gstr = await persist_csv_import(
                    csv_bytes([("OTHER-1", "100.00")]),
                    client_id=UUID(other_client_id), source_type="gstr2b",
                    idempotency_key="run-other-client-import", context=context,
                )
                purchase = await persist_csv_import(
                    csv_bytes([("MAIN-1", "100.00")]),
                    client_id=UUID(CLIENT), source_type="purchase_register",
                    idempotency_key="run-main-client-import", context=context,
                )
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(SUBJECT, ISSUER),
                organization_id=ORG,
                required_permission="reconciliation.run",
            ) as context:
                with pytest.raises(HTTPException) as rejected:
                    await create_persistent_reconciliation_run(
                        ReconciliationRunCreate(
                            client_id=UUID(CLIENT),
                            gstr2b_import_job_id=UUID(gstr["id"]),
                            purchase_register_import_job_id=UUID(purchase["id"]),
                        ),
                        idempotency_key="run-cross-client-rejected",
                        context=context,
                    )
                assert rejected.value.status_code == 422
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_concurrent_first_reconciliation_requests_create_one_run(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        suffix = uuid4().hex[:12]
        idempotency_key = f"run-concurrent-{suffix}"
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(SUBJECT, ISSUER),
                organization_id=ORG,
                required_permission="imports.create",
            ) as context:
                gstr = await persist_csv_import(
                    csv_bytes([("INV-CONCURRENT", "100.00")]),
                    client_id=UUID(CLIENT), source_type="gstr2b",
                    idempotency_key=f"run-concurrent-gstr-{suffix}", context=context,
                )
                purchase = await persist_csv_import(
                    csv_bytes([("INV-CONCURRENT", "100.00")]),
                    client_id=UUID(CLIENT), source_type="purchase_register",
                    idempotency_key=f"run-concurrent-purchase-{suffix}", context=context,
                )

            payload = ReconciliationRunCreate(
                client_id=UUID(CLIENT),
                gstr2b_import_job_id=UUID(gstr["id"]),
                purchase_register_import_job_id=UUID(purchase["id"]),
            )

            async def submit():
                async with authorized_tenant_transaction(
                    pool,
                    identity=VerifiedIdentity(SUBJECT, ISSUER),
                    organization_id=ORG,
                    required_permission="reconciliation.run",
                ) as context:
                    return await create_persistent_reconciliation_run(
                        payload, idempotency_key=idempotency_key, context=context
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
                    FROM finance_helper_poc.reconciliation_runs
                    WHERE organization_id = %s AND idempotency_key = %s
                    """,
                    (ORG, idempotency_key),
                )
                assert (await cursor.fetchone())[0] == 1
        finally:
            await pool.close()

    asyncio.run(scenario())


class _AbortTransactionForTest(Exception):
    """Force the authorized transaction to roll back after persistence."""


def test_import_persistence_rolls_back_all_rows_and_audit_on_late_failure(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        suffix = uuid4().hex[:12]
        idempotency_key = f"rollback-import-{suffix}"
        import_id: str | None = None
        try:
            with pytest.raises(_AbortTransactionForTest):
                async with authorized_tenant_transaction(
                    pool,
                    identity=VerifiedIdentity(SUBJECT, ISSUER),
                    organization_id=ORG,
                    required_permission="imports.create",
                ) as context:
                    result = await persist_csv_import(
                        csv_bytes([(f"ROLLBACK-{suffix}", "125.50")]),
                        client_id=UUID(CLIENT),
                        source_type="gstr2b",
                        idempotency_key=idempotency_key,
                        context=context,
                    )
                    import_id = result["id"]
                    raise _AbortTransactionForTest()

            assert import_id is not None
            with psycopg.connect(database_url) as connection:
                job_count = connection.execute(
                    """
                    SELECT count(*) FROM finance_helper_poc.import_jobs
                    WHERE organization_id = %s AND idempotency_key = %s
                    """,
                    (ORG, idempotency_key),
                ).fetchone()[0]
                record_count = connection.execute(
                    """
                    SELECT count(*) FROM finance_helper_poc.source_records
                    WHERE organization_id = %s AND import_job_id = %s
                    """,
                    (ORG, import_id),
                ).fetchone()[0]
                audit_count = connection.execute(
                    """
                    SELECT count(*) FROM finance_helper_poc.audit_events
                    WHERE organization_id = %s AND entity_id = %s
                    """,
                    (ORG, import_id),
                ).fetchone()[0]
            assert job_count == 0
            assert record_count == 0
            assert audit_count == 0
        finally:
            await pool.close()

    asyncio.run(scenario())


def test_reconciliation_run_results_exceptions_and_audit_roll_back_together(database_url: str) -> None:
    async def scenario() -> None:
        pool = await open_pool(database_url)
        suffix = uuid4().hex[:12]
        idempotency_key = f"rollback-run-{suffix}"
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(SUBJECT, ISSUER),
                organization_id=ORG,
                required_permission="imports.create",
            ) as context:
                gstr = await persist_csv_import(
                    csv_bytes([(f"ROLLBACK-RUN-{suffix}", "100.00")]),
                    client_id=UUID(CLIENT),
                    source_type="gstr2b",
                    idempotency_key=f"{idempotency_key}-gstr",
                    context=context,
                )
                purchase = await persist_csv_import(
                    csv_bytes([(f"ROLLBACK-RUN-{suffix}", "110.00")]),
                    client_id=UUID(CLIENT),
                    source_type="purchase_register",
                    idempotency_key=f"{idempotency_key}-purchase",
                    context=context,
                )

            run_id: str | None = None
            with pytest.raises(_AbortTransactionForTest):
                async with authorized_tenant_transaction(
                    pool,
                    identity=VerifiedIdentity(SUBJECT, ISSUER),
                    organization_id=ORG,
                    required_permission="reconciliation.run",
                ) as context:
                    result = await create_persistent_reconciliation_run(
                        ReconciliationRunCreate(
                            client_id=UUID(CLIENT),
                            gstr2b_import_job_id=UUID(gstr["id"]),
                            purchase_register_import_job_id=UUID(purchase["id"]),
                        ),
                        idempotency_key=idempotency_key,
                        context=context,
                    )
                    run_id = result["id"]
                    raise _AbortTransactionForTest()

            assert run_id is not None
            with psycopg.connect(database_url) as connection:
                run_count = connection.execute(
                    """
                    SELECT count(*) FROM finance_helper_poc.reconciliation_runs
                    WHERE organization_id = %s AND id = %s
                    """,
                    (ORG, run_id),
                ).fetchone()[0]
                match_count = connection.execute(
                    """
                    SELECT count(*) FROM finance_helper_poc.match_results
                    WHERE organization_id = %s AND reconciliation_run_id = %s
                    """,
                    (ORG, run_id),
                ).fetchone()[0]
                exception_count = connection.execute(
                    """
                    SELECT count(*) FROM finance_helper_poc.exception_cases
                    WHERE organization_id = %s AND reconciliation_run_id = %s
                    """,
                    (ORG, run_id),
                ).fetchone()[0]
                audit_count = connection.execute(
                    """
                    SELECT count(*) FROM finance_helper_poc.audit_events
                    WHERE organization_id = %s AND entity_id = %s
                    """,
                    (ORG, run_id),
                ).fetchone()[0]
            assert run_count == 0
            assert match_count == 0
            assert exception_count == 0
            assert audit_count == 0
        finally:
            await pool.close()

    asyncio.run(scenario())

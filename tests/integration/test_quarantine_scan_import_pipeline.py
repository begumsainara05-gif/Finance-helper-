"""End-to-end synthetic PostgreSQL test for quarantine → scan → clean import."""
from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import psycopg
import pytest

from backend.app.api.routes.imports import persist_quarantined_file
from backend.app.auth.authorization import authorized_tenant_transaction
from backend.app.auth.models import VerifiedIdentity
from backend.app.db.postgres import PostgresSettings, open_postgres_pool
from backend.app.security.file_scan_policy import ScanEvidence
from backend.app.workers.clean_file_import_worker import run_one_import_job
from backend.app.workers.file_scan_worker import run_one_scan_job


ISSUER = "https://quarantine-pipeline.example.test/"
ORG = "c1000000-0000-4000-8000-000000000001"
USER = "c2000000-0000-4000-8000-000000000001"
CLIENT = "c3000000-0000-4000-8000-000000000001"
SUBJECT = "quarantine-pipeline-preparer"
CONTENT = (
    b"supplier_gstin,recipient_gstin,document_type,invoice_number,invoice_date,"
    b"taxable_value,igst,cgst,sgst,cess\n"
    b"22AAAAA0000A1Z5,22BBBBB0000B1Z5,invoice,PIPELINE-INV-1,2026-01-15,"
    b"125.00,0,0,0,0\n"
)


@pytest.fixture(scope="module")
def database_url() -> str:
    import os

    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.skip("DATABASE_URL is required for quarantine pipeline integration tests")
    return value


@pytest.fixture(scope="module", autouse=True)
def seed_pipeline_identity(database_url: str) -> None:
    with psycopg.connect(database_url) as connection:
        with connection.transaction():
            connection.execute(
                "INSERT INTO finance_helper_poc.organizations (id, name) VALUES (%s, 'Quarantine Pipeline Test Org') ON CONFLICT DO NOTHING",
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
                VALUES (%s, %s, 'Quarantine Pipeline Client', 'active')
                ON CONFLICT (id) DO UPDATE SET status = 'active'
                """,
                (CLIENT, ORG),
            )


class FakeStorage:
    settings = SimpleNamespace(region="ap-south-1", bucket="synthetic-quarantine")

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.put_calls: list[dict] = []
        self.read_calls: list[dict] = []

    def put_quarantined_object(self, *, source_file_id, content, expected_sha256=None):
        digest = hashlib.sha256(content).hexdigest()
        assert expected_sha256 == digest
        object_key = f"quarantine/{source_file_id}/synthetic-object"
        version_id = f"synthetic-version-{source_file_id}"
        self.objects[(object_key, version_id)] = content
        self.put_calls.append({"object_key": object_key, "version_id": version_id})
        return SimpleNamespace(
            object_key=object_key,
            version_id=version_id,
            sha256=digest,
            byte_size=len(content),
        )

    def read_exact_version(self, *, object_key, version_id, expected_sha256, expected_size):
        self.read_calls.append({
            "object_key": object_key,
            "version_id": version_id,
            "expected_sha256": expected_sha256,
            "expected_size": expected_size,
        })
        content = self.objects[(object_key, version_id)]
        assert len(content) == expected_size
        assert hashlib.sha256(content).hexdigest() == expected_sha256
        return content

    def delete_exact_version(self, *, object_key, version_id):
        self.objects.pop((object_key, version_id), None)
        return {"version_id": version_id, "delete_marker": False, "request_id": "synthetic"}


class FakeScanner:
    def __init__(self) -> None:
        self.calls = []

    def scan(self, identity, content, *, correlation_id):
        self.calls.append((identity, content, correlation_id))
        now = datetime.now(timezone.utc)
        digest = hashlib.sha256(content).hexdigest()
        return ScanEvidence(
            source_file_id=identity.source_file_id,
            object_version=identity.object_version,
            object_sha256=digest,
            scanned_object_version=identity.object_version,
            scanned_sha256=digest,
            scanner_product="SyntheticTestScanner",
            scanner_version="1.0-test",
            signature_database_version="synthetic-signatures-1",
            signature_updated_at=now - timedelta(minutes=1),
            verdict="clean",
            started_at=now - timedelta(seconds=2),
            completed_at=now - timedelta(seconds=1),
            correlation_id=correlation_id,
            failure_code=None,
        )


def assume_role(connection, role: str) -> None:
    allowed = {
        "finance_helper_intake_worker",
        "finance_helper_scanner_worker",
        "finance_helper_parser_worker",
    }
    if role not in allowed:
        raise ValueError("Unexpected worker role.")
    connection.execute(f"SET ROLE {role}")
    connection.commit()


def test_quarantine_upload_scans_and_imports_through_separate_worker_roles(database_url: str) -> None:
    async def upload(storage: FakeStorage) -> dict:
        pool = await open_postgres_pool(
            PostgresSettings(conninfo=database_url, min_size=1, max_size=2, timeout=5.0)
        )
        try:
            async with authorized_tenant_transaction(
                pool,
                identity=VerifiedIdentity(SUBJECT, ISSUER),
                organization_id=ORG,
                required_permission="imports.create",
            ) as context:
                return await persist_quarantined_file(
                    CONTENT,
                    client_id=UUID(CLIENT),
                    source_type="gstr2b",
                    idempotency_key=f"pipeline-{uuid4().hex}",
                    context=context,
                    storage=storage,
                )
        finally:
            await pool.close()

    storage = FakeStorage()
    scanner = FakeScanner()
    uploaded = asyncio.run(upload(storage))
    source_file_id = uploaded["id"]
    assert uploaded["scan_state"] == "quarantined"
    assert uploaded["scan_dispatch_pending"] is True
    assert len(storage.put_calls) == 1

    # Intake dispatcher has only the intake role and only enqueues work.
    with psycopg.connect(database_url) as intake_connection:
        assume_role(intake_connection, "finance_helper_intake_worker")
        queued = intake_connection.execute(
            "SELECT finance_helper_poc.enqueue_source_file_scan_jobs(%s)", (100,)
        ).fetchone()[0]
        assert queued >= 1

    # Scanner role claims the exact immutable version, reads it and records
    # lease-fenced scan evidence. It has no parser or retention permissions.
    with psycopg.connect(database_url) as scanner_connection:
        assume_role(scanner_connection, "finance_helper_scanner_worker")
        assert run_one_scan_job(scanner_connection, storage, scanner) is True
    assert len(scanner.calls) == 1
    assert len(storage.read_calls) == 1

    # Parser role can only process the now-clean file through its own queue.
    with psycopg.connect(database_url) as parser_connection:
        assume_role(parser_connection, "finance_helper_parser_worker")
        assert run_one_import_job(parser_connection, storage) is True
    assert len(storage.read_calls) == 2

    with psycopg.connect(database_url) as verification:
        scan_state = verification.execute(
            "SELECT scan_state FROM finance_helper_poc.source_files WHERE id = %s",
            (source_file_id,),
        ).fetchone()
        assert scan_state == ("clean",)

        import_row = verification.execute(
            """
            SELECT id, status, valid_record_count, invalid_record_count
              FROM finance_helper_poc.import_jobs
             WHERE source_file_id = %s
            """,
            (source_file_id,),
        ).fetchone()
        assert import_row is not None
        import_id, status, valid_count, invalid_count = import_row
        assert status == "completed"
        assert valid_count == 1
        assert invalid_count == 0

        normalized = verification.execute(
            """
            SELECT record_data->>'invoice_number'
              FROM finance_helper_poc.source_records
             WHERE import_job_id = %s
            """,
            (import_id,),
        ).fetchall()
        assert normalized == [("PIPELINE-INV-1",)]

        audit = verification.execute(
            """
            SELECT count(*)
              FROM finance_helper_poc.audit_events
             WHERE organization_id = %s
               AND actor_user_id = %s
               AND event_type = 'source_file.import_processed'
               AND entity_id = %s
            """,
            (ORG, USER, str(import_id)),
        ).fetchone()[0]
        assert audit == 1

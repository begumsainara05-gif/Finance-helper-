"""One-job post-scan CSV normalization worker."""
from __future__ import annotations

from datetime import timedelta

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from backend.app.api.routes.reconciliation import _parse_csv
from backend.app.storage.aws_s3 import S3QuarantineStorage, StorageIntegrityError


PARSER_VERSION = "finance-helper-standard-csv-v1"


def _fail_claim(connection, *, organization_id, job_id, lease_token, failure_code):
    with connection.transaction():
        connection.execute(
            """
            SELECT finance_helper_poc.fail_source_file_import_job(%s, %s, %s, %s, %s)
            """,
            (organization_id, job_id, lease_token, failure_code, timedelta(minutes=5)),
        ).fetchone()


def run_one_import_job(connection, storage: S3QuarantineStorage) -> bool:
    """Enqueue eligible clean files, claim one lease, verify bytes and persist atomically."""
    with connection.transaction():
        connection.execute(
            "SELECT finance_helper_poc.enqueue_clean_source_file_import_jobs(%s)",
            (500,),
        ).fetchone()

    with connection.transaction():
        row = connection.execute(
            """
            SELECT * FROM finance_helper_poc.claim_source_file_import_jobs(%s, %s)
            """,
            (1, timedelta(minutes=10)),
        ).fetchone()
    if row is None:
        return False

    (
        job_id,
        organization_id,
        _client_id,
        source_file_id,
        object_key,
        object_version,
        object_sha256,
        byte_size,
        _source_type,
        _idempotency_key,
        _request_sha256,
        lease_token,
        _lease_expires_at,
    ) = row

    try:
        content = storage.read_exact_version(
            object_key=object_key,
            version_id=object_version,
            expected_sha256=object_sha256,
            expected_size=byte_size,
        )
    except StorageIntegrityError:
        _fail_claim(
            connection,
            organization_id=organization_id,
            job_id=job_id,
            lease_token=lease_token,
            failure_code="object_integrity_mismatch",
        )
        return True
    except Exception:
        _fail_claim(
            connection,
            organization_id=organization_id,
            job_id=job_id,
            lease_token=lease_token,
            failure_code="storage_provider_unavailable",
        )
        return True

    try:
        valid_rows, errors = _parse_csv(content)
    except HTTPException:
        # The parser's HTTP detail is designed for an interactive request and
        # may contain caller-controlled values. Persist only a safe summary.
        valid_rows = []
        errors = [{"row": 1, "message": "CSV structure or encoding is invalid."}]
    except Exception:
        _fail_claim(
            connection,
            organization_id=organization_id,
            job_id=job_id,
            lease_token=lease_token,
            failure_code="parser_internal_error",
        )
        return True

    if len(valid_rows) > 5000 or len(errors) > 5000:
        _fail_claim(
            connection,
            organization_id=organization_id,
            job_id=job_id,
            lease_token=lease_token,
            failure_code="parser_result_limit_exceeded",
        )
        return True

    with connection.transaction():
        connection.execute(
            """
            SELECT finance_helper_poc.complete_source_file_import_job(
                %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            """,
            (
                organization_id,
                job_id,
                lease_token,
                source_file_id,
                object_version,
                object_sha256,
                PARSER_VERSION,
                Jsonb(valid_rows),
                Jsonb(errors),
            ),
        ).fetchone()
    return True

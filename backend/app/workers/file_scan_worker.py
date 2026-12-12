"""One-job scanner worker orchestration for the PostgreSQL leased outbox.

This is a worker library, not an enabled service or API route. A deployment must
supply a least-privilege database connection whose login is granted only the
NOLOGIN scanner-worker role, workload identity for S3, and private ClamAV access.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
from uuid import UUID, uuid4

from backend.app.security.file_scan_policy import (
    ObjectIdentity,
    validate_clean_scan_evidence,
)
from backend.app.storage.aws_s3 import S3QuarantineStorage, StorageIntegrityError
from backend.app.storage.clamav import ClamAVScanner, ScannerUnavailableError


def _fail_claim(
    connection,
    *,
    organization_id: UUID,
    job_id: UUID,
    lease_token: UUID,
    failure_code: str,
    retry_after: timedelta,
) -> None:
    with connection.transaction():
        connection.execute(
            """
            SELECT finance_helper_poc.fail_source_file_scan_job(%s, %s, %s, %s, %s)
            """,
            (organization_id, job_id, lease_token, failure_code, retry_after),
        ).fetchone()


def run_one_scan_job(
    connection,
    storage: S3QuarantineStorage,
    scanner: ClamAVScanner,
    *,
    max_signature_age: timedelta = timedelta(hours=24),
    max_scan_duration: timedelta = timedelta(minutes=10),
    lease_duration: timedelta = timedelta(minutes=15),
    retry_after: timedelta = timedelta(minutes=5),
) -> bool:
    """Claim and process at most one scan job; return False when the queue is empty.

    The claim commits before network I/O. Evidence is persisted in a separate
    transaction. A database failure leaves the lease to expire, making retry
    safe; storage/scanner failures release the lease through the fenced routine.
    """
    with connection.transaction():
        row = connection.execute(
            """
            SELECT * FROM finance_helper_poc.claim_source_file_scan_jobs(%s, %s)
            """,
            (1, lease_duration),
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
        _detected_content_type,
        lease_token,
        _lease_expires_at,
    ) = row

    identity = ObjectIdentity(
        source_file_id=source_file_id,
        provider="aws_s3",
        region=storage.settings.region,
        bucket=storage.settings.bucket,
        object_key=object_key,
        object_version=object_version,
        sha256=object_sha256,
        byte_size=byte_size,
    )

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
            retry_after=retry_after,
        )
        return True
    except Exception:
        # Provider exceptions are deliberately not logged or returned.
        _fail_claim(
            connection,
            organization_id=organization_id,
            job_id=job_id,
            lease_token=lease_token,
            failure_code="storage_provider_unavailable",
            retry_after=retry_after,
        )
        return True

    correlation_id = uuid4()
    try:
        evidence = scanner.scan(identity, content, correlation_id=correlation_id)
    except ScannerUnavailableError:
        _fail_claim(
            connection,
            organization_id=organization_id,
            job_id=job_id,
            lease_token=lease_token,
            failure_code="scanner_unavailable",
            retry_after=retry_after,
        )
        return True
    except Exception:
        _fail_claim(
            connection,
            organization_id=organization_id,
            job_id=job_id,
            lease_token=lease_token,
            failure_code="scanner_protocol_error",
            retry_after=retry_after,
        )
        return True

    try:
        evidence_mismatch = (
            evidence.source_file_id != identity.source_file_id
            or evidence.object_version != identity.object_version
            or evidence.scanned_object_version != identity.object_version
            or evidence.object_sha256 != identity.sha256
            or evidence.scanned_sha256 != identity.sha256
            or evidence.correlation_id != correlation_id
            or not isinstance(evidence.scanner_product, str)
            or not evidence.scanner_product.strip()
            or not isinstance(evidence.scanner_version, str)
            or not evidence.scanner_version.strip()
            or not isinstance(evidence.signature_database_version, str)
            or not evidence.signature_database_version.strip()
            or (
                evidence.verdict == "rejected"
                and (
                    not isinstance(evidence.failure_code, str)
                    or not re.fullmatch(r"[a-z0-9_]{1,64}", evidence.failure_code)
                )
            )
        )
    except Exception:
        evidence_mismatch = True

    if evidence_mismatch:
        _fail_claim(
            connection,
            organization_id=organization_id,
            job_id=job_id,
            lease_token=lease_token,
            failure_code="scan_evidence_mismatch",
            retry_after=retry_after,
        )
        return True

    if evidence.verdict == "error":
        _fail_claim(
            connection,
            organization_id=organization_id,
            job_id=job_id,
            lease_token=lease_token,
            failure_code="scanner_reported_error",
            retry_after=retry_after,
        )
        return True
    if evidence.verdict not in {"clean", "rejected"}:
        _fail_claim(
            connection,
            organization_id=organization_id,
            job_id=job_id,
            lease_token=lease_token,
            failure_code="unknown_scanner_verdict",
            retry_after=retry_after,
        )
        return True

    if evidence.verdict == "clean":
        try:
            validate_clean_scan_evidence(
                identity,
                evidence,
                now=datetime.now(timezone.utc),
                max_signature_age=max_signature_age,
                max_scan_duration=max_scan_duration,
            )
        except ValueError:
            _fail_claim(
                connection,
                organization_id=organization_id,
                job_id=job_id,
                lease_token=lease_token,
                failure_code="scan_policy_rejected",
                retry_after=retry_after,
            )
            return True

    with connection.transaction():
        connection.execute(
            """
            SELECT finance_helper_poc.record_source_file_scan_result(
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            """,
            (
                organization_id,
                job_id,
                lease_token,
                source_file_id,
                evidence.object_version,
                evidence.object_sha256,
                evidence.scanned_object_version,
                evidence.scanned_sha256,
                evidence.scanner_product,
                evidence.scanner_version,
                evidence.signature_database_version,
                evidence.signature_updated_at,
                evidence.verdict,
                evidence.failure_code,
                evidence.started_at,
                evidence.completed_at,
                evidence.correlation_id,
                max_signature_age,
                max_scan_duration,
            ),
        ).fetchone()
    return True

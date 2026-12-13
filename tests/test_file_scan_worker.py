from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.app.workers.file_scan_worker import run_one_scan_job
from backend.app.storage.clamav import ScannerUnavailableError
from backend.app.security.file_scan_policy import ScanEvidence


CONTENT = b"synthetic finance helper csv fixture"


class Cursor:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, claim):
        self.claim = claim
        self.calls = []

    @contextmanager
    def transaction(self):
        yield

    def execute(self, query, params):
        self.calls.append((query, params))
        if "claim_source_file_scan_jobs" in query:
            return Cursor(self.claim)
        if "fail_source_file_scan_job" in query:
            return Cursor((True,))
        if "record_source_file_scan_result" in query:
            return Cursor(("synthetic-attempt-id",))
        raise AssertionError("unexpected SQL operation")


class FakeStorage:
    settings = SimpleNamespace(region="ap-south-1", bucket="synthetic-quarantine")

    def __init__(self, content=CONTENT, error=None):
        self.content = content
        self.error = error
        self.calls = []

    def read_exact_version(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.content


class FakeScanner:
    def __init__(self, verdict="clean", error=None, mismatch=False, stale=False):
        self.verdict = verdict
        self.error = error
        self.mismatch = mismatch
        self.stale = stale
        self.calls = []

    def scan(self, identity, content, *, correlation_id):
        self.calls.append((identity, content, correlation_id))
        if self.error:
            raise self.error
        now = datetime.now(timezone.utc)
        digest = sha256(content).hexdigest()
        return ScanEvidence(
            source_file_id=uuid4() if self.mismatch else identity.source_file_id,
            object_version=identity.object_version,
            object_sha256=digest,
            scanned_object_version=identity.object_version,
            scanned_sha256=digest,
            scanner_product="ClamAV",
            scanner_version="1.4.2",
            signature_database_version="28000",
            signature_updated_at=now - (timedelta(days=3) if self.stale else timedelta(minutes=1)),
            verdict=self.verdict,
            started_at=now - timedelta(seconds=2),
            completed_at=now - timedelta(seconds=1),
            correlation_id=correlation_id,
            failure_code="malware_detected" if self.verdict == "rejected" else None,
        )


def claimed_row():
    organization_id = uuid4()
    source_file_id = uuid4()
    job_id = uuid4()
    lease_token = uuid4()
    version = "synthetic-version-1"
    return (
        job_id,
        organization_id,
        uuid4(),
        source_file_id,
        "quarantine/synthetic/random-object",
        version,
        sha256(CONTENT).hexdigest(),
        len(CONTENT),
        "text/csv",
        lease_token,
        datetime.now(timezone.utc) + timedelta(minutes=5),
    )


def run(connection, storage=None, scanner=None):
    return run_one_scan_job(
        connection,
        storage or FakeStorage(),
        scanner or FakeScanner(),
        max_signature_age=timedelta(hours=24),
    )


def test_worker_claims_reads_scans_and_persists_clean_evidence():
    connection = FakeConnection(claimed_row())
    storage = FakeStorage()
    scanner = FakeScanner()
    assert run(connection, storage, scanner) is True
    assert len(storage.calls) == 1
    assert len(scanner.calls) == 1
    assert any("record_source_file_scan_result" in q for q, _ in connection.calls)
    assert not any("fail_source_file_scan_job" in q for q, _ in connection.calls)


def test_worker_returns_false_when_queue_is_empty():
    connection = FakeConnection(None)
    assert run(connection) is False
    assert len(connection.calls) == 1


@pytest.mark.parametrize(
    "storage_error,code",
    [
        (RuntimeError("provider detail must not leak"), "storage_provider_unavailable"),
    ],
)
def test_worker_releases_claim_when_storage_is_unavailable(storage_error, code):
    connection = FakeConnection(claimed_row())
    storage = FakeStorage(error=storage_error)
    assert run(connection, storage, FakeScanner()) is True
    failure = next((q, p) for q, p in connection.calls if "fail_source_file_scan_job" in q)
    assert failure[1][3] == code
    assert not any("record_source_file_scan_result" in q for q, _ in connection.calls)


def test_worker_releases_claim_when_scanner_is_unavailable():
    connection = FakeConnection(claimed_row())
    scanner = FakeScanner(error=ScannerUnavailableError("private scanner error"))
    assert run(connection, FakeStorage(), scanner) is True
    failure = next((q, p) for q, p in connection.calls if "fail_source_file_scan_job" in q)
    assert failure[1][3] == "scanner_unavailable"


def test_worker_persists_rejected_verdict_without_promoting_file_clean():
    connection = FakeConnection(claimed_row())
    assert run(connection, FakeStorage(), FakeScanner(verdict="rejected")) is True
    record = next((q, p) for q, p in connection.calls if "record_source_file_scan_result" in q)
    assert record[1][12] == "rejected"
    assert record[1][13] == "malware_detected"


def test_worker_rejects_mismatched_evidence_and_releases_claim():
    connection = FakeConnection(claimed_row())
    assert run(connection, FakeStorage(), FakeScanner(mismatch=True)) is True
    failure = next((q, p) for q, p in connection.calls if "fail_source_file_scan_job" in q)
    assert failure[1][3] == "scan_evidence_mismatch"
    assert not any("record_source_file_scan_result" in q for q, _ in connection.calls)


def test_worker_does_not_accept_stale_signature_database():
    connection = FakeConnection(claimed_row())
    assert run(connection, FakeStorage(), FakeScanner(stale=True)) is True
    failure = next((q, p) for q, p in connection.calls if "fail_source_file_scan_job" in q)
    assert failure[1][3] == "scan_policy_rejected"
    assert not any("record_source_file_scan_result" in q for q, _ in connection.calls)


def test_worker_releases_claim_on_scanner_protocol_error():
    connection = FakeConnection(claimed_row())
    scanner = FakeScanner(error=ValueError("unexpected response"))
    assert run(connection, FakeStorage(), scanner) is True
    failure = next((q, p) for q, p in connection.calls if "fail_source_file_scan_job" in q)
    assert failure[1][3] == "scanner_protocol_error"

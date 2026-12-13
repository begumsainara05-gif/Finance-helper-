from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException

from backend.app.storage.aws_s3 import StorageIntegrityError
from backend.app.workers import clean_file_import_worker as worker


ORG = "11000000-0000-4000-8000-000000000001"
FILE_ID = uuid4()
JOB_ID = uuid4()
LEASE = uuid4()
CONTENT = b"synthetic verified clean CSV"


class Cursor:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class Transaction:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class FakeConnection:
    def __init__(self, claim=None, fail=False):
        self.claim = claim
        self.fail = fail
        self.calls = []

    def transaction(self):
        return Transaction()

    def execute(self, query, params=None):
        self.calls.append((query, params))
        if "claim_source_file_import_jobs" in query:
            return Cursor(self.claim)
        if "fail_source_file_import_job" in query and self.fail:
            return Cursor((True,))
        return Cursor((uuid4(),))


class FakeStorage:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    def read_exact_version(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("provider secret detail")
        return CONTENT


def claim_row():
    return (
        JOB_ID, ORG, "13000000-0000-4000-8000-000000000002",
        FILE_ID, "quarantine/synthetic/key", "synthetic-version",
        "a" * 64, len(CONTENT), "gstr2b", "synthetic-key",
        "b" * 64, LEASE, datetime.now(timezone.utc),
    )


def test_clean_import_worker_parses_only_exact_clean_version_and_submits_lease_fenced_result(monkeypatch):
    valid = [{"source_row": 2, "invoice_number": "SYNTHETIC-1"}]
    errors = [{"row": 3, "message": "synthetic validation issue"}]
    monkeypatch.setattr(worker, "_parse_csv", lambda content: (valid, errors))
    connection = FakeConnection(claim=claim_row())
    storage = FakeStorage()

    assert worker.run_one_import_job(connection, storage) is True
    assert storage.calls == [{
        "object_key": "quarantine/synthetic/key",
        "version_id": "synthetic-version",
        "expected_sha256": "a" * 64,
        "expected_size": len(CONTENT),
    }]
    complete = next((q, p) for q, p in connection.calls if "complete_source_file_import_job" in q)
    assert complete[1][0:6] == (ORG, JOB_ID, LEASE, FILE_ID, "synthetic-version", "a" * 64)
    assert complete[1][6] == worker.PARSER_VERSION


def test_clean_import_worker_uses_safe_error_for_malformed_csv(monkeypatch):
    monkeypatch.setattr(
        worker,
        "_parse_csv",
        lambda _content: (_ for _ in ()).throw(HTTPException(status_code=422, detail="untrusted header")),
    )
    connection = FakeConnection(claim=claim_row())
    assert worker.run_one_import_job(connection, FakeStorage()) is True
    complete = next((q, p) for q, p in connection.calls if "complete_source_file_import_job" in q)
    errors = complete[1][8].obj
    assert errors == [{"row": 1, "message": "CSV structure or encoding is invalid."}]


def test_clean_import_worker_fails_claim_on_storage_error_without_leaking_provider_detail():
    connection = FakeConnection(claim=claim_row())
    assert worker.run_one_import_job(connection, FakeStorage(fail=True)) is True
    failure = next((q, p) for q, p in connection.calls if "fail_source_file_import_job" in q)
    assert failure[1][3] == "storage_provider_unavailable"
    assert "provider secret detail" not in repr(failure)


def test_clean_import_worker_returns_false_when_no_clean_files_are_queued():
    connection = FakeConnection(claim=None)
    assert worker.run_one_import_job(connection, FakeStorage()) is False
    assert not any("complete_source_file_import_job" in q for q, _ in connection.calls)


def test_clean_import_worker_marks_object_integrity_failure_separately():
    class IntegrityFailureStorage(FakeStorage):
        def read_exact_version(self, **kwargs):
            raise StorageIntegrityError("synthetic digest mismatch")

    connection = FakeConnection(claim=claim_row())
    assert worker.run_one_import_job(connection, IntegrityFailureStorage()) is True
    failure = next((q, p) for q, p in connection.calls if "fail_source_file_import_job" in q)
    assert failure[1][3] == "object_integrity_mismatch"


def test_clean_import_worker_retries_internal_parser_exception(monkeypatch):
    monkeypatch.setattr(
        worker,
        "_parse_csv",
        lambda _content: (_ for _ in ()).throw(RuntimeError("synthetic parser detail")),
    )
    connection = FakeConnection(claim=claim_row())
    assert worker.run_one_import_job(connection, FakeStorage()) is True
    failure = next((q, p) for q, p in connection.calls if "fail_source_file_import_job" in q)
    assert failure[1][3] == "parser_internal_error"
    assert "synthetic parser detail" not in repr(failure)

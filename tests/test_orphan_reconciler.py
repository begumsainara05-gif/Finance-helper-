from datetime import datetime, timedelta, timezone

import pytest

from backend.app.workers.orphan_reconciler import reconcile_orphan_versions_once


NOW = datetime.now(timezone.utc)
ITEMS = [
    {
        "object_key": "quarantine/file-a/version-a",
        "version_id": "version-a",
        "last_modified": NOW - timedelta(days=3),
    },
    {
        "object_key": "quarantine/file-b/version-b",
        "version_id": "version-b",
        "last_modified": NOW - timedelta(days=4),
    },
]


class Cursor:
    def __init__(self, value=None, rows=None):
        self.value = value
        self.rows = rows or []

    def fetchone(self):
        return (self.value,) if self.value is not None else None

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(
        self,
        *,
        states=("registered", "pending"),
        claims=(),
        fail_record_at=None,
        complete_result=True,
        fail_result=True,
    ):
        self.states = iter(states)
        self.claims = list(claims)
        self.fail_record_at = fail_record_at
        self.complete_result = complete_result
        self.fail_result = fail_result
        self.record_calls = []
        self.claim_calls = []
        self.complete_calls = []
        self.fail_calls = []

    class Transaction:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def transaction(self):
        return self.Transaction()

    def execute(self, query, params=()):
        if "record_quarantine_orphan_candidate" in query:
            self.record_calls.append(params)
            if self.fail_record_at == len(self.record_calls):
                raise RuntimeError("synthetic database unavailable")
            return Cursor(next(self.states))
        if "claim_quarantine_orphan_deletions" in query:
            self.claim_calls.append(params)
            return Cursor(rows=self.claims)
        if "complete_quarantine_orphan_deletion" in query:
            self.complete_calls.append(params)
            return Cursor(self.complete_result)
        if "fail_quarantine_orphan_deletion" in query:
            self.fail_calls.append((query, params))
            return Cursor(self.fail_result)
        raise AssertionError("Unexpected database operation.")


class FakeStorage:
    def __init__(self, items=ITEMS, *, fail_delete=False, wrong_receipt=False):
        self.items = items
        self.fail_delete = fail_delete
        self.wrong_receipt = wrong_receipt
        self.list_calls = []
        self.delete_calls = []

    def list_quarantine_object_versions(self, **kwargs):
        self.list_calls.append(kwargs)
        return self.items

    def delete_exact_version(self, **kwargs):
        self.delete_calls.append(kwargs)
        if self.fail_delete:
            raise RuntimeError("synthetic provider error")
        version = "different-version" if self.wrong_receipt else kwargs["version_id"]
        return {
            "version_id": version,
            "delete_marker": False,
            "request_id": "synthetic-request-id",
        }


def claim_for(item):
    return (
        "00000000-0000-4000-8000-000000000026",
        item["object_key"],
        item["version_id"],
        "00000000-0000-4000-8000-000000000027",
        NOW + timedelta(minutes=5),
    )


def test_orphan_reconciler_journals_candidates_and_deletes_only_claimed_exact_version():
    connection = FakeConnection(
        states=("registered", "pending"),
        claims=(claim_for(ITEMS[1]),),
    )
    storage = FakeStorage()
    result = reconcile_orphan_versions_once(
        connection,
        storage,
        older_than=NOW - timedelta(days=2),
        max_items=10,
    )
    assert result == {
        "examined": 2,
        "registered": 1,
        "claimed": 1,
        "deleted": 1,
        "failed": 0,
    }
    assert connection.record_calls == [
        (ITEMS[0]["object_key"], "version-a", ITEMS[0]["last_modified"]),
        (ITEMS[1]["object_key"], "version-b", ITEMS[1]["last_modified"]),
    ]
    assert storage.delete_calls == [
        {"object_key": ITEMS[1]["object_key"], "version_id": "version-b"}
    ]
    assert len(connection.complete_calls) == 1
    assert len(connection.complete_calls[0][3]) == 64


def test_orphan_reconciler_aborts_before_claim_or_deletion_if_inventory_journaling_fails():
    connection = FakeConnection(states=("registered", "pending"), fail_record_at=2)
    storage = FakeStorage()
    with pytest.raises(RuntimeError, match="synthetic database unavailable"):
        reconcile_orphan_versions_once(
            connection, storage, older_than=NOW - timedelta(days=2), max_items=10
        )
    assert connection.claim_calls == []
    assert storage.delete_calls == []


def test_orphan_reconciler_rejects_malformed_database_journal_state():
    connection = FakeConnection(states=("false",))
    storage = FakeStorage(items=[ITEMS[0]])
    with pytest.raises(RuntimeError, match="invalid result"):
        reconcile_orphan_versions_once(
            connection, storage, older_than=NOW - timedelta(days=2), max_items=10
        )
    assert connection.claim_calls == []
    assert storage.delete_calls == []


def test_orphan_reconciler_persists_provider_receipt_mismatch_as_failure():
    item = ITEMS[1]
    connection = FakeConnection(states=("pending",), claims=(claim_for(item),))
    storage = FakeStorage(items=[item], wrong_receipt=True)
    result = reconcile_orphan_versions_once(
        connection, storage, older_than=NOW - timedelta(days=2), max_items=10
    )
    assert result["deleted"] == 0
    assert result["failed"] == 1
    assert connection.complete_calls == []
    assert len(connection.fail_calls) == 1
    assert "provider_delete_failed" in connection.fail_calls[0][0]


def test_orphan_reconciler_persists_provider_exception_as_retryable_failure():
    item = ITEMS[0]
    connection = FakeConnection(states=("pending",), claims=(claim_for(item),))
    storage = FakeStorage(items=[item], fail_delete=True)
    result = reconcile_orphan_versions_once(
        connection, storage, older_than=NOW - timedelta(days=2), max_items=10
    )
    assert result["failed"] == 1
    assert "provider_delete_failed" in connection.fail_calls[0][0]


def test_orphan_reconciler_fails_closed_if_completion_is_not_accepted():
    item = ITEMS[0]
    connection = FakeConnection(
        states=("pending",), claims=(claim_for(item),), complete_result=False,
        fail_result=False,
    )
    storage = FakeStorage(items=[item])
    with pytest.raises(RuntimeError, match="failure could not be durably recorded"):
        reconcile_orphan_versions_once(
            connection, storage, older_than=NOW - timedelta(days=2), max_items=10
        )
    assert len(storage.delete_calls) == 1


def test_orphan_reconciler_rejects_naive_cutoff_and_unbounded_batch():
    storage = FakeStorage()
    connection = FakeConnection()
    with pytest.raises(ValueError):
        reconcile_orphan_versions_once(
            connection, storage, older_than=datetime.now(), max_items=10
        )
    with pytest.raises(ValueError):
        reconcile_orphan_versions_once(
            connection, storage, older_than=NOW, max_items=501
        )
    assert storage.list_calls == []

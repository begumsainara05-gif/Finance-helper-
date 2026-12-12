from datetime import datetime, timedelta, timezone

import pytest

from backend.app.workers.orphan_reconciler import reconcile_orphan_versions_once


NOW = datetime.now(timezone.utc)
ITEMS = [
    {"object_key": "quarantine/file-a/version-a", "version_id": "version-a", "last_modified": NOW - timedelta(days=3)},
    {"object_key": "quarantine/file-b/version-b", "version_id": "version-b", "last_modified": NOW - timedelta(days=4)},
]


class Cursor:
    def __init__(self, value):
        self.value = value

    def fetchone(self):
        return (self.value,)


class FakeConnection:
    def __init__(self, registered=(True, False), fail_at=None):
        self.registered = iter(registered)
        self.fail_at = fail_at
        self.calls = 0

    class Transaction:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def transaction(self):
        return self.Transaction()

    def execute(self, _query, _params):
        self.calls += 1
        if self.fail_at == self.calls:
            raise RuntimeError("synthetic database unavailable")
        return Cursor(next(self.registered))


class FakeStorage:
    def __init__(self, items=ITEMS, fail_delete=False):
        self.items = items
        self.fail_delete = fail_delete
        self.list_calls = []
        self.delete_calls = []

    def list_quarantine_object_versions(self, **kwargs):
        self.list_calls.append(kwargs)
        return self.items

    def delete_exact_version(self, **kwargs):
        self.delete_calls.append(kwargs)
        if self.fail_delete:
            raise RuntimeError("synthetic provider error")
        return {"version_id": kwargs["version_id"]}


def test_orphan_reconciler_deletes_only_unregistered_exact_versions():
    storage = FakeStorage()
    result = reconcile_orphan_versions_once(
        FakeConnection(registered=(True, False)),
        storage,
        older_than=NOW - timedelta(days=2),
        max_items=10,
    )
    assert result == {"examined": 2, "registered": 1, "deleted": 1}
    assert storage.delete_calls == [{"object_key": ITEMS[1]["object_key"], "version_id": "version-b"}]


def test_orphan_reconciler_aborts_before_deletion_if_any_database_check_fails():
    storage = FakeStorage()
    with pytest.raises(RuntimeError):
        reconcile_orphan_versions_once(
            FakeConnection(registered=(True, False), fail_at=2),
            storage,
            older_than=NOW - timedelta(days=2),
            max_items=10,
        )
    assert storage.delete_calls == []


def test_orphan_reconciler_does_not_delete_when_all_versions_are_registered():
    storage = FakeStorage()
    result = reconcile_orphan_versions_once(
        FakeConnection(registered=(True, True)),
        storage,
        older_than=NOW - timedelta(days=2),
        max_items=10,
    )
    assert result["deleted"] == 0
    assert storage.delete_calls == []


def test_orphan_reconciler_rejects_naive_cutoff_and_unbounded_batch():
    storage = FakeStorage()
    with pytest.raises(ValueError):
        reconcile_orphan_versions_once(
            FakeConnection(), storage, older_than=datetime.now(), max_items=10
        )
    with pytest.raises(ValueError):
        reconcile_orphan_versions_once(
            FakeConnection(), storage, older_than=NOW, max_items=501
        )


def test_orphan_reconciler_propagates_provider_receipt_or_delete_failure():
    storage = FakeStorage(items=[ITEMS[0]], fail_delete=True)
    with pytest.raises(RuntimeError):
        reconcile_orphan_versions_once(
            FakeConnection(registered=(False,)),
            storage,
            older_than=NOW - timedelta(days=2),
            max_items=10,
        )


def test_orphan_reconciler_aborts_when_database_reference_result_is_not_boolean():
    class InvalidConnection(FakeConnection):
        def execute(self, _query, _params):
            return Cursor("false")

    storage = FakeStorage()
    with pytest.raises(RuntimeError, match="invalid result"):
        reconcile_orphan_versions_once(
            InvalidConnection(), storage, older_than=NOW - timedelta(days=2), max_items=10
        )
    assert storage.delete_calls == []


def test_orphan_reconciler_rejects_receipt_for_a_different_object_version():
    class WrongReceiptStorage(FakeStorage):
        def delete_exact_version(self, **kwargs):
            self.delete_calls.append(kwargs)
            return {"version_id": "different-version"}

    storage = WrongReceiptStorage(items=[ITEMS[1]])
    with pytest.raises(RuntimeError, match="exact-version deletion"):
        reconcile_orphan_versions_once(
            FakeConnection(registered=(False,)),
            storage,
            older_than=NOW - timedelta(days=2),
            max_items=10,
        )
    assert storage.delete_calls == [{
        "object_key": ITEMS[1]["object_key"],
        "version_id": ITEMS[1]["version_id"],
    }]

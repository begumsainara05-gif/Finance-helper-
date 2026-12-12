import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from backend.app.auth.authorization import AuthorizedTenantContext
from backend.app.api.routes.imports import persist_quarantined_file


ORG = "11000000-0000-4000-8000-000000000001"
CLIENT = uuid4()
CONTENT = b"synthetic CSV fixture bytes"


class Cursor:
    def __init__(self, row=None):
        self.row = row

    async def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, *, existing=None, client_status="active", insert_error=None):
        self.existing = existing
        self.client_status = client_status
        self.insert_error = insert_error
        self.calls = []

    async def execute(self, query, params=None):
        self.calls.append((query, params))
        if "FROM finance_helper_poc.source_files" in query:
            return Cursor(self.existing)
        if "lock_active_client" in query:
            return Cursor((self.client_status,))
        if "INSERT INTO finance_helper_poc.source_files" in query:
            if self.insert_error:
                raise self.insert_error
            return Cursor((params[0], datetime.now(timezone.utc)))
        return Cursor(None)


class FakeStorage:
    def __init__(self, fail_put=False, fail_delete=False):
        self.fail_put = fail_put
        self.fail_delete = fail_delete
        self.put_calls = []
        self.delete_calls = []

    def put_quarantined_object(self, **kwargs):
        self.put_calls.append(kwargs)
        if self.fail_put:
            raise RuntimeError("private provider detail")
        return SimpleNamespace(
            object_key=f"quarantine/{kwargs['source_file_id']}/0123456789abcdef0123456789abcdef",
            version_id="synthetic-object-version",
            sha256=kwargs["expected_sha256"],
            byte_size=len(kwargs["content"]),
        )

    def delete_exact_version(self, **kwargs):
        self.delete_calls.append(kwargs)
        if self.fail_delete:
            raise RuntimeError("provider delete detail")
        return {"version_id": kwargs["version_id"]}


def context(connection):
    return AuthorizedTenantContext(
        internal_user_id="12000000-0000-4000-8000-000000000004",
        organization_id=ORG,
        role="preparer",
        connection=connection,
    )


@pytest.fixture(autouse=True)
def development_mode(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")


def test_quarantine_intake_uploads_exact_bytes_and_persists_quarantined_metadata():
    connection = FakeConnection()
    storage = FakeStorage()
    result = asyncio.run(persist_quarantined_file(
        CONTENT,
        client_id=CLIENT,
        source_type="gstr2b",
        idempotency_key="synthetic-intake-001",
        context=context(connection),
        storage=storage,
    ))
    assert result["scan_state"] == "quarantined"
    assert result["scan_dispatch_pending"] is True
    assert result["idempotent_replay"] is False
    assert storage.put_calls[0]["content"] == CONTENT
    assert storage.put_calls[0]["expected_sha256"] == result["sha256"]
    insert = next((query, params) for query, params in connection.calls if "INSERT INTO finance_helper_poc.source_files" in query)
    assert insert[1][6] == "synthetic-object-version"
    assert insert[1][7] == "gstr2b"
    assert insert[1][8] == "synthetic-intake-001"
    assert "'quarantined'" in insert[0]


@pytest.mark.asyncio
async def test_quarantine_intake_same_idempotency_key_replays_without_reupload():
    digest = __import__("hashlib").sha256(CONTENT).hexdigest()
    request_hash = __import__("hashlib").sha256(
        f"{CLIENT}|gstr2b|{len(CONTENT)}|{digest}".encode("utf-8")
    ).hexdigest()
    existing = (
        "16000000-0000-4000-8000-000000000006",
        str(CLIENT),
        "gstr2b",
        request_hash,
        "quarantined",
        digest,
        len(CONTENT),
        datetime.now(timezone.utc),
    )
    connection = FakeConnection(existing=existing)
    storage = FakeStorage()
    result = asyncio.run(persist_quarantined_file(
        CONTENT,
        client_id=CLIENT,
        source_type="gstr2b",
        idempotency_key="synthetic-intake-001",
        context=context(connection),
        storage=storage,
    )
    assert result["idempotent_replay"] is True
    assert result["id"] == existing[0]
    assert storage.put_calls == []


@pytest.mark.asyncio
async def test_quarantine_intake_rejects_idempotency_key_reuse_with_different_content():
    existing = (
        "16000000-0000-4000-8000-000000000006",
        str(CLIENT),
        "gstr2b",
        "0" * 64,
        "quarantined",
        "0" * 64,
        len(CONTENT),
        datetime.now(timezone.utc),
    )
    storage = FakeStorage()
    with pytest.raises(HTTPException) as exc:
        await persist_quarantined_file(
            CONTENT,
            client_id=CLIENT,
            source_type="gstr2b",
            idempotency_key="synthetic-intake-001",
            context=context(FakeConnection(existing=existing)),
            storage=storage,
        ))
    assert exc.value.status_code == 409
    assert storage.put_calls == []


@pytest.mark.asyncio
async def test_quarantine_intake_checks_active_client_before_storage():
    connection = FakeConnection(client_status="archived")
    storage = FakeStorage()
    with pytest.raises(HTTPException) as exc:
        await persist_quarantined_file(
            CONTENT,
            client_id=CLIENT,
            source_type="gstr2b",
            idempotency_key="synthetic-intake-001",
            context=context(connection),
            storage=storage,
        )
    assert exc.value.status_code == 409
    assert storage.put_calls == []


@pytest.mark.asyncio
async def test_quarantine_intake_compensates_exact_object_version_on_database_insert_failure():
    connection = FakeConnection(insert_error=RuntimeError("synthetic database failure"))
    storage = FakeStorage()
    with pytest.raises(HTTPException) as exc:
        await persist_quarantined_file(
            CONTENT,
            client_id=CLIENT,
            source_type="gstr2b",
            idempotency_key="synthetic-intake-001",
            context=context(connection),
            storage=storage,
        )
    assert exc.value.status_code == 503
    assert storage.delete_calls[0]["version_id"] == "synthetic-object-version"


@pytest.mark.asyncio
async def test_quarantine_intake_returns_generic_storage_error():
    storage = FakeStorage(fail_put=True)
    with pytest.raises(HTTPException) as exc:
        await persist_quarantined_file(
            CONTENT,
            client_id=CLIENT,
            source_type="gstr2b",
            idempotency_key="synthetic-intake-001",
            context=context(FakeConnection()),
            storage=storage,
        )
    assert exc.value.status_code == 503
    assert "private provider detail" not in exc.value.detail

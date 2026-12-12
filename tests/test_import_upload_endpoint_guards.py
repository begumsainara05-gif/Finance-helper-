"""HTTP boundary tests for the development-only persistent CSV import endpoint."""
from __future__ import annotations

import asyncio
from uuid import UUID

import pytest
from fastapi import HTTPException

from backend.app.api.routes import imports


CLIENT_ID = UUID("a3000000-0000-4000-8000-000000000001")
ORG_ID = UUID("a1000000-0000-4000-8000-000000000001")


class FakeRequest:
    def __init__(self, headers: dict[str, str], chunks: list[bytes] | None = None) -> None:
        self.headers = headers
        self.chunks = chunks if chunks is not None else []
        self.read_count = 0

    async def stream(self):
        for chunk in self.chunks:
            self.read_count += 1
            yield chunk


def call_create(request: FakeRequest, *, key: str = "upload-test-key", context=None):
    return asyncio.run(
        imports.create_import(
            request, client_id=CLIENT_ID, source_type="gstr2b",
            idempotency_key=key, context=context,
        )
    )


@pytest.mark.parametrize(
    "content_type",
    ["application/json", "application/octet-stream", "multipart/form-data", "text/plain"],
)
def test_persistent_import_rejects_non_csv_content_types(monkeypatch, content_type: str) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    request = FakeRequest({"content-type": content_type}, [b"not csv"])

    with pytest.raises(HTTPException) as rejected:
        call_create(request)

    assert rejected.value.status_code == 415
    assert request.read_count == 0


def test_persistent_import_accepts_csv_media_type_parameters(monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    request = FakeRequest({"content-type": "text/csv; charset=utf-8"}, [b"csv-bytes"])
    captured: dict = {}

    async def fake_persist(content: bytes, **kwargs):
        captured["content"] = content
        captured.update(kwargs)
        return {"id": "synthetic-job", "status": "completed"}

    monkeypatch.setattr(imports, "persist_csv_import", fake_persist)

    result = call_create(request, key="valid-upload-key", context=object())

    assert result == {"id": "synthetic-job", "status": "completed"}
    assert captured["content"] == b"csv-bytes"
    assert captured["client_id"] == CLIENT_ID
    assert captured["source_type"] == "gstr2b"
    assert captured["idempotency_key"] == "valid-upload-key"


def test_persistent_import_rejects_declared_oversize_before_reading(monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    monkeypatch.setattr(imports, "MAX_FILE_BYTES", 4)
    request = FakeRequest(
        {"content-type": "text/csv", "content-length": "5"},
        [b"must-not-be-read"],
    )

    with pytest.raises(HTTPException) as rejected:
        call_create(request)

    assert rejected.value.status_code == 413
    assert request.read_count == 0


def test_persistent_import_bounds_chunked_body_without_trusting_content_length(monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    monkeypatch.setattr(imports, "MAX_FILE_BYTES", 4)
    request = FakeRequest({"content-type": "text/csv"}, [b"1234", b"5", b"must-not-be-read"])

    with pytest.raises(HTTPException) as rejected:
        call_create(request)

    assert rejected.value.status_code == 413
    assert request.read_count == 2


def test_persistent_import_rejects_empty_csv_body(monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    request = FakeRequest({"content-type": "text/csv"}, [b"", b""])

    with pytest.raises(HTTPException) as rejected:
        call_create(request)

    assert rejected.value.status_code == 422
    assert rejected.value.detail == "CSV file is empty."


def test_persistent_import_rejects_invalid_idempotency_key_before_database_access(monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")

    with pytest.raises(HTTPException) as rejected:
        asyncio.run(
            imports.persist_csv_import(
                b"not parsed because key is invalid",
                client_id=CLIENT_ID,
                source_type="gstr2b",
                idempotency_key="contains spaces",
                context=None,
            )
        )

    assert rejected.value.status_code == 422
    assert "Idempotency-Key" in rejected.value.detail

@pytest.mark.parametrize("environment", [None, "production", "staging", ""])
def test_create_import_is_disabled_outside_development_before_reading_body(monkeypatch, environment) -> None:
    if environment is None:
        monkeypatch.delenv("FINANCE_HELPER_ENV", raising=False)
    else:
        monkeypatch.setenv("FINANCE_HELPER_ENV", environment)
    request = FakeRequest({"content-type": "text/csv"}, [b"must-not-be-read"])

    with pytest.raises(HTTPException) as rejected:
        call_create(request)

    assert rejected.value.status_code == 503
    assert rejected.value.detail == "Import persistence is disabled outside the development POC."
    assert request.read_count == 0


@pytest.mark.parametrize("environment", [None, "production", "staging", ""])
@pytest.mark.parametrize("operation", ["persist", "list", "get"])
def test_import_persistence_operations_are_disabled_outside_development(
    monkeypatch, environment: str | None, operation: str
) -> None:
    if environment is None:
        monkeypatch.delenv("FINANCE_HELPER_ENV", raising=False)
    else:
        monkeypatch.setenv("FINANCE_HELPER_ENV", environment)

    with pytest.raises(HTTPException) as rejected:
        if operation == "persist":
            asyncio.run(
                imports.persist_csv_import(
                    b"synthetic bytes",
                    client_id=CLIENT_ID,
                    source_type="gstr2b",
                    idempotency_key="production-mode-guard",
                    context=None,
                )
            )
        elif operation == "list":
            asyncio.run(imports.list_imports(client_id=None, limit=50, offset=0, context=None))
        else:
            asyncio.run(
                imports.get_import(
                    UUID("a4000000-0000-4000-8000-000000000001"),
                    context=None,
                )
            )

    assert rejected.value.status_code == 503
    assert rejected.value.detail == "Import persistence is disabled outside the development POC."



def test_persistent_import_enforces_stream_limit_even_when_content_length_underreports(monkeypatch) -> None:
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    monkeypatch.setattr(imports, "MAX_FILE_BYTES", 4)
    request = FakeRequest(
        {"content-type": "text/csv", "content-length": "1"},
        [b"1234", b"5", b"must-not-be-read"],
    )

    with pytest.raises(HTTPException) as rejected:
        call_create(request)

    assert rejected.value.status_code == 413
    assert request.read_count == 2

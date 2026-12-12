"""Tenant-authorized CSV import persistence (synthetic PostgreSQL POC only)."""
from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from psycopg.types.json import Jsonb

from backend.app.api.routes.reconciliation import MAX_FILE_BYTES, _parse_csv, _read_bounded_body
from backend.app.auth.authorization import AuthorizedTenantContext
from backend.app.auth.dependencies import require_authorized_tenant

router = APIRouter(prefix="/imports", tags=["imports-poc"])
IDEMPOTENCY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,160}$")
PARSER_VERSION = "finance-helper-standard-csv-v1"


def _require_development_poc() -> None:
    if os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() != "development":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Import persistence is disabled outside the development POC.",
        )


def _import_response(row: tuple, *, replay: bool = False) -> dict:
    return {
        "id": row[0],
        "client_id": row[1],
        "source_type": row[2],
        "status": row[3],
        "valid_record_count": row[4],
        "invalid_record_count": row[5],
        "created_at": row[6],
        "started_at": row[7],
        "completed_at": row[8],
        "failure_code": row[9],
        "validation_summary": row[10],
        "idempotent_replay": replay,
        "original_file_bytes_retained": False,
    }


async def persist_csv_import(
    content: bytes,
    *,
    client_id: UUID,
    source_type: Literal["gstr2b", "purchase_register"],
    idempotency_key: str,
    context: AuthorizedTenantContext,
) -> dict:
    """Parse, validate and atomically persist normalized records and import history."""
    _require_development_poc()
    if not IDEMPOTENCY_PATTERN.fullmatch(idempotency_key):
        raise HTTPException(status_code=422, detail="Idempotency-Key must be 1-160 safe ASCII characters.")

    file_sha256 = hashlib.sha256(content).hexdigest()
    request_sha256 = hashlib.sha256(
        f"{client_id}|{source_type}|{PARSER_VERSION}|{file_sha256}".encode("utf-8")
    ).hexdigest()
    valid_rows, errors = _parse_csv(content)
    validation_summary = {
        "parser_version": PARSER_VERSION,
        "errors": errors[:50],
        "errors_truncated": len(errors) > 50,
    }

    # Serialize retries for the same organization/key before checking for an
    # existing row. A missing-row SELECT FOR UPDATE cannot prevent two first
    # requests from racing into the unique constraint.
    await context.connection.execute(
        """
        SELECT pg_advisory_xact_lock(
            hashtextextended(%s || ':' || %s, 0)
        )
        """,
        (str(context.organization_id), idempotency_key),
    )
    existing_cursor = await context.connection.execute(
        """
        SELECT id::text, client_id::text, source_type, status,
               valid_record_count, invalid_record_count, created_at,
               started_at, completed_at, failure_code, validation_summary,
               request_sha256
        FROM finance_helper_poc.import_jobs
        WHERE organization_id = %s AND idempotency_key = %s
        FOR UPDATE
        """,
        (context.organization_id, idempotency_key),
    )
    existing = await existing_cursor.fetchone()
    if existing is not None:
        if (
            existing[1] != str(client_id)
            or existing[2] != source_type
            or existing[11] != request_sha256
        ):
            raise HTTPException(status_code=409, detail="Idempotency-Key was already used for a different import.")
        return _import_response(existing[:11], replay=True)

    client_cursor = await context.connection.execute(
        "SELECT finance_helper_poc.lock_active_client(%s)",
        (str(client_id),),
    )
    client = await client_cursor.fetchone()
    if client is None or client[0] is None:
        raise HTTPException(status_code=404, detail="Client was not found in this organization.")
    if client[0] != "active":
        raise HTTPException(status_code=409, detail="Archived clients cannot receive new imports.")

    cursor = await context.connection.execute(
        """
        INSERT INTO finance_helper_poc.import_jobs
            (organization_id, client_id, idempotency_key, source_type,
             source_sha256, request_sha256, source_byte_size, validation_summary)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id::text
        """,
        (
            context.organization_id,
            str(client_id),
            idempotency_key,
            source_type,
            file_sha256,
            request_sha256,
            len(content),
            Jsonb(validation_summary),
        ),
    )
    job_id = (await cursor.fetchone())[0]
    await context.connection.execute(
        "UPDATE finance_helper_poc.import_jobs SET status = 'processing', started_at = now() WHERE id = %s AND organization_id = %s",
        (job_id, str(context.organization_id)),
    )

    if valid_rows:
        async with context.connection.cursor() as bulk_cursor:
            await bulk_cursor.executemany(
                """
                INSERT INTO finance_helper_poc.source_records
                    (organization_id, client_id, import_job_id, source_row_number, record_data)
                VALUES (%s, %s, %s, %s, %s)
                """,
                [
                    (
                        context.organization_id,
                        str(client_id),
                        job_id,
                        row["source_row"],
                        Jsonb(row),
                    )
                    for row in valid_rows
                ],
            )

    final_status = "completed" if valid_rows else "failed"
    failure_code = None if valid_rows else "no_valid_records"
    cursor = await context.connection.execute(
        """
        UPDATE finance_helper_poc.import_jobs
        SET status = %s,
            valid_record_count = %s,
            invalid_record_count = %s,
            failure_code = %s,
            completed_at = CASE WHEN %s = 'completed' THEN now() ELSE NULL END
        WHERE id = %s AND organization_id = %s
        RETURNING id::text, client_id::text, source_type, status,
                  valid_record_count, invalid_record_count, created_at,
                  started_at, completed_at, failure_code, validation_summary
        """,
        (final_status, len(valid_rows), len(errors), failure_code, final_status, job_id, str(context.organization_id)),
    )
    row = await cursor.fetchone()
    await context.connection.execute(
        """
        INSERT INTO finance_helper_poc.audit_events
            (organization_id, actor_user_id, event_type, entity_type, entity_id, event_data)
        VALUES (%s, %s, %s, 'import_job', %s, %s::jsonb)
        """,
        (
            context.organization_id,
            context.internal_user_id,
            "import.completed" if valid_rows else "import.failed",
            job_id,
            json.dumps(
                {
                    "source_type": source_type,
                    "source_sha256": file_sha256,
                    "valid_record_count": len(valid_rows),
                    "invalid_record_count": len(errors),
                    "failure_code": failure_code,
                },
                separators=(",", ":"),
                sort_keys=True,
            ),
        ),
    )
    return _import_response(row)


@router.post("", status_code=status.HTTP_201_CREATED, summary="Validate and persist a CSV import")
async def create_import(
    request: Request,
    client_id: UUID = Query(...),
    source_type: Literal["gstr2b", "purchase_register"] = Query(...),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("imports.create")),
) -> dict:
    _require_development_poc()
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "text/csv":
        raise HTTPException(status_code=415, detail="Send the file as text/csv.")
    declared_length = request.headers.get("content-length")
    if declared_length and declared_length.isdigit() and int(declared_length) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="CSV exceeds the 4 MB limit.")
    content = await _read_bounded_body(request, MAX_FILE_BYTES, "CSV exceeds the 4 MB limit.")
    if not content:
        raise HTTPException(status_code=422, detail="CSV file is empty.")
    return await persist_csv_import(
        content,
        client_id=client_id,
        source_type=source_type,
        idempotency_key=idempotency_key,
        context=context,
    )


@router.get("", summary="List import history for the authorized organization")
async def list_imports(
    client_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10_000),
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("reconciliation.read")),
) -> dict:
    _require_development_poc()
    cursor = await context.connection.execute(
        """
        SELECT id::text, client_id::text, source_type, status,
               valid_record_count, invalid_record_count, created_at,
               started_at, completed_at, failure_code, validation_summary
        FROM finance_helper_poc.import_jobs
        WHERE organization_id = %s
          AND (%s::uuid IS NULL OR client_id = %s::uuid)
        ORDER BY created_at DESC, id DESC
        LIMIT %s OFFSET %s
        """,
        (
            str(context.organization_id),
            str(client_id) if client_id else None,
            str(client_id) if client_id else None,
            limit,
            offset,
        ),
    )
    return {
        "items": [_import_response(row) for row in await cursor.fetchall()],
        "limit": limit,
        "offset": offset,
    }


@router.get("/{job_id}", summary="Read one import job and its validation summary")
async def get_import(
    job_id: UUID,
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("reconciliation.read")),
) -> dict:
    _require_development_poc()
    cursor = await context.connection.execute(
        """
        SELECT id::text, client_id::text, source_type, status,
               valid_record_count, invalid_record_count, created_at,
               started_at, completed_at, failure_code, validation_summary
        FROM finance_helper_poc.import_jobs
        WHERE id = %s AND organization_id = %s
        """,
        (str(job_id), str(context.organization_id)),
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Import job was not found.")
    return _import_response(row)

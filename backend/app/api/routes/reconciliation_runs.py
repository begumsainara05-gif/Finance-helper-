"""Tenant-authorized persistent reconciliation runs (synthetic POC only)."""
from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from psycopg.types.json import Jsonb

from backend.app.auth.authorization import AuthorizedTenantContext
from backend.app.auth.dependencies import require_authorized_tenant
from backend.app.services.reconciliation import InvoiceRecord, RULES_VERSION, reconcile_records

router = APIRouter(prefix="/reconciliation/runs", tags=["reconciliation-runs-poc"])
IDEMPOTENCY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,160}$")
CLASSIFICATION_MAP = {
    "exact_match": "exact",
    "partial_match": "partial",
    "duplicate_candidate": "duplicate_candidate",
    "missing_in_gstr2b": "missing_gstr2b",
    "missing_in_purchase_register": "missing_purchase_register",
}


class ReconciliationRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    gstr2b_import_job_id: UUID
    purchase_register_import_job_id: UUID

    @model_validator(mode="after")
    def validate_distinct_imports(self):
        if self.gstr2b_import_job_id == self.purchase_register_import_job_id:
            raise ValueError("GSTR-2B and purchase-register imports must be different jobs.")
        return self


def _require_development_poc() -> None:
    if os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() != "development":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Persistent reconciliation is disabled outside the development POC.",
        )


def _request_fingerprint(payload: ReconciliationRunCreate) -> str:
    canonical = {
        "client_id": str(payload.client_id),
        "gstr2b_import_job_id": str(payload.gstr2b_import_job_id),
        "purchase_register_import_job_id": str(payload.purchase_register_import_job_id),
        "rules_version": RULES_VERSION,
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def _run_summary(context: AuthorizedTenantContext, run_id: str, *, replay: bool = False) -> dict:
    cursor = await context.connection.execute(
        """
        SELECT id::text, client_id::text, rules_version, status,
               result_count, created_at, started_at, completed_at
        FROM finance_helper_poc.reconciliation_runs
        WHERE id = %s AND organization_id = %s
        """,
        (run_id, str(context.organization_id)),
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Reconciliation run was not found.")
    counts_cursor = await context.connection.execute(
        """
        SELECT classification, count(*)
        FROM finance_helper_poc.match_results
        WHERE reconciliation_run_id = %s AND organization_id = %s
        GROUP BY classification
        ORDER BY classification
        """,
        (run_id, str(context.organization_id)),
    )
    category_counts = {item[0]: item[1] for item in await counts_cursor.fetchall()}
    # Preparers can run reconciliations but cannot read the exception queue.
    # Every non-exact classification creates exactly one case in this transaction.
    exception_count = sum(
        count for classification, count in category_counts.items()
        if classification != "exact"
    )
    return {
        "id": row[0],
        "client_id": row[1],
        "rules_version": row[2],
        "status": row[3],
        "result_count": row[4],
        "category_counts": category_counts,
        "exception_count": exception_count,
        "created_at": row[5],
        "started_at": row[6],
        "completed_at": row[7],
        "idempotent_replay": replay,
        "tax_determination": False,
    }


async def create_persistent_reconciliation_run(
    payload: ReconciliationRunCreate,
    *,
    idempotency_key: str,
    context: AuthorizedTenantContext,
) -> dict:
    _require_development_poc()
    if not IDEMPOTENCY_PATTERN.fullmatch(idempotency_key):
        raise HTTPException(status_code=422, detail="Idempotency-Key must be 1-160 safe ASCII characters.")
    fingerprint = _request_fingerprint(payload)

    # A missing-row SELECT FOR UPDATE cannot serialize two first requests.
    # Lock by organization/key before lookup, matching the import lifecycle.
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
        SELECT id::text, request_sha256
        FROM finance_helper_poc.reconciliation_runs
        WHERE organization_id = %s AND idempotency_key = %s
        FOR UPDATE
        """,
        (context.organization_id, idempotency_key),
    )
    existing = await existing_cursor.fetchone()
    if existing is not None:
        if existing[1] != fingerprint:
            raise HTTPException(status_code=409, detail="Idempotency-Key was already used for a different reconciliation run.")
        return await _run_summary(context, existing[0], replay=True)

    client_cursor = await context.connection.execute(
        "SELECT status FROM finance_helper_poc.clients WHERE id = %s AND organization_id = %s",
        (str(payload.client_id), str(context.organization_id)),
    )
    client = await client_cursor.fetchone()
    if client is None:
        raise HTTPException(status_code=404, detail="Client was not found in this organization.")
    if client[0] != "active":
        raise HTTPException(status_code=409, detail="Archived clients cannot start reconciliation runs.")

    imports_cursor = await context.connection.execute(
        """
        SELECT id::text, client_id::text, source_type, status, valid_record_count
        FROM finance_helper_poc.import_jobs
        WHERE organization_id = %s AND id IN (%s, %s)
        """,
        (str(context.organization_id), str(payload.gstr2b_import_job_id), str(payload.purchase_register_import_job_id)),
    )
    import_rows = await imports_cursor.fetchall()
    by_id = {row[0]: row for row in import_rows}
    gstr2b = by_id.get(str(payload.gstr2b_import_job_id))
    purchase = by_id.get(str(payload.purchase_register_import_job_id))
    if gstr2b is None or purchase is None:
        raise HTTPException(status_code=404, detail="One or both import jobs were not found in this organization.")
    if gstr2b[1] != str(payload.client_id) or purchase[1] != str(payload.client_id):
        raise HTTPException(status_code=422, detail="Both imports must belong to the selected client.")
    if gstr2b[2] != "gstr2b" or purchase[2] != "purchase_register":
        raise HTTPException(status_code=422, detail="Import source types do not match the reconciliation inputs.")
    if gstr2b[3] != "completed" or purchase[3] != "completed":
        raise HTTPException(status_code=409, detail="Both imports must complete successfully before reconciliation.")

    cursor = await context.connection.execute(
        """
        INSERT INTO finance_helper_poc.reconciliation_runs
            (organization_id, client_id, idempotency_key, rules_version, status,
             gstr2b_import_job_id, purchase_register_import_job_id, request_sha256)
        VALUES (%s, %s, %s, %s, 'queued', %s, %s, %s)
        RETURNING id::text
        """,
        (
            context.organization_id,
            str(payload.client_id),
            idempotency_key,
            RULES_VERSION,
            str(payload.gstr2b_import_job_id),
            str(payload.purchase_register_import_job_id),
            fingerprint,
        ),
    )
    run_id = (await cursor.fetchone())[0]
    await context.connection.execute(
        "UPDATE finance_helper_poc.reconciliation_runs SET status = 'processing', started_at = now() WHERE id = %s AND organization_id = %s",
        (run_id, str(context.organization_id)),
    )

    async def load_records(import_id: UUID) -> tuple[list[InvoiceRecord], dict[int, str]]:
        rows_cursor = await context.connection.execute(
            """
            SELECT id::text, source_row_number, record_data
            FROM finance_helper_poc.source_records
            WHERE import_job_id = %s AND organization_id = %s
            ORDER BY source_row_number
            """,
            (str(import_id), str(context.organization_id)),
        )
        records: list[InvoiceRecord] = []
        row_ids: dict[int, str] = {}
        for source_id, row_number, record_data in await rows_cursor.fetchall():
            try:
                record = InvoiceRecord.model_validate(record_data)
            except Exception as exc:
                raise HTTPException(
                    status_code=409,
                    detail="An import contains legacy or invalid normalized records; re-import it before reconciliation.",
                ) from exc
            if record.source_row != row_number or row_number in row_ids:
                raise HTTPException(status_code=409, detail="An import contains inconsistent source-row lineage.")
            records.append(record)
            row_ids[row_number] = source_id
        if not records:
            raise HTTPException(status_code=409, detail="Both imports must contain at least one valid invoice record.")
        return records, row_ids

    gstr_records, gstr_ids = await load_records(payload.gstr2b_import_job_id)
    purchase_records, purchase_ids = await load_records(payload.purchase_register_import_job_id)
    comparison = reconcile_records(gstr_records, purchase_records)
    created_exceptions = 0

    for result in comparison["results"]:
        category = result["category"]
        classification = CLASSIFICATION_MAP[category]
        left_rows = result["gstr2b_rows"]
        right_rows = result["purchase_rows"]
        left_ids = [gstr_ids[row] for row in left_rows]
        right_ids = [purchase_ids[row] for row in right_rows]
        key_data = {
            "category": category,
            "match_key": result["match_key"],
            "rules_version": RULES_VERSION,
        }
        result_key = hashlib.sha256(
            json.dumps(key_data, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        difference_summary = {
            "match_key": result["match_key"],
            "differences": result["differences"],
            "explanation": result["explanation"],
            "gstr2b_source_rows": left_rows,
            "purchase_source_rows": right_rows,
            "gstr2b_source_record_ids": left_ids,
            "purchase_source_record_ids": right_ids,
        }
        await context.connection.execute(
            """
            INSERT INTO finance_helper_poc.match_results
                (organization_id, client_id, reconciliation_run_id, result_key,
                 classification, left_source_record_id, right_source_record_id, difference_summary)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                context.organization_id,
                str(payload.client_id),
                run_id,
                result_key,
                classification,
                left_ids[0] if left_ids else None,
                right_ids[0] if right_ids else None,
                Jsonb(difference_summary),
            ),
        )
        if classification != "exact":
            cursor = await context.connection.execute(
                """
                INSERT INTO finance_helper_poc.exception_cases
                    (organization_id, client_id, reconciliation_run_id, case_key, status)
                VALUES (%s, %s, %s, %s, 'open')
                """,
                (context.organization_id, str(payload.client_id), run_id, f"reconciliation:{result_key}"),
            )
            created_exceptions += max(cursor.rowcount, 0)

    await context.connection.execute(
        """
        UPDATE finance_helper_poc.reconciliation_runs
        SET status = 'completed', result_count = %s, completed_at = now()
        WHERE id = %s AND organization_id = %s
        """,
        (comparison["result_count"], run_id, str(context.organization_id)),
    )
    await context.connection.execute(
        """
        INSERT INTO finance_helper_poc.audit_events
            (organization_id, actor_user_id, event_type, entity_type, entity_id, event_data)
        VALUES (%s, %s, 'reconciliation.completed', 'reconciliation_run', %s, %s::jsonb)
        """,
        (
            context.organization_id,
            context.internal_user_id,
            run_id,
            json.dumps(
                {
                    "rules_version": RULES_VERSION,
                    "gstr2b_import_job_id": str(payload.gstr2b_import_job_id),
                    "purchase_register_import_job_id": str(payload.purchase_register_import_job_id),
                    "result_count": comparison["result_count"],
                    "exception_count": created_exceptions,
                    "category_counts": comparison["category_counts"],
                },
                separators=(",", ":"),
                sort_keys=True,
            ),
        ),
    )
    return await _run_summary(context, run_id)


@router.post("", status_code=status.HTTP_201_CREATED, summary="Persist a deterministic reconciliation run")
async def create_reconciliation_run(
    payload: ReconciliationRunCreate,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("reconciliation.run")),
) -> dict:
    _require_development_poc()
    return await create_persistent_reconciliation_run(
        payload,
        idempotency_key=idempotency_key,
        context=context,
    )


@router.get("", summary="List persisted reconciliation runs for the authorized organization")
async def list_reconciliation_runs(
    client_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10_000),
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("reconciliation.read")),
) -> dict:
    _require_development_poc()
    filters = (
        str(context.organization_id),
        str(client_id) if client_id else None,
        str(client_id) if client_id else None,
    )
    count_cursor = await context.connection.execute(
        """
        SELECT count(*)
        FROM finance_helper_poc.reconciliation_runs
        WHERE organization_id = %s
          AND (%s::uuid IS NULL OR client_id = %s::uuid)
        """,
        filters,
    )
    total_count = (await count_cursor.fetchone())[0]
    cursor = await context.connection.execute(
        """
        SELECT id::text, client_id::text, rules_version, status,
               result_count, created_at, started_at, completed_at
        FROM finance_helper_poc.reconciliation_runs
        WHERE organization_id = %s
          AND (%s::uuid IS NULL OR client_id = %s::uuid)
        ORDER BY created_at DESC, id DESC
        LIMIT %s OFFSET %s
        """,
        (*filters, limit, offset),
    )
    return {
        "items": [
            {
                "id": row[0],
                "client_id": row[1],
                "rules_version": row[2],
                "status": row[3],
                "result_count": row[4],
                "created_at": row[5],
                "started_at": row[6],
                "completed_at": row[7],
            }
            for row in await cursor.fetchall()
        ],
        "total_count": total_count,
        "limit": limit,
        "offset": offset,
    }


@router.get("/{run_id}", summary="Read a reconciliation run and traceable match results")
async def get_reconciliation_run(
    run_id: UUID,
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10_000),
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("reconciliation.read")),
) -> dict:
    _require_development_poc()
    summary = await _run_summary(context, str(run_id))
    cursor = await context.connection.execute(
        """
        SELECT id::text, result_key, classification,
               left_source_record_id::text, right_source_record_id::text,
               difference_summary, created_at
        FROM finance_helper_poc.match_results
        WHERE reconciliation_run_id = %s AND organization_id = %s
        ORDER BY result_key
        LIMIT %s OFFSET %s
        """,
        (str(run_id), str(context.organization_id), limit, offset),
    )
    summary["matches"] = [
        {
            "id": row[0],
            "result_key": row[1],
            "classification": row[2],
            "left_source_record_id": row[3],
            "right_source_record_id": row[4],
            "difference_summary": row[5],
            "created_at": row[6],
        }
        for row in await cursor.fetchall()
    ]
    summary["match_limit"] = limit
    summary["match_offset"] = offset
    return summary

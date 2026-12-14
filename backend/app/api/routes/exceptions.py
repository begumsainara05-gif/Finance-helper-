"""Tenant-authorized exception queue, comments and assignments (development POC only)."""
from __future__ import annotations

import json
import os
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from psycopg.errors import UniqueViolation

from backend.app.auth.authorization import AuthorizedTenantContext
from backend.app.auth.dependencies import require_authorized_tenant

router = APIRouter(prefix="/exceptions", tags=["exceptions-poc"])


class CommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(min_length=1, max_length=4000)

    @field_validator("body")
    @classmethod
    def validate_body(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Comment cannot be blank.")
        return normalized


class AssignmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assigned_user_id: UUID


class CaseStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["open", "in_review", "resolved", "dismissed"]


def _require_development_poc() -> None:
    if os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() != "development":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Exception persistence is disabled outside the development POC.",
        )


async def _audit(
    context: AuthorizedTenantContext,
    *,
    event_type: str,
    entity_id: str,
    event_data: dict,
) -> None:
    await context.connection.execute(
        """
        INSERT INTO finance_helper_poc.audit_events
            (organization_id, actor_user_id, event_type, entity_type, entity_id, event_data)
        VALUES (%s, %s, %s, 'exception_case', %s, %s::jsonb)
        """,
        (
            context.organization_id,
            context.internal_user_id,
            event_type,
            entity_id,
            json.dumps(event_data, separators=(",", ":"), sort_keys=True),
        ),
    )


async def _case_client_id(context: AuthorizedTenantContext, case_id: UUID) -> str:
    cursor = await context.connection.execute(
        """
        SELECT client_id::text
        FROM finance_helper_poc.exception_cases
        WHERE id = %s AND organization_id = %s
        """,
        (str(case_id), str(context.organization_id)),
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Exception case was not found.")
    return row[0]


@router.get("", summary="List the authorized tenant exception queue")
async def list_exceptions(
    client_id: UUID | None = None,
    case_status: Literal["open", "in_review", "resolved", "dismissed"] | None = Query(
        default=None, alias="status"
    ),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10_000),
    search: str = "",
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("exceptions.read")),
) -> dict:
    _require_development_poc()
    clauses = ["ec.organization_id = %s"]
    params: list[object] = [str(context.organization_id)]
    if client_id is not None:
        clauses.append("ec.client_id = %s")
        params.append(str(client_id))
    if case_status is not None:
        clauses.append("ec.status = %s")
        params.append(case_status)
    if len(search) > 120:
        raise HTTPException(status_code=422, detail="Search query must be 120 characters or fewer.")
    normalized_search = search.strip()
    if normalized_search:
        pattern = f"%{normalized_search}%"
        clauses.append(
            """(
                ec.case_key ILIKE %s
                OR EXISTS (
                    SELECT 1 FROM finance_helper_poc.clients AS search_client
                    WHERE search_client.id = ec.client_id
                      AND search_client.organization_id = ec.organization_id
                      AND search_client.display_name ILIKE %s
                )
                OR EXISTS (
                    SELECT 1 FROM finance_helper_poc.match_results AS search_result
                    WHERE search_result.reconciliation_run_id = ec.reconciliation_run_id
                      AND search_result.organization_id = ec.organization_id
                      AND search_result.result_key = split_part(ec.case_key, ':', 2)
                      AND (
                          search_result.difference_summary->'match_key'->>'invoice_number' ILIKE %s
                          OR search_result.difference_summary->'match_key'->>'supplier_gstin' ILIKE %s
                      )
                )
            )"""
        )
        params.extend([pattern, pattern, pattern, pattern])
    where = "WHERE " + " AND ".join(clauses)
    count_cursor = await context.connection.execute(
        f"""
        SELECT count(*)
        FROM finance_helper_poc.exception_cases AS ec
        {where}
        """,
        tuple(params),
    )
    total_count = (await count_cursor.fetchone())[0]
    cursor = await context.connection.execute(
        f"""
        SELECT ec.id::text, ec.client_id::text, c.display_name,
               ec.reconciliation_run_id::text, ec.case_key, ec.status, ec.created_at,
               mr.difference_summary
        FROM finance_helper_poc.exception_cases AS ec
        JOIN finance_helper_poc.clients AS c
          ON c.id = ec.client_id
         AND c.organization_id = ec.organization_id
        LEFT JOIN finance_helper_poc.match_results AS mr
          ON mr.reconciliation_run_id = ec.reconciliation_run_id
         AND mr.organization_id = ec.organization_id
         AND mr.result_key = split_part(ec.case_key, ':', 2)
        {where}
        ORDER BY ec.created_at DESC, ec.id DESC
        LIMIT %s OFFSET %s
        """,
        (*params, limit, offset),
    )
    rows = await cursor.fetchall()
    return {
        "items": [
            {
                "id": row[0],
                "client_id": row[1],
                "client_name": row[2],
                "reconciliation_run_id": row[3],
                "case_key": row[4],
                "status": row[5],
                "created_at": row[6],
                "difference_summary": row[7],
            }
            for row in rows
        ],
        "total_count": total_count,
        "limit": limit,
        "offset": offset,
    }


@router.get("/{case_id}/comments", summary="List comments for an exception")
async def list_case_comments(
    case_id: UUID,
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("exceptions.read")),
) -> dict:
    _require_development_poc()
    await _case_client_id(context, case_id)
    cursor = await context.connection.execute(
        """
        SELECT id::text, author_user_id::text, body, created_at
        FROM finance_helper_poc.case_comments
        WHERE exception_case_id = %s AND organization_id = %s
        ORDER BY created_at, id
        """,
        (str(case_id), str(context.organization_id)),
    )
    return {
        "items": [
            {"id": row[0], "author_user_id": row[1], "body": row[2], "created_at": row[3]}
            for row in await cursor.fetchall()
        ]
    }


@router.post("/{case_id}/comments", status_code=status.HTTP_201_CREATED)
async def add_case_comment(
    case_id: UUID,
    payload: CommentCreate,
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("exceptions.review")),
) -> dict:
    _require_development_poc()
    client_id = await _case_client_id(context, case_id)
    cursor = await context.connection.execute(
        """
        INSERT INTO finance_helper_poc.case_comments
            (organization_id, client_id, exception_case_id, author_user_id, body)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id::text, author_user_id::text, body, created_at
        """,
        (
            context.organization_id,
            client_id,
            str(case_id),
            context.internal_user_id,
            payload.body,
        ),
    )
    row = await cursor.fetchone()
    await _audit(
        context,
        event_type="exception.comment_added",
        entity_id=str(case_id),
        event_data={"comment_id": row[0]},
    )
    return {"id": row[0], "author_user_id": row[1], "body": row[2], "created_at": row[3]}


@router.post("/{case_id}/assign", status_code=status.HTTP_201_CREATED)
async def assign_exception(
    case_id: UUID,
    payload: AssignmentCreate,
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("exceptions.review")),
) -> dict:
    _require_development_poc()
    client_id = await _case_client_id(context, case_id)
    cursor = await context.connection.execute(
        "SELECT finance_helper_poc.is_active_org_member(%s)",
        (str(payload.assigned_user_id),),
    )
    member_row = await cursor.fetchone()
    if member_row is None or member_row[0] is not True:
        raise HTTPException(status_code=422, detail="Assignee must be an active organization member.")
    try:
        # A savepoint keeps the outer authorized transaction usable if a concurrent
        # request wins the partial unique active-assignment index race.
        async with context.connection.transaction():
            cursor = await context.connection.execute(
                """
                INSERT INTO finance_helper_poc.exception_assignments
                    (organization_id, client_id, exception_case_id, assigned_user_id, assigned_by_user_id)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id::text, assigned_user_id::text, assigned_by_user_id::text, status, assigned_at
                """,
                (
                    context.organization_id,
                    client_id,
                    str(case_id),
                    str(payload.assigned_user_id),
                    context.internal_user_id,
                ),
            )
            row = await cursor.fetchone()
    except UniqueViolation as exc:
        raise HTTPException(
            status_code=409,
            detail="This exception already has an active assignment.",
        ) from exc
    await _audit(
        context,
        event_type="exception.assigned",
        entity_id=str(case_id),
        event_data={"assignment_id": row[0], "assigned_user_id": row[1]},
    )
    return {
        "id": row[0],
        "assigned_user_id": row[1],
        "assigned_by_user_id": row[2],
        "status": row[3],
        "assigned_at": row[4],
    }


@router.patch("/{case_id}/status")
async def update_exception_status(
    case_id: UUID,
    payload: CaseStatusUpdate,
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("exceptions.review")),
) -> dict:
    _require_development_poc()
    await _case_client_id(context, case_id)
    cursor = await context.connection.execute(
        """
        UPDATE finance_helper_poc.exception_cases
        SET status = %s
        WHERE id = %s AND organization_id = %s AND status <> %s
        RETURNING id::text, status
        """,
        (payload.status, str(case_id), str(context.organization_id), payload.status),
    )
    changed = await cursor.fetchone()
    if changed is not None:
        await _audit(
            context,
            event_type="exception.status_changed",
            entity_id=changed[0],
            event_data={"status": changed[1]},
        )
        return {"id": changed[0], "status": changed[1]}

    cursor = await context.connection.execute(
        "SELECT id::text, status FROM finance_helper_poc.exception_cases WHERE id = %s AND organization_id = %s",
        (str(case_id), str(context.organization_id)),
    )
    existing = await cursor.fetchone()
    if existing is None:
        raise HTTPException(status_code=404, detail="Exception case was not found.")
    # Idempotent repeat: no duplicate audit event.
    return {"id": existing[0], "status": existing[1]}


@router.get(
    "/{case_id}/assignments",
    summary="List assignment history for an exception",
)
async def list_exception_assignments(
    case_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10_000),
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("exceptions.read")),
) -> dict:
    _require_development_poc()
    await _case_client_id(context, case_id)
    count_cursor = await context.connection.execute(
        """
        SELECT count(*)
        FROM finance_helper_poc.exception_assignments
        WHERE exception_case_id = %s AND organization_id = %s
        """,
        (str(case_id), str(context.organization_id)),
    )
    total_count = (await count_cursor.fetchone())[0]
    cursor = await context.connection.execute(
        """
        SELECT id::text, assigned_user_id::text, assigned_by_user_id::text,
               status, assigned_at, revoked_at
        FROM finance_helper_poc.exception_assignments
        WHERE exception_case_id = %s AND organization_id = %s
        ORDER BY assigned_at DESC, id DESC
        LIMIT %s OFFSET %s
        """,
        (str(case_id), str(context.organization_id), limit, offset),
    )
    return {
        "items": [
            {
                "id": row[0],
                "assigned_user_id": row[1],
                "assigned_by_user_id": row[2],
                "status": row[3],
                "assigned_at": row[4],
                "revoked_at": row[5],
            }
            for row in await cursor.fetchall()
        ],
        "total_count": total_count,
        "limit": limit,
        "offset": offset,
    }


@router.post(
    "/{case_id}/assignments/{assignment_id}/revoke",
    summary="Revoke the active assignment for an exception",
)
async def revoke_exception_assignment(
    case_id: UUID,
    assignment_id: UUID,
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("exceptions.review")),
) -> dict:
    _require_development_poc()
    await _case_client_id(context, case_id)
    cursor = await context.connection.execute(
        """
        UPDATE finance_helper_poc.exception_assignments
        SET status = 'revoked', revoked_at = now()
        WHERE id = %s
          AND exception_case_id = %s
          AND organization_id = %s
          AND status = 'active'
        RETURNING id::text, assigned_user_id::text, assigned_by_user_id::text,
                  status, assigned_at, revoked_at
        """,
        (str(assignment_id), str(case_id), str(context.organization_id)),
    )
    changed = await cursor.fetchone()
    if changed is not None:
        await _audit(
            context,
            event_type="exception.assignment_revoked",
            entity_id=str(case_id),
            event_data={"assignment_id": changed[0], "assigned_user_id": changed[1]},
        )
        return {
            "id": changed[0],
            "assigned_user_id": changed[1],
            "assigned_by_user_id": changed[2],
            "status": changed[3],
            "assigned_at": changed[4],
            "revoked_at": changed[5],
        }

    cursor = await context.connection.execute(
        """
        SELECT id::text, assigned_user_id::text, assigned_by_user_id::text,
               status, assigned_at, revoked_at
        FROM finance_helper_poc.exception_assignments
        WHERE id = %s AND exception_case_id = %s
        """,
        (str(assignment_id), str(case_id)),
    )
    existing = await cursor.fetchone()
    if existing is None:
        raise HTTPException(status_code=404, detail="Active assignment was not found.")
    # Repeated revocation is idempotent and does not create duplicate audit events.
    return {
        "id": existing[0],
        "assigned_user_id": existing[1],
        "assigned_by_user_id": existing[2],
        "status": existing[3],
        "assigned_at": existing[4],
        "revoked_at": existing[5],
    }

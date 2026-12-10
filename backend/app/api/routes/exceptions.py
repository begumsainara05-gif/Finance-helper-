"""Tenant-authorized exception review operations for the synthetic POC.

This router is development-only. It uses the experimental finance_helper_poc
schema and must not be enabled against production or real taxpayer data.
"""
from __future__ import annotations

import json
import os
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.auth.authorization import AuthorizedTenantContext
from backend.app.auth.dependencies import require_authorized_tenant

router = APIRouter(prefix="/exceptions", tags=["exceptions-poc"])

ExceptionStatus = Literal["open", "in_review", "resolved", "dismissed"]
TERMINAL_STATUSES = frozenset({"resolved", "dismissed"})


class CommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=4000)

    @field_validator("body")
    @classmethod
    def normalize_body(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Comment cannot be blank.")
        return normalized


class ExceptionStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ExceptionStatus


def _require_development_poc() -> None:
    if os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() != "development":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Exception persistence is disabled outside the development POC.",
        )


async def _lock_exception(
    context: AuthorizedTenantContext,
    exception_id: UUID,
) -> tuple[str, str]:
    cursor = await context.connection.execute(
        """
        SELECT id::text, status
        FROM finance_helper_poc.exception_cases
        WHERE id = %s
        FOR UPDATE
        """,
        (str(exception_id),),
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Exception was not found.")
    return row[0], row[1]


async def _record_audit(
    context: AuthorizedTenantContext,
    *,
    event_type: str,
    exception_id: str,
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
            exception_id,
            json.dumps(event_data, separators=(",", ":"), sort_keys=True),
        ),
    )


@router.get("", summary="List exceptions in the authorized organization")
async def list_exceptions(
    client_id: UUID | None = Query(default=None),
    case_status: ExceptionStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10_000),
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("exceptions.read")),
) -> dict:
    _require_development_poc()
    cursor = await context.connection.execute(
        """
        SELECT
            exception.id::text,
            exception.client_id::text,
            client.display_name,
            exception.reconciliation_run_id::text,
            exception.case_key,
            exception.status,
            exception.created_at,
            active_assignment.assigned_user_id::text
        FROM finance_helper_poc.exception_cases AS exception
        JOIN finance_helper_poc.clients AS client
          ON client.id = exception.client_id
         AND client.organization_id = exception.organization_id
        LEFT JOIN finance_helper_poc.exception_assignments AS active_assignment
          ON active_assignment.exception_case_id = exception.id
         AND active_assignment.organization_id = exception.organization_id
         AND active_assignment.status = 'active'
        WHERE exception.organization_id = %s
          AND (%s::uuid IS NULL OR exception.client_id = %s::uuid)
          AND (%s::text IS NULL OR exception.status = %s::text)
        ORDER BY exception.created_at DESC, exception.id DESC
        LIMIT %s OFFSET %s
        """,
        (
            context.organization_id,
            str(client_id) if client_id else None,
            str(client_id) if client_id else None,
            case_status,
            case_status,
            limit,
            offset,
        ),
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
                "assigned_user_id": row[7],
            }
            for row in rows
        ],
        "limit": limit,
        "offset": offset,
    }


@router.post("/{exception_id}/comments", status_code=status.HTTP_201_CREATED)
async def add_exception_comment(
    exception_id: UUID,
    payload: CommentCreate,
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("exceptions.review")),
) -> dict:
    _require_development_poc()
    case_id, _current_status = await _lock_exception(context, exception_id)
    cursor = await context.connection.execute(
        """
        INSERT INTO finance_helper_poc.case_comments
            (organization_id, client_id, exception_case_id, author_user_id, body)
        SELECT organization_id, client_id, id, %s, %s
        FROM finance_helper_poc.exception_cases
        WHERE id = %s
        RETURNING id::text, author_user_id::text, body, created_at
        """,
        (context.internal_user_id, payload.body, case_id),
    )
    row = await cursor.fetchone()
    await _record_audit(
        context,
        event_type="exception.comment_added",
        exception_id=case_id,
        event_data={"comment_id": row[0]},
    )
    return {
        "id": row[0],
        "exception_id": case_id,
        "author_user_id": row[1],
        "body": row[2],
        "created_at": row[3],
    }


@router.patch("/{exception_id}/status")
async def update_exception_status(
    exception_id: UUID,
    payload: ExceptionStatusUpdate,
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("exceptions.review")),
) -> dict:
    _require_development_poc()
    case_id, current_status = await _lock_exception(context, exception_id)
    if current_status == payload.status:
        return {"id": case_id, "status": current_status}
    if current_status in TERMINAL_STATUSES:
        raise HTTPException(
            status_code=409,
            detail="Resolved or dismissed exceptions cannot be reopened in this workflow.",
        )

    cursor = await context.connection.execute(
        """
        UPDATE finance_helper_poc.exception_cases
        SET status = %s
        WHERE id = %s
        RETURNING status
        """,
        (payload.status, case_id),
    )
    row = await cursor.fetchone()
    await _record_audit(
        context,
        event_type="exception.status_changed",
        exception_id=case_id,
        event_data={"from": current_status, "to": row[0]},
    )
    return {"id": case_id, "status": row[0]}


@router.post("/{exception_id}/assign-to-self")
async def assign_exception_to_self(
    exception_id: UUID,
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("exceptions.review")),
) -> dict:
    """Assign to the verified actor only; team-member selection is not implemented."""
    _require_development_poc()
    case_id, _current_status = await _lock_exception(context, exception_id)

    cursor = await context.connection.execute(
        """
        SELECT id::text, assigned_user_id::text
        FROM finance_helper_poc.exception_assignments
        WHERE exception_case_id = %s AND status = 'active'
        """,
        (case_id,),
    )
    current = await cursor.fetchone()
    if current is not None and current[1] == context.internal_user_id:
        return {
            "id": current[0],
            "exception_id": case_id,
            "assigned_user_id": context.internal_user_id,
            "status": "active",
        }

    await context.connection.execute(
        """
        UPDATE finance_helper_poc.exception_assignments
        SET status = 'revoked', revoked_at = now()
        WHERE exception_case_id = %s AND status = 'active'
        """,
        (case_id,),
    )
    cursor = await context.connection.execute(
        """
        INSERT INTO finance_helper_poc.exception_assignments
            (organization_id, client_id, exception_case_id, assigned_user_id, assigned_by_user_id)
        SELECT organization_id, client_id, id, %s, %s
        FROM finance_helper_poc.exception_cases
        WHERE id = %s
        RETURNING id::text
        """,
        (context.internal_user_id, context.internal_user_id, case_id),
    )
    row = await cursor.fetchone()
    await _record_audit(
        context,
        event_type="exception.assigned_to_self",
        exception_id=case_id,
        event_data={"assignment_id": row[0], "assigned_user_id": context.internal_user_id},
    )
    return {
        "id": row[0],
        "exception_id": case_id,
        "assigned_user_id": context.internal_user_id,
        "status": "active",
    }

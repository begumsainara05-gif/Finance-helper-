"""Tenant-authorized client workspace endpoints for the synthetic POC.

These routes are deliberately development-only until the POC schema is replaced
by reviewed production migrations and an approved database deployment.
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

router = APIRouter(prefix="/clients", tags=["clients-poc"])


class ClientCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=200)

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Client name cannot be blank.")
        return normalized


class ClientRecord(BaseModel):
    id: str
    display_name: str
    status: Literal["active", "archived"]
    created_at: str


def _require_development_poc() -> None:
    if os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() != "development":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Client persistence is disabled outside the development POC.",
        )


def _client_record(row: tuple) -> dict:
    return {
        "id": str(row[0]),
        "display_name": row[1],
        "status": row[2],
        "created_at": row[3],
    }


async def _record_audit(
    context: AuthorizedTenantContext,
    *,
    event_type: str,
    client_id: str,
    event_data: dict,
) -> None:
    await context.connection.execute(
        """
        INSERT INTO finance_helper_poc.audit_events
            (organization_id, actor_user_id, event_type, entity_type, entity_id, event_data)
        VALUES (%s, %s, %s, 'client', %s, %s::jsonb)
        """,
        (
            context.organization_id,
            context.internal_user_id,
            event_type,
            client_id,
            json.dumps(event_data, separators=(",", ":"), sort_keys=True),
        ),
    )


@router.get("", summary="List clients in the authorized organization")
async def list_clients(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10_000),
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("clients.read")),
) -> dict:
    _require_development_poc()
    cursor = await context.connection.execute(
        """
        SELECT id::text, display_name, status, created_at
        FROM finance_helper_poc.clients
        ORDER BY created_at DESC, id DESC
        LIMIT %s OFFSET %s
        """,
        (limit, offset),
    )
    rows = await cursor.fetchall()
    return {
        "items": [_client_record(row) for row in rows],
        "limit": limit,
        "offset": offset,
    }


@router.post("", status_code=status.HTTP_201_CREATED, summary="Create a client workspace")
async def create_client(
    payload: ClientCreate,
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("clients.manage")),
) -> dict:
    _require_development_poc()
    cursor = await context.connection.execute(
        """
        INSERT INTO finance_helper_poc.clients (organization_id, display_name)
        VALUES (%s, %s)
        RETURNING id::text, display_name, status, created_at
        """,
        (context.organization_id, payload.display_name),
    )
    row = await cursor.fetchone()
    record = _client_record(row)
    await _record_audit(
        context,
        event_type="client.created",
        client_id=record["id"],
        event_data={"display_name": record["display_name"]},
    )
    return record


@router.post("/{client_id}/archive", summary="Archive a client workspace")
async def archive_client(
    client_id: UUID,
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("clients.manage")),
) -> dict:
    _require_development_poc()
    cursor = await context.connection.execute(
        """
        UPDATE finance_helper_poc.clients
        SET status = 'archived'
        WHERE id = %s AND status = 'active'
        RETURNING id::text, display_name, status, created_at
        """,
        (str(client_id),),
    )
    row = await cursor.fetchone()
    if row is not None:
        record = _client_record(row)
        await _record_audit(
            context,
            event_type="client.archived",
            client_id=record["id"],
            event_data={"status": "archived"},
        )
        return record

    cursor = await context.connection.execute(
        """
        SELECT id::text, display_name, status, created_at
        FROM finance_helper_poc.clients
        WHERE id = %s
        """,
        (str(client_id),),
    )
    existing = await cursor.fetchone()
    if existing is None:
        raise HTTPException(status_code=404, detail="Client was not found.")
    return _client_record(existing)

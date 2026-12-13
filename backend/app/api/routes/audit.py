"""Read-only, tenant-scoped audit history endpoint (development POC only)."""
from __future__ import annotations

import os
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.app.auth.authorization import AuthorizedTenantContext
from backend.app.auth.dependencies import require_authorized_tenant

router = APIRouter(prefix="/audit-events", tags=["audit-poc"])
EVENT_TYPE_PATTERN = re.compile(r"^[a-z][a-z0-9_.]{1,95}$")


def _require_development_poc() -> None:
    if os.getenv("FINANCE_HELPER_ENV", "production").strip().lower() != "development":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Audit history is disabled outside the development POC.",
        )


@router.get("", summary="Read append-only audit history for the authorized organization")
async def list_audit_events(
    event_type: str | None = Query(default=None, min_length=2, max_length=96),
    entity_type: Literal["client", "exception_case", "import_job", "reconciliation_run"] | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10_000),
    context: AuthorizedTenantContext = Depends(require_authorized_tenant("audit.read")),
) -> dict:
    _require_development_poc()
    # Keep tenant scoping explicit even when PostgreSQL RLS is enabled.
    clauses: list[str] = ["organization_id = %s"]
    params: list[object] = [str(context.organization_id)]
    if event_type is not None:
        if not EVENT_TYPE_PATTERN.fullmatch(event_type):
            raise HTTPException(status_code=422, detail="Invalid event_type filter.")
        clauses.append("event_type = %s")
        params.append(event_type)
    if entity_type is not None:
        clauses.append("entity_type = %s")
        params.append(entity_type)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    cursor = await context.connection.execute(
        f"""
        SELECT id::text, actor_user_id::text, event_type, entity_type,
               entity_id, event_data, occurred_at
        FROM finance_helper_poc.audit_events
        {where}
        ORDER BY occurred_at DESC, id DESC
        LIMIT %s OFFSET %s
        """,
        (*params, limit, offset),
    )
    rows = await cursor.fetchall()
    return {
        "items": [
            {
                "id": row[0],
                "actor_user_id": row[1],
                "event_type": row[2],
                "entity_type": row[3],
                "entity_id": row[4],
                "event_data": row[5],
                "occurred_at": row[6],
            }
            for row in rows
        ],
        "limit": limit,
        "offset": offset,
    }

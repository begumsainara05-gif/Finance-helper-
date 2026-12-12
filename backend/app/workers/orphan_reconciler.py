"""Durable, lease-fenced cleanup for unregistered quarantine object versions.

Every old inventory candidate is journaled before any provider deletion. The
worker receives deletion work only through narrow database functions; it never
reads the journal or tenant tables directly.
"""
from __future__ import annotations

from datetime import datetime
import hashlib
import json


_ALLOWED_STATES = {"pending", "registered", "deleting", "deleted", "failed", "dead_letter"}


def _receipt_digest(*, object_key: str, object_version: str, receipt: dict) -> str:
    # Persist a digest of the exact provider response evidence, never the raw
    # response, object key or request ID in application logs.
    payload = {
        "object_key": object_key,
        "object_version": object_version,
        "receipt_version": receipt.get("version_id"),
        "delete_marker": receipt.get("delete_marker") is True,
        "request_id": receipt.get("request_id"),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def reconcile_orphan_versions_once(
    connection,
    storage,
    *,
    older_than: datetime,
    max_items: int = 100,
) -> dict[str, int]:
    if older_than.tzinfo is None:
        raise ValueError("Orphan cutoff must be timezone-aware.")
    if not 1 <= max_items <= 500:
        raise ValueError("Orphan inventory limit must be between 1 and 500.")

    candidates = storage.list_quarantine_object_versions(
        older_than=older_than,
        max_items=max_items,
    )

    registered = 0
    for item in candidates:
        with connection.transaction():
            row = connection.execute(
                """
                SELECT finance_helper_poc.record_quarantine_orphan_candidate(%s, %s, %s)
                """,
                (item["object_key"], item["version_id"], item["last_modified"]),
            ).fetchone()
        if row is None or row[0] not in _ALLOWED_STATES:
            raise RuntimeError("Database orphan journal returned an invalid result.")
        if row[0] == "registered":
            registered += 1

    # The database enforces a 24-hour first-seen grace period, rechecks object
    # registration at claim time, and returns a short-lived fencing token.
    with connection.transaction():
        claimed_rows = connection.execute(
            """
            SELECT journal_id, object_key, object_version, lease_token, lease_expires_at
              FROM finance_helper_poc.claim_quarantine_orphan_deletions(%s, interval '5 minutes')
            """,
            (max_items,),
        ).fetchall()
    if claimed_rows is None:
        raise RuntimeError("Database orphan journal returned an invalid claim result.")

    deleted = 0
    failed = 0
    for journal_id, object_key, object_version, lease_token, _lease_expires_at in claimed_rows:
        try:
            receipt = storage.delete_exact_version(
                object_key=object_key,
                version_id=object_version,
            )
            if not isinstance(receipt, dict) or receipt.get("version_id") != object_version:
                raise RuntimeError("Provider deletion receipt did not match the claimed version.")
            digest = _receipt_digest(
                object_key=object_key,
                object_version=object_version,
                receipt=receipt,
            )
            with connection.transaction():
                completed = connection.execute(
                    """
                    SELECT finance_helper_poc.complete_quarantine_orphan_deletion(%s, %s, %s, %s)
                    """,
                    (journal_id, lease_token, object_version, digest),
                ).fetchone()
            if completed is None or completed[0] is not True:
                raise RuntimeError("Orphan deletion lease or registration state changed before completion.")
            deleted += 1
        except Exception:
            # Use a fixed failure code; provider exception text and object
            # identifiers must not be copied into logs or the journal.
            with connection.transaction():
                failed_row = connection.execute(
                    """
                    SELECT finance_helper_poc.fail_quarantine_orphan_deletion(
                        %s, %s, 'provider_delete_failed', interval '5 minutes'
                    )
                    """,
                    (journal_id, lease_token),
                ).fetchone()
            if failed_row is None or failed_row[0] is not True:
                raise RuntimeError("Orphan deletion failure could not be durably recorded.") from None
            failed += 1

    return {
        "examined": len(candidates),
        "registered": registered,
        "claimed": len(claimed_rows),
        "deleted": deleted,
        "failed": failed,
    }

"""Conservative exact-version orphan cleanup for the quarantine bucket.

Only versions older than a long grace period are considered. Every candidate is
checked against the restricted database reference function before any deletion
starts. Any database lookup failure aborts the complete batch.
"""
from __future__ import annotations

from datetime import datetime, timezone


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

    # Resolve every reference before deleting anything. A DB outage or malformed
    # result therefore cannot cause a partially evaluated batch to be purged.
    orphans: list[dict] = []
    for item in candidates:
        with connection.transaction():
            row = connection.execute(
                """
                SELECT finance_helper_poc.is_registered_source_file_object(%s, %s)
                """,
                (item["object_key"], item["version_id"]),
            ).fetchone()
        if row is None or not isinstance(row[0], bool):
            raise RuntimeError("Database orphan-reference check returned an invalid result.")
        if not row[0]:
            orphans.append(item)

    deleted = 0
    for item in orphans:
        # The adapter deletes only the exact immutable version and verifies the
        # provider receipt. Never log keys, tenant identifiers or provider IDs.
        receipt = storage.delete_exact_version(
            object_key=item["object_key"],
            version_id=item["version_id"],
        )
        if receipt.get("version_id") != item["version_id"]:
            raise RuntimeError("Provider did not confirm exact-version deletion.")
        deleted += 1

    return {"examined": len(candidates), "registered": len(candidates) - len(orphans), "deleted": deleted}

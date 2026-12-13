"""Dedicated quarantine orphan-reconciler service entrypoint."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import os
import signal
import time

import psycopg

from backend.app.db.postgres import PostgresSettings
from backend.app.storage.aws_s3 import S3QuarantineSettings, S3QuarantineStorage
from backend.app.workers.orphan_reconciler import reconcile_orphan_versions_once


logger = logging.getLogger("finance_helper.orphan_reconciler")
_STOP = False


def _bounded_int(name: str, default: int, *, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)).strip())
    except ValueError:
        raise RuntimeError(f"{name} must be an integer.") from None
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} is outside its approved range.")
    return value


def _open_reconciler_database(settings: PostgresSettings):
    connection = psycopg.connect(
        settings.conninfo,
        connect_timeout=5,
        application_name="finance-helper-orphan-reconciler",
        autocommit=False,
    )
    try:
        connection.execute("SET ROLE finance_helper_orphan_reconciler_worker")
        connection.commit()
        row = connection.execute(
            """
            SELECT current_user, rolsuper, rolbypassrls
              FROM pg_roles
             WHERE rolname = current_user
            """
        ).fetchone()
        if row is None or row[0] != "finance_helper_orphan_reconciler_worker" or row[1] or row[2]:
            raise RuntimeError("Database session did not assume the restricted orphan-reconciler role.")
        connection.commit()
        return connection
    except Exception:
        connection.close()
        raise


def _request_stop(_signum, _frame):
    global _STOP
    _STOP = True


def main() -> None:
    global _STOP
    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)
    grace_hours = _bounded_int(
        "FINANCE_HELPER_ORPHAN_GRACE_HOURS", 48, minimum=24, maximum=720
    )
    batch_size = _bounded_int(
        "FINANCE_HELPER_ORPHAN_BATCH_SIZE", 100, minimum=1, maximum=500
    )
    poll_seconds = _bounded_int(
        "FINANCE_HELPER_ORPHAN_POLL_SECONDS", 3600, minimum=60, maximum=86400
    )
    try:
        settings = PostgresSettings.from_env()
        storage = S3QuarantineStorage(S3QuarantineSettings.from_env())
        storage.validate_bucket_security()
        connection = _open_reconciler_database(settings)
    except Exception:
        raise SystemExit(
            "Orphan reconciler startup failed; verify private storage, TLS and restricted database-role configuration."
        ) from None

    logger.info("Quarantine orphan reconciler started.")
    try:
        while not _STOP:
            try:
                cutoff = datetime.now(timezone.utc) - timedelta(hours=grace_hours)
                counts = reconcile_orphan_versions_once(
                    connection,
                    storage,
                    older_than=cutoff,
                    max_items=batch_size,
                )
                logger.info(
                    "Quarantine inventory complete: examined=%s registered=%s claimed=%s deleted=%s failed=%s",
                    counts["examined"],
                    counts["registered"],
                    counts["claimed"],
                    counts["deleted"],
                    counts["failed"],
                )
            except Exception:
                # No object keys, tenant data or provider diagnostics in logs.
                logger.error("Quarantine orphan reconciliation failed; batch aborted.")
            if not _STOP:
                time.sleep(poll_seconds)
    finally:
        connection.close()
        logger.info("Quarantine orphan reconciler stopped.")


if __name__ == "__main__":
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper())
    main()

"""Runnable scanner worker process entrypoint.

Run only in a dedicated private worker deployment. It does not expose an API.
"""
from __future__ import annotations

import logging
import os
import signal
import time

import psycopg

from backend.app.db.postgres import PostgresSettings
from backend.app.storage.aws_s3 import S3QuarantineSettings, S3QuarantineStorage
from backend.app.storage.clamav import ClamAVScanner, ClamAVSettings
from backend.app.workers.file_scan_worker import run_one_scan_job


logger = logging.getLogger("finance_helper.file_scanner")
_STOP = False


def _bounded_seconds(name: str, default: float, *, minimum: float, maximum: float) -> float:
    raw = os.getenv(name, str(default)).strip()
    try:
        value = float(raw)
    except ValueError:
        raise RuntimeError(f"{name} must be a number.") from None
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} is outside its approved range.")
    return value


def _open_worker_database(settings: PostgresSettings):
    connection = psycopg.connect(
        settings.conninfo,
        connect_timeout=5,
        application_name="finance-helper-file-scanner",
        autocommit=False,
    )
    try:
        # The login role must be a dedicated service principal granted membership
        # in the NOLOGIN scanner role. SET ROLE prevents inherited broad grants
        # from the login principal from being used by this worker session.
        connection.execute("SET ROLE finance_helper_scanner_worker")
        connection.commit()
        row = connection.execute(
            """
            SELECT current_user, rolsuper, rolbypassrls
              FROM pg_roles
             WHERE rolname = current_user
            """
        ).fetchone()
        if row is None or row[0] != "finance_helper_scanner_worker" or row[1] or row[2]:
            raise RuntimeError("Database session did not assume the restricted scanner role.")
        connection.commit()
        return connection
    except Exception:
        connection.close()
        raise


def _request_stop(_signum, _frame):
    global _STOP
    _STOP = True


def main() -> None:
    """Validate all dependencies before polling; reconnect to DB on transient loss."""
    global _STOP
    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)

    poll_seconds = _bounded_seconds(
        "FINANCE_HELPER_SCANNER_POLL_SECONDS", 3, minimum=1, maximum=60
    )
    reconnect_seconds = _bounded_seconds(
        "FINANCE_HELPER_SCANNER_RECONNECT_SECONDS", 10, minimum=2, maximum=300
    )

    try:
        database_settings = PostgresSettings.from_env()
        storage = S3QuarantineStorage(S3QuarantineSettings.from_env())
        storage.validate_bucket_security()
        scanner = ClamAVScanner(ClamAVSettings.from_env())
        scanner.health_check()
        connection = _open_worker_database(database_settings)
    except Exception:
        raise SystemExit(
            "Scanner worker startup failed; verify private storage, scanner, TLS and restricted database-role configuration."
        ) from None

    logger.info("Private file scanner worker started with validated dependencies.")
    try:
        while not _STOP:
            try:
                processed = run_one_scan_job(connection, storage, scanner)
                if not processed:
                    time.sleep(poll_seconds)
            except psycopg.OperationalError:
                logger.warning("Scanner worker database connection lost; reconnecting.")
                try:
                    connection.close()
                except Exception:
                    pass
                connection = None
                while not _STOP and connection is None:
                    time.sleep(reconnect_seconds)
                    try:
                        connection = _open_worker_database(database_settings)
                    except Exception:
                        logger.warning("Scanner worker database reconnect failed.")
    finally:
        if connection is not None:
            connection.close()
        logger.info("Private file scanner worker stopped.")


if __name__ == "__main__":
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper())
    main()

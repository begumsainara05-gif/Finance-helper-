"""Separate intake dispatcher for quarantined source-file metadata.

This process has database access only through the NOLOGIN intake-worker role.
It has no S3 credentials and cannot inspect file bytes or submit scan verdicts.
"""
from __future__ import annotations

import logging
import os
import signal
import time

import psycopg

from backend.app.db.postgres import PostgresSettings


logger = logging.getLogger("finance_helper.file_intake_dispatcher")
_STOP = False


def _seconds(name: str, default: float, *, minimum: float, maximum: float) -> float:
    try:
        value = float(os.getenv(name, str(default)).strip())
    except ValueError:
        raise RuntimeError(f"{name} must be a number.") from None
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} is outside its approved range.")
    return value


def _open_intake_database(settings: PostgresSettings):
    connection = psycopg.connect(
        settings.conninfo,
        connect_timeout=5,
        application_name="finance-helper-file-intake-dispatcher",
        autocommit=False,
    )
    try:
        connection.execute("SET ROLE finance_helper_intake_worker")
        connection.commit()
        row = connection.execute(
            """
            SELECT current_user, rolsuper, rolbypassrls
              FROM pg_roles
             WHERE rolname = current_user
            """
        ).fetchone()
        if row is None or row[0] != "finance_helper_intake_worker" or row[1] or row[2]:
            raise RuntimeError("Database session did not assume the restricted intake role.")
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
    poll_seconds = _seconds(
        "FINANCE_HELPER_INTAKE_POLL_SECONDS", 5, minimum=1, maximum=60
    )
    reconnect_seconds = _seconds(
        "FINANCE_HELPER_INTAKE_RECONNECT_SECONDS", 10, minimum=2, maximum=300
    )
    try:
        database_settings = PostgresSettings.from_env()
        connection = _open_intake_database(database_settings)
    except Exception:
        raise SystemExit(
            "Intake dispatcher startup failed; verify TLS database access and restricted intake-role membership."
        ) from None

    logger.info("Private file intake dispatcher started.")
    try:
        while not _STOP:
            try:
                with connection.transaction():
                    cursor = connection.execute(
                        "SELECT finance_helper_poc.enqueue_source_file_scan_jobs(%s)",
                        (500,),
                    )
                    enqueued = cursor.fetchone()[0]
                if enqueued < 500:
                    time.sleep(poll_seconds)
            except psycopg.OperationalError:
                logger.warning("Intake dispatcher database connection lost; reconnecting.")
                try:
                    connection.close()
                except Exception:
                    pass
                connection = None
                while not _STOP and connection is None:
                    time.sleep(reconnect_seconds)
                    try:
                        connection = _open_intake_database(database_settings)
                    except Exception:
                        logger.warning("Intake dispatcher database reconnect failed.")
    finally:
        if connection is not None:
            connection.close()
        logger.info("Private file intake dispatcher stopped.")


if __name__ == "__main__":
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper())
    main()

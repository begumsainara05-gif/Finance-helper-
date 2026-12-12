"""Dedicated post-scan parser/normalization service entrypoint."""
from __future__ import annotations

import logging
import os
import signal
import time

import psycopg

from backend.app.db.postgres import PostgresSettings
from backend.app.storage.aws_s3 import S3QuarantineSettings, S3QuarantineStorage
from backend.app.workers.clean_file_import_worker import run_one_import_job


logger = logging.getLogger("finance_helper.clean_file_import_worker")
_STOP = False


def _bounded_seconds(name: str, default: float, *, minimum: float, maximum: float) -> float:
    try:
        value = float(os.getenv(name, str(default)).strip())
    except ValueError:
        raise RuntimeError(f"{name} must be a number.") from None
    if not minimum <= value <= maximum:
        raise RuntimeError(f"{name} is outside its approved range.")
    return value


def _open_parser_database(settings: PostgresSettings):
    connection = psycopg.connect(
        settings.conninfo,
        connect_timeout=5,
        application_name="finance-helper-clean-file-import-worker",
        autocommit=False,
    )
    try:
        connection.execute("SET ROLE finance_helper_parser_worker")
        connection.commit()
        row = connection.execute(
            """
            SELECT current_user, rolsuper, rolbypassrls
              FROM pg_roles
             WHERE rolname = current_user
            """
        ).fetchone()
        if row is None or row[0] != "finance_helper_parser_worker" or row[1] or row[2]:
            raise RuntimeError("Database session did not assume the restricted parser role.")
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
    poll_seconds = _bounded_seconds(
        "FINANCE_HELPER_IMPORT_PARSER_POLL_SECONDS", 3, minimum=1, maximum=60
    )
    reconnect_seconds = _bounded_seconds(
        "FINANCE_HELPER_IMPORT_PARSER_RECONNECT_SECONDS", 10, minimum=2, maximum=300
    )
    try:
        database_settings = PostgresSettings.from_env()
        storage = S3QuarantineStorage(S3QuarantineSettings.from_env())
        storage.validate_bucket_security()
        connection = _open_parser_database(database_settings)
    except Exception:
        raise SystemExit(
            "Clean-file parser startup failed; verify private storage, TLS and restricted parser-role configuration."
        ) from None

    logger.info("Clean-file import worker started.")
    try:
        while not _STOP:
            try:
                processed = run_one_import_job(connection, storage)
                if not processed:
                    time.sleep(poll_seconds)
            except psycopg.OperationalError:
                logger.warning("Parser worker database connection lost; reconnecting.")
                try:
                    connection.close()
                except Exception:
                    pass
                connection = None
                while not _STOP and connection is None:
                    time.sleep(reconnect_seconds)
                    try:
                        connection = _open_parser_database(database_settings)
                    except Exception:
                        logger.warning("Parser worker database reconnect failed.")
            except Exception:
                # Keep internal/provider details out of logs; an active lease
                # expires safely if a database result transaction did not commit.
                logger.error("Clean-file import job failed unexpectedly; lease retry will recover it.")
                time.sleep(poll_seconds)
    finally:
        if connection is not None:
            connection.close()
        logger.info("Clean-file import worker stopped.")


if __name__ == "__main__":
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper())
    main()

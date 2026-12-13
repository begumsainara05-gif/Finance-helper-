from dataclasses import replace

import pytest

from backend.app.db.postgres import PostgresSettings
from backend.app.workers.run_file_scanner import _bounded_seconds, _open_worker_database


class Cursor:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, role_row):
        self.role_row = role_row
        self.statements = []
        self.commits = 0
        self.closed = False

    def execute(self, query, params=None):
        self.statements.append(query)
        if "FROM pg_roles" in query:
            return Cursor(self.role_row)
        return Cursor()

    def commit(self):
        self.commits += 1

    def close(self):
        self.closed = True


def test_worker_database_session_sets_and_verifies_restricted_role(monkeypatch):
    connection = FakeConnection(("finance_helper_scanner_worker", False, False))
    calls = {}

    def fake_connect(*args, **kwargs):
        calls.update(kwargs)
        return connection

    monkeypatch.setattr("backend.app.workers.run_file_scanner.psycopg.connect", fake_connect)
    settings = PostgresSettings(conninfo="postgresql://synthetic:secret@db.example/poc")
    result = _open_worker_database(settings)
    assert result is connection
    assert any("SET ROLE finance_helper_scanner_worker" in q for q in connection.statements)
    assert calls["application_name"] == "finance-helper-file-scanner"
    assert calls["autocommit"] is False
    assert connection.commits == 2
    assert connection.closed is False


@pytest.mark.parametrize(
    "role_row",
    [
        ("finance_helper_scanner_worker", True, False),
        ("finance_helper_scanner_worker", False, True),
        ("finance_helper_api", False, False),
        None,
    ],
)
def test_worker_database_session_rejects_broad_or_wrong_role(monkeypatch, role_row):
    connection = FakeConnection(role_row)
    monkeypatch.setattr(
        "backend.app.workers.run_file_scanner.psycopg.connect",
        lambda *args, **kwargs: connection,
    )
    settings = PostgresSettings(conninfo="postgresql://synthetic:secret@db.example/poc")
    with pytest.raises(RuntimeError, match="restricted scanner role"):
        _open_worker_database(settings)
    assert connection.closed is True


@pytest.mark.parametrize("value", ["0", "61", "nan", "not-a-number"])
def test_worker_poll_settings_reject_out_of_bounds_values(monkeypatch, value):
    monkeypatch.setenv("FINANCE_HELPER_SCANNER_POLL_SECONDS", value)
    with pytest.raises(RuntimeError):
        _bounded_seconds("FINANCE_HELPER_SCANNER_POLL_SECONDS", 3, minimum=1, maximum=60)

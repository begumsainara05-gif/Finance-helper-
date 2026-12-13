from backend.app.db.postgres import PostgresSettings
from backend.app.workers.run_clean_file_imports import (
    _bounded_seconds,
    _open_parser_database,
)


class Cursor:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, role_row):
        self.role_row = role_row
        self.statements = []
        self.closed = False
        self.commits = 0

    def execute(self, query, params=None):
        self.statements.append(query)
        if "FROM pg_roles" in query:
            return Cursor(self.role_row)
        return Cursor(None)

    def commit(self):
        self.commits += 1

    def close(self):
        self.closed = True


def settings():
    return PostgresSettings(
        conninfo="postgresql://synthetic:secret@db.example/poc?sslmode=verify-full"
    )


def test_parser_worker_assumes_restricted_database_role(monkeypatch):
    connection = FakeConnection(("finance_helper_parser_worker", False, False))
    monkeypatch.setattr(
        "backend.app.workers.run_clean_file_imports.psycopg.connect",
        lambda *args, **kwargs: connection,
    )
    assert _open_parser_database(settings()) is connection
    assert any(
        "SET ROLE finance_helper_parser_worker" in statement
        for statement in connection.statements
    )
    assert connection.commits == 2
    assert connection.closed is False


def test_parser_worker_rejects_superuser_or_bypassrls(monkeypatch):
    connection = FakeConnection(("finance_helper_parser_worker", True, False))
    monkeypatch.setattr(
        "backend.app.workers.run_clean_file_imports.psycopg.connect",
        lambda *args, **kwargs: connection,
    )
    try:
        _open_parser_database(settings())
    except RuntimeError as exc:
        assert "restricted parser role" in str(exc)
    else:
        raise AssertionError("unsafe parser database role was accepted")
    assert connection.closed is True


def test_parser_worker_poll_settings_are_bounded(monkeypatch):
    monkeypatch.setenv("PARSER_POLL", "10")
    assert _bounded_seconds("PARSER_POLL", 3, minimum=1, maximum=60) == 10
    monkeypatch.setenv("PARSER_POLL", "61")
    try:
        _bounded_seconds("PARSER_POLL", 3, minimum=1, maximum=60)
    except RuntimeError:
        pass
    else:
        raise AssertionError("unbounded parser polling interval was accepted")

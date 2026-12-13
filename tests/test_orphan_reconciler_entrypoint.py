from backend.app.db.postgres import PostgresSettings
from backend.app.workers.run_orphan_reconciler import (
    _bounded_int,
    _open_reconciler_database,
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


def test_orphan_reconciler_assumes_its_restricted_database_role(monkeypatch):
    connection = FakeConnection(("finance_helper_orphan_reconciler_worker", False, False))
    monkeypatch.setattr(
        "backend.app.workers.run_orphan_reconciler.psycopg.connect",
        lambda *args, **kwargs: connection,
    )
    assert _open_reconciler_database(settings()) is connection
    assert any(
        "SET ROLE finance_helper_orphan_reconciler_worker" in statement
        for statement in connection.statements
    )
    assert connection.commits == 2
    assert connection.closed is False


def test_orphan_reconciler_rejects_superuser_or_bypassrls(monkeypatch):
    connection = FakeConnection(("finance_helper_orphan_reconciler_worker", False, True))
    monkeypatch.setattr(
        "backend.app.workers.run_orphan_reconciler.psycopg.connect",
        lambda *args, **kwargs: connection,
    )
    try:
        _open_reconciler_database(settings())
    except RuntimeError as exc:
        assert "restricted orphan-reconciler role" in str(exc)
    else:
        raise AssertionError("unsafe orphan-reconciler role was accepted")
    assert connection.closed is True


def test_orphan_reconciler_configuration_is_bounded(monkeypatch):
    monkeypatch.setenv("BATCH", "500")
    assert _bounded_int("BATCH", 100, minimum=1, maximum=500) == 500
    monkeypatch.setenv("BATCH", "501")
    try:
        _bounded_int("BATCH", 100, minimum=1, maximum=500)
    except RuntimeError:
        pass
    else:
        raise AssertionError("oversized orphan-reconciler batch was accepted")

from backend.app.db.postgres import PostgresSettings
from backend.app.workers.run_file_intake_dispatcher import _open_intake_database


class Cursor:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, row):
        self.row = row
        self.statements = []
        self.closed = False
        self.commits = 0

    def execute(self, query, params=None):
        self.statements.append(query)
        if "FROM pg_roles" in query:
            return Cursor(self.row)
        return Cursor((0,))

    def commit(self):
        self.commits += 1

    def close(self):
        self.closed = True


def test_intake_dispatcher_assumes_restricted_non_bypass_role(monkeypatch):
    connection = FakeConnection(("finance_helper_intake_worker", False, False))
    monkeypatch.setattr(
        "backend.app.workers.run_file_intake_dispatcher.psycopg.connect",
        lambda *args, **kwargs: connection,
    )
    settings = PostgresSettings(conninfo="postgresql://synthetic:secret@db.example/poc")
    assert _open_intake_database(settings) is connection
    assert any("SET ROLE finance_helper_intake_worker" in q for q in connection.statements)
    assert connection.commits == 2
    assert connection.closed is False


def test_intake_dispatcher_rejects_superuser_or_wrong_role(monkeypatch):
    connection = FakeConnection(("finance_helper_intake_worker", True, False))
    monkeypatch.setattr(
        "backend.app.workers.run_file_intake_dispatcher.psycopg.connect",
        lambda *args, **kwargs: connection,
    )
    settings = PostgresSettings(conninfo="postgresql://synthetic:secret@db.example/poc")
    try:
        _open_intake_database(settings)
    except RuntimeError as exc:
        assert "restricted intake role" in str(exc)
    else:
        raise AssertionError("unsafe intake database role was accepted")
    assert connection.closed is True

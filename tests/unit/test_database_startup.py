"""The API and controller must tolerate PostgreSQL starting a little later than they do."""

import pytest
from sqlalchemy.exc import OperationalError

from app.database import session as db_session


class _FlakyEngine:
    """Refuses the first ``failures`` connection attempts, then behaves like a working engine."""

    def __init__(self, failures: int):
        self.failures = failures
        self.calls = 0

    def connect(self):
        self.calls += 1
        if self.calls <= self.failures:
            raise OperationalError("connect", {}, Exception("connection refused"))
        return _Connection()


class _Connection:
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


def test_waits_and_succeeds_when_the_database_comes_up_late(monkeypatch, caplog):
    flaky = _FlakyEngine(failures=3)
    sleeps: list[float] = []
    monkeypatch.setattr(db_session, "engine", flaky)
    monkeypatch.setattr(db_session.time, "sleep", sleeps.append)
    with caplog.at_level("WARNING", logger="flowpilot.database"):
        db_session.wait_for_database(attempts=10, delay=0.5)
    assert flaky.calls == 4  # 3 refusals + 1 success
    assert sleeps == [0.5, 0.5, 0.5]
    assert "Database not reachable yet" in caplog.text


def test_raises_the_original_error_when_the_database_never_comes_up(monkeypatch):
    flaky = _FlakyEngine(failures=100)
    monkeypatch.setattr(db_session, "engine", flaky)
    monkeypatch.setattr(db_session.time, "sleep", lambda _seconds: None)
    with pytest.raises(OperationalError):
        db_session.wait_for_database(attempts=3, delay=0)
    assert flaky.calls == 3


def test_a_working_database_is_not_delayed(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(db_session.time, "sleep", sleeps.append)
    db_session.wait_for_database()  # the test suite's in-memory SQLite
    assert sleeps == []

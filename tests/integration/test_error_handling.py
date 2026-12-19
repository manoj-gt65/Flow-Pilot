"""Error handling: friendly JSON errors for the API, and a worker loop that survives hiccups."""

import logging
import threading

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.database.session import get_session
from app.main import app
from app.workers.runtime import run_worker
from app.workflows.dag import DAGError


class _BrokenSession:
    """Stands in for a database session whose every query fails."""

    def __init__(self, error: Exception):
        self._error = error

    def get(self, *_args, **_kwargs):
        raise self._error


def _call_with_broken_database(error: Exception):
    def broken_session():
        yield _BrokenSession(error)

    app.dependency_overrides[get_session] = broken_session
    try:
        return TestClient(app).get("/api/v1/tasks/any-task-id")
    finally:
        app.dependency_overrides.clear()


def test_database_outage_returns_503_json_without_leaking_internals():
    response = _call_with_broken_database(
        OperationalError("SELECT secret_table", {}, Exception("password=hunter2"))
    )
    assert response.status_code == 503
    assert "temporarily unavailable" in response.json()["detail"]
    assert "hunter2" not in response.text and "secret_table" not in response.text


def test_other_database_errors_return_generic_500_json():
    response = _call_with_broken_database(SQLAlchemyError("constraint blew up: internal detail"))
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal database error."}


def test_invalid_workflow_graph_is_a_422_and_nothing_is_saved(monkeypatch):
    def reject(_nodes, _edges):
        raise DAGError("Workflow dependencies contain a cycle")

    monkeypatch.setattr("app.workflows.dag.validate_dag", reject)
    client = TestClient(app)
    response = client.post(
        "/api/v1/batches", json={"name": "cyclic", "candidates": [{"name": "c1"}]}
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "Workflow dependencies contain a cycle"
    assert client.get("/api/v1/batches").json()["total"] == 0


def test_worker_loop_survives_a_transient_error_and_keeps_running(monkeypatch, caplog):
    calls = {"count": 0}
    stop = threading.Event()

    def flaky_dispatch(_session):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("database is locked")
        stop.set()  # second pass succeeds -> ask the worker to shut down cleanly
        return 0

    monkeypatch.setattr("app.workers.runtime.dispatch", flaky_dispatch)
    with caplog.at_level(logging.ERROR, logger="flowpilot.worker"):
        run_worker("resilient-worker", stop, poll_seconds=0.01, error_backoff_seconds=0.01)
    assert calls["count"] == 2  # it did not die after the first failure
    assert "loop iteration failed" in caplog.text

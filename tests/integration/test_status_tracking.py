"""Batch status, progress and per-task timeline, driven through the real scheduler/worker code."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _submit(count=1, **extra):
    body = {
        "name": "status-test",
        "scheduler": "cars",
        "synthetic_duration_seconds": 0,
        "candidates": [
            {"name": f"c{i}", "parameters": {"resistance": 100 + i}} for i in range(count)
        ],
    }
    body.update(extra)
    response = client.post("/api/v1/batches", json=body)
    assert response.status_code == 201
    return response.json()


def test_new_batch_is_queued_with_zero_progress():
    created = _submit()
    assert created["status"] == "QUEUED"
    assert created["progress_percent"] == 0.0
    status = client.get(f"/api/v1/batches/{created['id']}/status").json()
    assert status["status"] == "QUEUED"
    assert status["total_tasks"] == 5 and status["completed_tasks"] == 0


def test_status_moves_from_running_to_succeeded(run_batch):
    batch_id = _submit()["id"]
    run_batch(batch_id, limit=1)  # only the "screen" stage
    midway = client.get(f"/api/v1/batches/{batch_id}/status").json()
    assert midway["status"] == "RUNNING"
    assert midway["completed_tasks"] == 1 and midway["progress_percent"] == 20.0

    run_batch(batch_id)
    done = client.get(f"/api/v1/batches/{batch_id}/status").json()
    assert done["status"] == "SUCCEEDED" and done["progress_percent"] == 100.0
    assert done["failed_tasks"] == []
    assert done["candidate_counts"] == {"SUCCEEDED": 1}
    # the full batch view carries the same derived fields
    assert client.get(f"/api/v1/batches/{batch_id}").json()["status"] == "SUCCEEDED"


def test_permanent_failure_is_reported_with_the_error(run_batch):
    batch_id = _submit(fail_first_attempts=3)["id"]  # 3 failures = max_task_attempts
    run_batch(batch_id)
    status = client.get(f"/api/v1/batches/{batch_id}/status").json()
    assert status["status"] == "FAILED"
    assert status["candidate_counts"] == {"FAILED": 1}
    assert [task["kind"] for task in status["failed_tasks"]] == ["screen"]
    assert "Injected transient failure" in status["failed_tasks"][0]["error"]
    # downstream stages are cancelled, not left hanging
    assert status["status_counts"]["cancelled"] == 4


def test_pruned_candidate_makes_the_batch_partial(run_batch):
    batch_id = _submit(pruning_enabled=True, pruning_threshold=1.0)["id"]
    run_batch(batch_id)
    status = client.get(f"/api/v1/batches/{batch_id}/status").json()
    assert status["status"] == "PARTIAL"
    assert status["candidate_counts"] == {"PRUNED": 1}


def test_unknown_batch_status_is_404():
    assert client.get("/api/v1/batches/does-not-exist/status").status_code == 404


def test_task_timeline_shows_retries_decisions_and_events(run_batch):
    batch_id = _submit(fail_first_attempts=1)["id"]  # first attempt fails, second succeeds
    run_batch(batch_id)
    screen = next(
        task
        for task in client.get(f"/api/v1/batches/{batch_id}").json()["candidates"][0]["tasks"]
        if task["kind"] == "screen"
    )
    timeline = client.get(f"/api/v1/tasks/{screen['id']}/timeline").json()
    assert timeline["state"] == "SUCCEEDED"
    assert [(a["attempt"], a["outcome"]) for a in timeline["attempts"]] == [
        (1, "FAILED"),
        (2, "SUCCEEDED"),
    ]
    assert "Injected transient failure" in timeline["attempts"][0]["error"]
    assert len(timeline["decisions"]) == 2  # scheduled once per attempt
    assert all(decision["reason"] for decision in timeline["decisions"])
    event_types = [event["event_type"] for event in timeline["events"]]
    assert event_types == ["task.retrying", "task.succeeded"]


def test_unknown_task_timeline_is_404():
    assert client.get("/api/v1/tasks/nope/timeline").status_code == 404

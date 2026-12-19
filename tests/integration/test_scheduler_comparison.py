"""The comparison endpoint, fed by batches that really ran through scheduler + worker code."""

from fastapi.testclient import TestClient

from app.main import app
from app.scheduler.strategies import SUPPORTED_STRATEGIES

client = TestClient(app)


def _submit(strategy, *, comparison_group=None, candidates=2):
    parameters = {"comparison_group": comparison_group} if comparison_group else {}
    body = {
        "name": f"compare-{strategy}",
        "scheduler": strategy,
        "synthetic_duration_seconds": 0,
        "candidates": [
            {"name": f"c{i}", "parameters": {**parameters, "resistance_ohm": 1000 + 250 * i}}
            for i in range(candidates)
        ],
    }
    response = client.post("/api/v1/batches", json=body)
    assert response.status_code == 201
    return response.json()["id"]


def test_comparison_is_empty_before_anything_has_run():
    body = client.get("/api/v1/scheduler/comparison").json()
    assert body["strategies"] == []
    assert "actually ran" in body["note"]


def test_one_batch_per_strategy_gives_one_row_per_strategy(run_batch):
    # A different comparison_group per strategy keeps the artifact cache from answering one
    # strategy's tasks with another strategy's results (which would make the runs unequal).
    for strategy in SUPPORTED_STRATEGIES:
        run_batch(_submit(strategy, comparison_group=strategy))

    rows = client.get("/api/v1/scheduler/comparison").json()["strategies"]
    assert [row["scheduler"] for row in rows] == list(SUPPORTED_STRATEGIES)
    for row in rows:
        assert row["batches"] == 1 and row["finished_batches"] == 1
        assert row["tasks"] == 10 and row["succeeded_tasks"] == 10  # 2 candidates x 5 stages
        assert row["cache_hit_tasks"] == 0
        assert row["failed_tasks"] == 0 and row["cancelled_tasks"] == 0
        assert row["mean_batch_seconds"] is not None and row["mean_batch_seconds"] >= 0
        assert row["mean_queue_wait_seconds"] is not None


def test_identical_workloads_are_answered_from_cache_which_is_why_the_demo_varies_them(run_batch):
    run_batch(_submit("fifo"))
    run_batch(_submit("cars"))  # exactly the same candidates and parameters
    strategies = client.get("/api/v1/scheduler/comparison").json()["strategies"]
    rows = {row["scheduler"]: row for row in strategies}
    assert rows["fifo"]["cache_hit_tasks"] == 0
    assert rows["cars"]["cache_hit_tasks"] > 0  # reused results: this run did less real work

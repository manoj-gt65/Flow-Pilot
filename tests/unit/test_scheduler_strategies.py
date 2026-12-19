"""Tests for FlowPilot's scheduling-decision visibility and the least_loaded strategy."""

import logging

import pytest

from app.models import Batch, Candidate, SchedulingDecision, Task, TaskState, Worker
from app.scheduler.engine import dispatch
from app.scheduler.strategies import SUPPORTED_STRATEGIES, is_supported


def _make_task(db, scheduler: str, *, cpu: float = 0.25, state: str = TaskState.PENDING.value):
    batch = Batch(name=f"batch-{scheduler}", scheduler=scheduler)
    db.add(batch)
    db.flush()
    candidate = Candidate(batch_id=batch.id, name="candidate")
    db.add(candidate)
    db.flush()
    task = Task(
        batch_id=batch.id,
        candidate_id=candidate.id,
        kind="screen",
        adapter="synthetic",
        cpu=cpu,
        memory_mb=256,
        required_tools=["synthetic"],
        state=state,
    )
    db.add(task)
    db.flush()
    return batch, candidate, task


def _two_workers_one_busy(db, scheduler: str):
    """worker 'a' has 3 of its 4 CPUs reserved; worker 'b' is completely idle."""
    batch, candidate, task = _make_task(db, scheduler)
    db.add_all(
        [
            Worker(id="a", cpu_capacity=4, memory_mb=8192, max_concurrency=2, tools=["synthetic"]),
            Worker(id="b", cpu_capacity=4, memory_mb=8192, max_concurrency=2, tools=["synthetic"]),
        ]
    )
    db.flush()
    db.add(
        Task(
            batch_id=batch.id,
            candidate_id=candidate.id,
            kind="circuit",
            adapter="synthetic",
            cpu=3,
            memory_mb=256,
            state=TaskState.RUNNING.value,
            worker_id="a",
        )
    )
    db.commit()
    return task


def test_supported_strategies_include_the_new_least_loaded_option():
    assert set(SUPPORTED_STRATEGIES) == {"cars", "fifo", "round_robin", "least_loaded"}
    assert is_supported("least_loaded")
    assert not is_supported("random")


def test_least_loaded_picks_idle_worker_while_cars_packs_onto_busy_one(db):
    """Same cluster, two strategies: CARS best-fits (busy worker), Least Loaded spreads out."""
    task = _two_workers_one_busy(db, "least_loaded")
    assert dispatch(db) == 1
    db.refresh(task)
    assert task.worker_id == "b"
    decision = db.query(SchedulingDecision).filter_by(task_id=task.id).one()
    assert decision.strategy == "least_loaded"
    assert "Least Loaded selected b" in decision.reason
    assert "a" in decision.rejected and "versus" in decision.rejected["a"]


def test_cars_on_the_same_cluster_prefers_the_tighter_fit(db):
    task = _two_workers_one_busy(db, "cars")
    assert dispatch(db) == 1
    db.refresh(task)
    assert task.worker_id == "a"


def test_cars_decision_records_score_breakdown_and_runner_up_reason(db):
    task = _two_workers_one_busy(db, "cars")
    dispatch(db)
    decision = db.query(SchedulingDecision).filter_by(task_id=task.id).one()
    assert decision.score is not None
    for term in ("cpu_fit", "memory_fit", "tool_affinity", "free_slots", "failures"):
        assert term in decision.reason
    assert "lower than" in decision.rejected["b"]


@pytest.mark.parametrize("strategy", ["fifo", "round_robin", "least_loaded"])
def test_non_cars_strategies_never_blame_a_cars_score(db, strategy):
    """Regression: the original code said 'lower CARS score' even for FIFO / Round Robin."""
    task = _two_workers_one_busy(db, strategy)
    dispatch(db)
    decision = db.query(SchedulingDecision).filter_by(task_id=task.id).one()
    assert decision.rejected
    assert all("CARS" not in text for text in decision.rejected.values())
    assert "CARS" not in decision.reason


def test_unknown_batch_scheduler_falls_back_to_cars_and_logs_a_warning(db, caplog):
    task = _two_workers_one_busy(db, "no_such_strategy")
    with caplog.at_level(logging.WARNING, logger="flowpilot.scheduler"):
        assert dispatch(db) == 1
    decision = db.query(SchedulingDecision).filter_by(task_id=task.id).one()
    assert decision.strategy == "cars"
    assert "Unknown scheduler 'no_such_strategy'" in caplog.text


def test_least_loaded_explains_a_tie_instead_of_comparing_equal_numbers(db):
    batch, candidate, task = _make_task(db, "least_loaded")
    db.add_all(
        [
            Worker(id="a", cpu_capacity=4, memory_mb=8192, max_concurrency=1, tools=["synthetic"]),
            Worker(id="b", cpu_capacity=4, memory_mb=8192, max_concurrency=1, tools=["synthetic"]),
        ]
    )
    db.commit()
    dispatch(db)
    decision = db.query(SchedulingDecision).filter_by(task_id=task.id).one()
    assert decision.worker_id == "a"  # tie -> lowest worker id
    assert "tie-break" in decision.rejected["b"]

from datetime import UTC, datetime, timedelta

from app.scheduler.comparison import TaskRow, compare_strategies

T0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def at(seconds: float, aware: bool = True) -> datetime:
    moment = T0 + timedelta(seconds=seconds)
    return moment if aware else moment.replace(tzinfo=None)


def row(
    batch, scheduler, state, created, started=None, completed=None, cache_hit=False, aware=True
):
    return TaskRow(
        batch_id=batch,
        scheduler=scheduler,
        state=state,
        created_at=at(created, aware),
        started_at=None if started is None else at(started, aware),
        completed_at=None if completed is None else at(completed, aware),
        cache_hit=cache_hit,
    )


def test_hand_calculated_statistics_for_one_strategy():
    rows = [
        # batch b1 (finished): waits 1s and 3s, executions 2s and 1s, whole batch took 4s
        row("b1", "fifo", "SUCCEEDED", 0, 1, 3),
        row("b1", "fifo", "SUCCEEDED", 0, 3, 4),
        # batch b2 (NOT finished): one task done (wait 2, run 1), one still running (wait 3)
        row("b2", "fifo", "SUCCEEDED", 10, 12, 13),
        row("b2", "fifo", "RUNNING", 10, 13, None),
    ]
    (fifo,) = compare_strategies(rows)
    assert fifo.scheduler == "fifo"
    assert (fifo.batches, fifo.finished_batches, fifo.tasks) == (2, 1, 4)
    assert fifo.succeeded_tasks == 3
    assert fifo.mean_queue_wait_seconds == 2.25  # (1 + 3 + 2 + 3) / 4
    assert fifo.mean_execution_seconds == 1.333333  # (2 + 1 + 1) / 3
    assert fifo.mean_batch_seconds == 4.0  # only the finished batch counts


def test_naive_datetimes_cache_hits_and_ordering():
    """SQLite returns naive datetimes; cache-hit tasks never ran so they have no start time."""
    rows = [
        row("c1", "cars", "SUCCEEDED", 0, 2, 5, aware=False),
        row("c1", "cars", "SUCCEEDED", 0, None, 1, cache_hit=True, aware=False),
        row("f1", "fifo", "SUCCEEDED", 0, 1, 2, aware=False),
    ]
    result = compare_strategies(rows)
    assert [item.scheduler for item in result] == ["cars", "fifo"]  # canonical strategy order
    cars = result[0]
    assert cars.cache_hit_tasks == 1
    assert cars.mean_queue_wait_seconds == 2.0  # the cache hit is excluded
    assert cars.mean_execution_seconds == 3.0
    assert cars.mean_batch_seconds == 5.0


def test_failed_and_cancelled_tasks_are_counted_and_unknown_strategies_listed_last():
    rows = [
        row("b1", "legacy", "FAILED", 0, 1, 2),
        row("b1", "legacy", "CANCELLED", 0),
        row("b2", "least_loaded", "SUCCEEDED", 0, 1, 2),
    ]
    result = compare_strategies(rows)
    assert [item.scheduler for item in result] == ["least_loaded", "legacy"]
    legacy = result[1]
    assert (legacy.failed_tasks, legacy.cancelled_tasks, legacy.finished_batches) == (1, 1, 1)


def test_no_rows_means_no_statistics_and_missing_data_is_none_not_zero():
    assert compare_strategies([]) == []
    (only,) = compare_strategies([row("b", "cars", "PENDING", 0)])
    assert only.mean_queue_wait_seconds is None
    assert only.mean_execution_seconds is None
    assert only.mean_batch_seconds is None

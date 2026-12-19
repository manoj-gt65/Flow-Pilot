"""Compare scheduling strategies using batches that really ran on this FlowPilot instance.

Nothing here is simulated or estimated: every figure is calculated from the timestamps the
scheduler and workers stored in the database. The calculation is a pure function over plain
rows (``TaskRow``) so it can be unit-tested with hand-made data.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.models import TaskState
from app.scheduler.strategies import SUPPORTED_STRATEGIES

_TERMINAL = {TaskState.SUCCEEDED.value, TaskState.FAILED.value, TaskState.CANCELLED.value}


@dataclass(frozen=True)
class TaskRow:
    """The few columns of a task that the comparison needs."""

    batch_id: str
    scheduler: str
    state: str
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    cache_hit: bool = False


@dataclass(frozen=True)
class StrategyStats:
    scheduler: str
    batches: int
    finished_batches: int  # batches where every task reached a terminal state
    tasks: int
    succeeded_tasks: int
    failed_tasks: int
    cancelled_tasks: int
    cache_hit_tasks: int  # tasks answered from the artifact cache (they never ran)
    mean_queue_wait_seconds: float | None  # created -> started, for tasks that actually ran
    mean_execution_seconds: float | None  # started -> completed, for tasks that actually ran
    mean_batch_seconds: float | None  # batch submitted -> last task completed (finished batches)


def _aware(moment: datetime) -> datetime:
    """SQLite hands back naive datetimes; treat them as UTC so they can be subtracted."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 6) if values else None


def compare_strategies(rows: Iterable[TaskRow]) -> list[StrategyStats]:
    by_scheduler: dict[str, dict[str, list[TaskRow]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        by_scheduler[row.scheduler][row.batch_id].append(row)

    known = [name for name in SUPPORTED_STRATEGIES if name in by_scheduler]
    other = sorted(name for name in by_scheduler if name not in SUPPORTED_STRATEGIES)

    results: list[StrategyStats] = []
    for scheduler in known + other:
        batches = by_scheduler[scheduler]
        tasks = [task for batch_tasks in batches.values() for task in batch_tasks]
        queue_waits = [
            (_aware(task.started_at) - _aware(task.created_at)).total_seconds()
            for task in tasks
            if task.started_at
        ]
        executions = [
            (_aware(task.completed_at) - _aware(task.started_at)).total_seconds()
            for task in tasks
            if task.started_at and task.completed_at
        ]
        batch_durations: list[float] = []
        finished = 0
        for batch_tasks in batches.values():
            if all(task.state in _TERMINAL for task in batch_tasks):
                finished += 1
                completions = [_aware(t.completed_at) for t in batch_tasks if t.completed_at]
                if completions:
                    submitted = min(_aware(task.created_at) for task in batch_tasks)
                    batch_durations.append((max(completions) - submitted).total_seconds())
        results.append(
            StrategyStats(
                scheduler=scheduler,
                batches=len(batches),
                finished_batches=finished,
                tasks=len(tasks),
                succeeded_tasks=sum(t.state == TaskState.SUCCEEDED.value for t in tasks),
                failed_tasks=sum(t.state == TaskState.FAILED.value for t in tasks),
                cancelled_tasks=sum(t.state == TaskState.CANCELLED.value for t in tasks),
                cache_hit_tasks=sum(t.cache_hit for t in tasks),
                mean_queue_wait_seconds=_mean(queue_waits),
                mean_execution_seconds=_mean(executions),
                mean_batch_seconds=_mean(batch_durations),
            )
        )
    return results

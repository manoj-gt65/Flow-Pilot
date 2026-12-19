"""Derive an overall batch status and progress figure from the states of its tasks.

The database only stores the state of each *task*. This module answers the question a user
actually asks: "is my batch done, and did it work?". It is a pure function (no database access),
so it is easy to test.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.models import TaskState

TERMINAL_STATES = frozenset(
    {TaskState.SUCCEEDED.value, TaskState.FAILED.value, TaskState.CANCELLED.value}
)
IN_FLIGHT_STATES = frozenset(
    {TaskState.SCHEDULED.value, TaskState.RUNNING.value, TaskState.RETRYING.value}
)

# Batch-level statuses
QUEUED = "QUEUED"  # nothing has been picked up yet
RUNNING = "RUNNING"  # work has started and some tasks are still unfinished
SUCCEEDED = "SUCCEEDED"  # every task succeeded
FAILED = "FAILED"  # finished, and at least one task failed
PARTIAL = "PARTIAL"  # finished with no failures, but some tasks were cancelled (e.g. pruning)
CANCELLED = "CANCELLED"  # every task was cancelled
EMPTY = "EMPTY"  # the batch has no tasks


@dataclass(frozen=True)
class BatchProgress:
    status: str
    progress_percent: float
    total_tasks: int
    completed_tasks: int  # tasks in a terminal state (succeeded, failed or cancelled)


def summarize_batch(task_states: Iterable[str]) -> BatchProgress:
    states = [state.upper() for state in task_states]
    total = len(states)
    if total == 0:
        return BatchProgress(EMPTY, 0.0, 0, 0)

    terminal = sum(state in TERMINAL_STATES for state in states)
    in_flight = sum(state in IN_FLIGHT_STATES for state in states)
    progress = round(100 * terminal / total, 1)

    if terminal == total:
        if TaskState.FAILED.value in states:
            status = FAILED
        elif all(state == TaskState.CANCELLED.value for state in states):
            status = CANCELLED
        elif TaskState.CANCELLED.value in states:
            status = PARTIAL
        else:
            status = SUCCEEDED
    elif in_flight or terminal:
        status = RUNNING
    else:
        status = QUEUED
    return BatchProgress(status, progress, total, terminal)

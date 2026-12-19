"""Response models for the endpoints FlowPilot added.

Using ``response_model`` makes FastAPI check every response against these shapes and show
them in the interactive docs at /docs. The original endpoints still return plain dicts.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class FailedTaskInfo(BaseModel):
    task_id: str
    candidate_id: str
    kind: str
    attempt: int
    error: str | None


class BatchStatusResponse(BaseModel):
    id: str
    name: str
    scheduler: str
    status: str
    progress_percent: float
    total_tasks: int
    completed_tasks: int
    status_counts: dict[str, int]
    candidate_counts: dict[str, int]
    failed_tasks: list[FailedTaskInfo]


class AttemptInfo(BaseModel):
    attempt: int
    worker_id: str
    outcome: str
    started_at: datetime
    completed_at: datetime | None
    error: str | None


class DecisionInfo(BaseModel):
    id: int
    task_id: str
    worker_id: str | None
    strategy: str
    score: float | None
    reason: str
    rejected: dict[str, str]
    created_at: datetime


class EventInfo(BaseModel):
    id: int
    event_type: str
    worker_id: str | None
    details: dict[str, Any]
    created_at: datetime


class TaskTimelineResponse(BaseModel):
    task_id: str
    batch_id: str
    kind: str
    state: str
    attempt: int
    worker_id: str | None
    error: str | None
    attempts: list[AttemptInfo]
    decisions: list[DecisionInfo]
    events: list[EventInfo]


class StrategyStatsInfo(BaseModel):
    scheduler: str
    batches: int
    finished_batches: int
    tasks: int
    succeeded_tasks: int
    failed_tasks: int
    cancelled_tasks: int
    cache_hit_tasks: int
    mean_queue_wait_seconds: float | None
    mean_execution_seconds: float | None
    mean_batch_seconds: float | None


class SchedulerComparisonResponse(BaseModel):
    strategies: list[StrategyStatsInfo]
    note: str

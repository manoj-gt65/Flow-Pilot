import logging
from dataclasses import dataclass, field
from datetime import UTC, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.artifacts.store import ArtifactStore, input_fingerprint
from app.core.config import get_settings
from app.licensing.manager import acquire, available, release
from app.models import (
    Batch,
    ExecutionAttempt,
    LicenseLease,
    SchedulingDecision,
    SystemEvent,
    Task,
    TaskDependency,
    TaskState,
    Worker,
    utcnow,
)
from app.scheduler.strategies import (
    DEFAULT_STRATEGY,
    FIFO,
    LEAST_LOADED,
    ROUND_ROBIN,
    SUPPORTED_STRATEGIES,
)

logger = logging.getLogger("flowpilot.scheduler")

ACTIVE_STATES = (TaskState.SCHEDULED.value, TaskState.RUNNING.value)
TERMINAL_STATES = (TaskState.SUCCEEDED.value, TaskState.FAILED.value, TaskState.CANCELLED.value)


def _elapsed_seconds(started_at, ended_at) -> float:
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=UTC)
    return max((ended_at - started_at).total_seconds(), 0)


def refresh_ready(session: Session) -> None:
    now = utcnow()
    tasks = session.scalars(
        select(Task).where(Task.state.in_([TaskState.PENDING.value, TaskState.RETRYING.value]))
    ).all()
    for task in tasks:
        available_at = task.available_at
        if available_at.tzinfo is None:
            available_at = available_at.replace(tzinfo=UTC)
        if task.state == TaskState.RETRYING.value and available_at > now:
            continue
        dependencies = session.scalars(
            select(TaskDependency).where(TaskDependency.task_id == task.id)
        ).all()
        if not dependencies:
            task.state = TaskState.READY.value
            continue
        dependencies_succeeded = True
        states = []
        for edge in dependencies:
            dependency = session.get(Task, edge.depends_on_id)
            if dependency is None:
                dependencies_succeeded = False
                continue
            states.append(dependency.state)
        if any(state in (TaskState.FAILED.value, TaskState.CANCELLED.value) for state in states):
            task.state = TaskState.CANCELLED.value
            task.error = "A prerequisite task did not succeed"
        elif dependencies_succeeded and all(state == TaskState.SUCCEEDED.value for state in states):
            task.state = TaskState.READY.value


def _worker_capacity(session: Session, worker: Worker) -> tuple[float, int, int]:
    active = session.scalars(
        select(Task).where(Task.worker_id == worker.id, Task.state.in_(ACTIVE_STATES))
    ).all()
    return (
        worker.cpu_capacity - sum(task.cpu for task in active),
        worker.memory_mb - sum(task.memory_mb for task in active),
        worker.max_concurrency - len(active),
    )


def _candidate_workers(
    session: Session, task: Task, workers: list[Worker]
) -> tuple[list[tuple[Worker, float, int, int]], dict[str, str]]:
    eligible: list[tuple[Worker, float, int, int]] = []
    rejected: dict[str, str] = {}
    for worker in workers:
        if not worker.healthy:
            rejected[worker.id] = "worker is unhealthy"
            continue
        cpu, memory, slots = _worker_capacity(session, worker)
        if slots <= 0:
            rejected[worker.id] = "worker concurrency is fully reserved"
        elif cpu < task.cpu:
            rejected[worker.id] = f"insufficient CPU ({cpu:g} available, {task.cpu:g} required)"
        elif memory < task.memory_mb:
            rejected[worker.id] = f"insufficient memory ({memory} MB available)"
        elif any(tool not in worker.tools for tool in task.required_tools):
            rejected[worker.id] = "worker lacks required tools"
        else:
            eligible.append((worker, cpu, memory, slots))
    return eligible, rejected


@dataclass
class Placement:
    """The outcome of choosing a worker, with the evidence needed to explain the choice."""

    worker: Worker
    score: float
    reason: str
    # worker_id -> why this eligible worker was NOT chosen
    not_chosen: dict[str, str] = field(default_factory=dict)


def _failed_attempts(session: Session, worker_id: str) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(ExecutionAttempt)
            .where(ExecutionAttempt.worker_id == worker_id, ExecutionAttempt.outcome == "FAILED")
        )
        or 0
    )


def _select_worker(
    session: Session,
    strategy: str,
    task: Task,
    eligible: list[tuple[Worker, float, int, int]],
) -> Placement:
    ordered = sorted(eligible, key=lambda row: row[0].id)

    if strategy == ROUND_ROBIN:
        position = (
            session.scalar(select(func.count()).select_from(SchedulingDecision)) or 0
        ) % len(ordered)
        worker = ordered[position][0]
        return Placement(
            worker,
            0.0,
            f"Round Robin selected {worker.id} (rotation slot {position + 1} of {len(ordered)})",
            {
                row[0].id: f"not this turn in the Round Robin rotation ({worker.id} was next)"
                for row in ordered
                if row[0].id != worker.id
            },
        )

    if strategy == FIFO:
        worker = ordered[0][0]
        return Placement(
            worker,
            0.0,
            f"FIFO selected the oldest ready task and the first eligible worker ({worker.id})",
            {
                row[0].id: f"FIFO always takes the first eligible worker ({worker.id})"
                for row in ordered[1:]
            },
        )

    if strategy == LEAST_LOADED:
        # Spread work out: pick the worker with the largest fraction of CPU still free.
        # Ties are broken by free memory fraction, then by worker id.
        def free_fractions(row: tuple[Worker, float, int, int]) -> tuple[float, float]:
            candidate, cpu, memory, _slots = row
            return (
                cpu / max(candidate.cpu_capacity, 0.01),
                memory / max(candidate.memory_mb, 1),
            )

        ranked_rows = sorted(
            eligible, key=lambda row: (-free_fractions(row)[0], -free_fractions(row)[1], row[0].id)
        )
        best_row = ranked_rows[0]
        best_cpu_free = free_fractions(best_row)[0]
        winner = best_row[0]
        return Placement(
            winner,
            round(best_cpu_free, 6),
            f"Least Loaded selected {winner.id}: {best_cpu_free:.0%} of its CPU is still free "
            "(highest among eligible workers)",
            {
                row[0].id: (
                    f"same free CPU ({best_cpu_free:.0%}) as {winner.id}; "
                    "lost the tie-break on free memory, then worker ID"
                    if free_fractions(row)[0] == best_cpu_free
                    else f"only {free_fractions(row)[0]:.0%} of CPU free "
                    f"versus {best_cpu_free:.0%} on {winner.id}"
                )
                for row in ranked_rows[1:]
            },
        )

    # CARS (default): best-fit score that rewards tight resource fit, tool affinity,
    # spare concurrency, and penalises workers with recorded failures.
    def cars_terms(row: tuple[Worker, float, int, int]) -> dict[str, float]:
        candidate, cpu, memory, slots = row
        return {
            "cpu_fit": 1 - max(cpu - task.cpu, 0) / max(candidate.cpu_capacity, 0.01),
            "memory_fit": 1 - max(memory - task.memory_mb, 0) / max(candidate.memory_mb, 1),
            "tool_affinity": sum(tool in candidate.tools for tool in task.required_tools),
            "free_slots": slots,
            "failures": _failed_attempts(session, candidate.id),
        }

    def cars_score(terms: dict[str, float]) -> float:
        return (
            2.0 * terms["cpu_fit"]
            + terms["memory_fit"]
            + 0.25 * terms["tool_affinity"]
            + 0.2 * (1 / terms["free_slots"])
            - 0.1 * terms["failures"]
        )

    scored = [(cars_terms(row), row[0]) for row in eligible]  # one failure lookup per worker
    ranked = [(cars_score(terms), terms, candidate) for terms, candidate in scored]
    best_score, best_terms, winner = max(ranked, key=lambda item: (item[0], item[2].id))
    reason = (
        f"CARS selected {winner.id} with score {best_score:.3f} = "
        f"2.0 x cpu_fit {best_terms['cpu_fit']:.3f} + memory_fit {best_terms['memory_fit']:.3f} "
        f"+ 0.25 x tool_affinity {best_terms['tool_affinity']:g} "
        f"+ 0.2 / free_slots {best_terms['free_slots']:g} "
        f"- 0.1 x failures {best_terms['failures']:g}"
    )
    return Placement(
        winner,
        best_score,
        reason,
        {
            other.id: f"CARS score {score:.3f} is lower than {best_score:.3f} ({winner.id})"
            for score, _terms, other in ranked
            if other.id != winner.id
        },
    )


def dispatch(session: Session, strategy: str | None = None) -> int:
    """Reserve ready tasks for eligible workers. Reservations account for real worker capacity."""
    settings = get_settings()
    now = utcnow()
    session.execute(delete_expired_leases())
    refresh_ready(session)
    tasks = session.scalars(
        select(Task)
        .where(Task.state == TaskState.READY.value, Task.available_at <= now)
        .order_by(Task.created_at, Task.id)
        .with_for_update(skip_locked=True)
    ).all()
    workers = list(
        session.scalars(
            select(Worker).where(Worker.healthy.is_(True)).order_by(Worker.id).with_for_update()
        ).all()
    )
    scheduled = 0
    store = ArtifactStore()
    for task in tasks:
        batch = session.get(Batch, task.batch_id)
        chosen_strategy = (strategy or (batch.scheduler if batch else settings.scheduler)).lower()
        if chosen_strategy not in SUPPORTED_STRATEGIES:
            logger.warning(
                "Unknown scheduler %r for task %s; falling back to %s",
                chosen_strategy,
                task.id,
                DEFAULT_STRATEGY,
            )
            chosen_strategy = DEFAULT_STRATEGY
        fingerprint = input_fingerprint(task.kind, task.adapter, task.payload)
        cached = store.find_cached(session, fingerprint)
        if cached is not None:
            task.artifact_hash, task.result = cached
            if task.result is not None:
                task.result = {**task.result, "candidate_id": task.candidate_id, "cache_hit": True}
            task.state = TaskState.SUCCEEDED.value
            task.completed_at = now
            continue
        eligible, rejected = _candidate_workers(session, task, workers)
        license_blocked = bool(task.license_name and available(session, task.license_name) <= 0)
        if license_blocked:
            rejected["licenses"] = f"no {task.license_name} license token is available"
            if task.license_wait_started_at is None:
                task.license_wait_started_at = now
            eligible = []
        if not eligible:
            previous = session.scalar(
                select(SchedulingDecision)
                .where(
                    SchedulingDecision.task_id == task.id,
                    SchedulingDecision.worker_id.is_(None),
                )
                .limit(1)
            )
            if previous is None:
                session.add(
                    SchedulingDecision(
                        task_id=task.id,
                        worker_id=None,
                        strategy=chosen_strategy,
                        reason="No compatible worker/license capacity is currently available",
                        rejected=rejected,
                    )
                )
            continue
        placement = _select_worker(session, chosen_strategy, task, eligible)
        worker = placement.worker
        if not acquire(session, task):
            if task.license_wait_started_at is None:
                task.license_wait_started_at = now
            session.add(
                SchedulingDecision(
                    task_id=task.id,
                    worker_id=None,
                    strategy=chosen_strategy,
                    reason="License acquisition raced with another scheduler",
                    rejected=rejected,
                )
            )
            continue
        if task.license_wait_started_at:
            task.license_wait_seconds += _elapsed_seconds(task.license_wait_started_at, now)
            task.license_wait_started_at = None
        task.state = TaskState.SCHEDULED.value
        task.worker_id = worker.id
        session.add(
            SchedulingDecision(
                task_id=task.id,
                worker_id=worker.id,
                strategy=chosen_strategy,
                score=placement.score,
                reason=placement.reason,
                rejected={**rejected, **placement.not_chosen},
            )
        )
        scheduled += 1
        session.flush()
    refresh_ready(session)
    session.commit()
    return scheduled


def delete_expired_leases():
    from sqlalchemy import delete

    return delete(LicenseLease).where(LicenseLease.expires_at <= utcnow())


def recover_stale(session: Session) -> int:
    now = utcnow()
    stale_before = now - timedelta(seconds=get_settings().worker_stale_seconds)
    workers = session.scalars(
        select(Worker).where(Worker.last_heartbeat < stale_before, Worker.healthy.is_(True))
    ).all()
    recovered = 0
    for worker in workers:
        worker.healthy = False
        tasks = session.scalars(
            select(Task).where(
                Task.worker_id == worker.id,
                Task.state.in_([TaskState.SCHEDULED.value, TaskState.RUNNING.value]),
            )
        ).all()
        for task in tasks:
            release(session, task.id)
            task.worker_id = None
            task.error = "Worker heartbeat expired; execution outcome is uncertain"
            if task.state == TaskState.SCHEDULED.value:
                task.state = TaskState.READY.value
                task.available_at = now
                event_type = "worker.task_rescheduled"
            elif task.attempt < get_settings().max_task_attempts:
                task.state = TaskState.RETRYING.value
                task.available_at = now + timedelta(seconds=min(2**task.attempt, 60))
                event_type = "worker.task_recovered"
            else:
                task.state = TaskState.FAILED.value
                task.completed_at = now
                event_type = "task.failed"
            session.add(
                SystemEvent(
                    event_type=event_type,
                    batch_id=task.batch_id,
                    task_id=task.id,
                    worker_id=worker.id,
                    details={"attempt": task.attempt, "reason": "worker heartbeat expired"},
                )
            )
            recovered += 1
    session.commit()
    return recovered

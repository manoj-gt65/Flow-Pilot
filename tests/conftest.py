import os
import shutil

os.environ["FLOWPILOT_DATABASE_URL"] = "sqlite://"
os.environ["FLOWPILOT_ARTIFACT_DIR"] = ".test-artifacts"
os.environ["FLOWPILOT_API_TOKEN"] = ""
os.environ["FLOWPILOT_AUTO_WORKERS"] = "0"

import pytest

from app.database.session import Base, SessionLocal, engine


@pytest.fixture(autouse=True)
def reset_state():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    shutil.rmtree(".test-artifacts", ignore_errors=True)
    yield
    Base.metadata.drop_all(bind=engine)
    shutil.rmtree(".test-artifacts", ignore_errors=True)


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def run_batch():
    """Drive a batch through the real scheduler + worker code without starting worker processes.

    Each loop iteration: fast-forward any retry back-off, run one scheduler pass (``dispatch``),
    take one SCHEDULED task, mark it RUNNING and execute it (``_execute``). ``limit`` stops after
    that many task executions so a test can inspect a half-finished batch.
    """
    from datetime import timedelta

    from sqlalchemy import select

    from app.models import Task, TaskState, Worker, utcnow
    from app.scheduler.engine import dispatch
    from app.workers.runtime import _execute

    terminal = {TaskState.SUCCEEDED.value, TaskState.FAILED.value, TaskState.CANCELLED.value}

    def _run(batch_id: str, limit: int | None = None, max_steps: int = 300) -> int:
        executed = 0
        with SessionLocal() as session:
            if session.get(Worker, "test-worker") is None:
                session.add(
                    Worker(
                        id="test-worker",
                        cpu_capacity=8,
                        memory_mb=16384,
                        max_concurrency=1,
                        tools=["synthetic"],
                    )
                )
                session.commit()
        for _ in range(max_steps):
            if limit is not None and executed >= limit:
                return executed
            with SessionLocal() as session:
                for task in session.scalars(
                    select(Task).where(
                        Task.batch_id == batch_id, Task.state == TaskState.RETRYING.value
                    )
                ):
                    task.available_at = utcnow() - timedelta(seconds=1)
                session.commit()
                dispatch(session)
                task = session.scalar(
                    select(Task)
                    .where(Task.batch_id == batch_id, Task.state == TaskState.SCHEDULED.value)
                    .order_by(Task.created_at, Task.id)
                    .limit(1)
                )
                if task is None:
                    states = session.scalars(
                        select(Task.state).where(Task.batch_id == batch_id)
                    ).all()
                    if all(state in terminal for state in states):
                        return executed
                    continue
                task.state = TaskState.RUNNING.value
                task.started_at = utcnow()
                task.attempt += 1
                task_id, worker_id = task.id, task.worker_id
                session.commit()
            _execute(task_id, worker_id)
            executed += 1
        raise AssertionError("batch did not reach a terminal state")

    return _run

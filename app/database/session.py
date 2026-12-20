import logging
import time
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings

logger = logging.getLogger("flowpilot.database")


class Base(DeclarativeBase):
    pass


def _engine():
    url = get_settings().database_url
    options = {"check_same_thread": False} if url.startswith("sqlite") else {}
    if url in {"sqlite://", "sqlite:///:memory:"}:
        return create_engine(url, connect_args=options, poolclass=StaticPool, pool_pre_ping=True)
    return create_engine(url, connect_args=options, pool_pre_ping=True)


engine = _engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


def wait_for_database(attempts: int | None = None, delay: float | None = None) -> None:
    """Wait until the database accepts connections.

    In Kubernetes the API, the controller and PostgreSQL start at the same time. Without this
    wait the process exits on the first refused connection, and the pod shows CrashLoopBackOff
    until PostgreSQL is ready. If the database never becomes reachable the last error is raised,
    so a real outage still fails loudly.
    """
    settings = get_settings()
    attempts = settings.db_startup_retries if attempts is None else attempts
    delay = settings.db_startup_retry_delay_seconds if delay is None else delay
    for attempt in range(1, max(attempts, 1) + 1):
        try:
            with engine.connect():
                return
        except OperationalError as exc:
            if attempt >= attempts:
                raise
            logger.warning(
                "Database not reachable yet (attempt %d/%d): %s; retrying in %.1fs",
                attempt,
                attempts,
                exc.orig,
                delay,
            )
            time.sleep(delay)


def init_db() -> None:
    wait_for_database()
    from app.models import (
        LicensePool,
        entities,  # noqa: F401
    )

    Base.metadata.create_all(bind=engine)
    with SessionLocal() as session:
        for name, capacity in get_settings().license_pools.items():
            pool = session.get(LicensePool, name)
            if pool is None:
                session.add(LicensePool(name=name, capacity=capacity))
            else:
                pool.capacity = capacity
        session.commit()


def get_session() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()

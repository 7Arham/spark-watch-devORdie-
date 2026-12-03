"""SQLAlchemy 2 engine, session factory, and schema verification."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_database_url


class Base(DeclarativeBase):
    pass


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None
_engine_url: str | None = None


def _attach_sqlite_pragmas(engine: Engine) -> None:
    if not str(engine.url).startswith("sqlite"):
        return

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
        finally:
            cursor.close()


def create_app_engine(database_url: str | None = None) -> Engine:
    url = database_url or get_database_url()
    connect_args: dict[str, Any] = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    engine = create_engine(url, connect_args=connect_args, future=True, pool_pre_ping=True)
    _attach_sqlite_pragmas(engine)
    return engine


def get_engine() -> Engine:
    global _engine, _SessionLocal, _engine_url
    current_url = get_database_url()
    if _engine is None or _engine_url != current_url:
        if _engine is not None:
            _engine.dispose()
        _engine = create_app_engine(current_url)
        _SessionLocal = sessionmaker(
            bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False
        )
        _engine_url = current_url
    return _engine


def reset_engine_cache() -> None:
    global _engine, _SessionLocal, _engine_url
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None
    _engine_url = None


def get_session_factory() -> sessionmaker[Session]:
    get_engine()
    assert _SessionLocal is not None
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


REQUIRED_TABLES = {
    "communities",
    "buildings",
    "floors",
    "units",
    "meters",
    "readings",
    "users",
    "sessions",
    "thresholds",
    "alerts",
    "goals",
    "tariffs",
    "workspace_modes",
    "device_keys",
    "work_orders",
    "operations_audit",
    "complaints",
    "complaint_events",
}


def check_database_schema(engine: Engine | None = None) -> tuple[bool, list[str]]:
    """Validate that required tables exist without performing destructive recreation."""
    eng = engine or get_engine()
    insp = inspect(eng)
    existing = set(insp.get_table_names())
    missing = sorted(REQUIRED_TABLES - existing)
    return len(missing) == 0, missing


def check_database_health(db: Session) -> bool:
    db.execute(text("SELECT 1"))
    return True

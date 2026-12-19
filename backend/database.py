"""Engine/session setup with dialect auto-detection (Neon Postgres or SQLite)."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from backend.config import ROOT_DIR, get_settings

log = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


def build_engine(url: str) -> Engine:
    parsed = make_url(url)
    if parsed.get_backend_name() == "sqlite":
        if parsed.database and parsed.database != ":memory:":
            path = Path(parsed.database)
            if not path.is_absolute():
                path = ROOT_DIR / path
                parsed = parsed.set(database=str(path))
            path.parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(parsed, connect_args={"check_same_thread": False, "timeout": 30})

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

        return engine

    return create_engine(
        parsed,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=3,
        max_overflow=2,
        # Neon's pooled endpoint (PgBouncer) does not keep prepared statements.
        connect_args={"prepare_threshold": None, "connect_timeout": 15},
    )


engine = build_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def dialect_name() -> str:
    return engine.dialect.name


def vector_backend_name() -> str:
    configured = get_settings().vector_backend
    if configured == "pgvector" and dialect_name() != "postgresql":
        return "python"
    if configured != "auto":
        return configured
    return "pgvector" if dialect_name() == "postgresql" else "python"


@retry(
    retry=retry_if_exception_type(OperationalError),
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=1, max=8),
    reraise=True,
)
def wait_for_database() -> None:
    """Neon suspends idle databases; the first connection may need a retry."""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


def init_db() -> None:
    """Bring the schema to the latest Alembic revision (safe to run repeatedly)."""
    from alembic import command
    from alembic.config import Config

    wait_for_database()
    config = Config(str(ROOT_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT_DIR / "alembic"))
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")


def check_database() -> bool:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        log.warning("Database health check failed", exc_info=True)
        return False


def get_db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


@contextmanager
def session_scope() -> Iterator[Session]:
    """Short transaction for background work: commits on success, rolls back on error."""
    with SessionLocal() as session, session.begin():
        yield session

"""Alembic environment: reuses the application's engine and metadata."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import text

from backend import models  # noqa: F401  (registers tables on Base.metadata)
from backend.database import Base, engine, wait_for_database

config = context.config
if config.config_file_name and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)


def include_object(_object, name, _type, _reflected, _compare_to) -> bool:
    """The HNSW index exists only on Postgres and is managed by hand in revision 0001."""
    return name != "ix_evidence_chunks_embedding_hnsw"


def run_online() -> None:
    wait_for_database()
    with engine.connect() as connection:
        if connection.dialect.name == "postgresql":
            connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            connection.commit()
        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            include_object=include_object,
            render_as_batch=connection.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()


def run_offline() -> None:
    context.configure(
        url=engine.url, target_metadata=Base.metadata, literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_offline()
else:
    run_online()

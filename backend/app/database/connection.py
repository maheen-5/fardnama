"""Database engine, sessions and table creation (SQLAlchemy 2.0).

Production uses PostgreSQL (``DATABASE_URL``, e.g. ``postgresql://user:pass@postgres:5432/db``; the
plain ``postgresql://`` form is switched to the psycopg 3 driver automatically). Tests use SQLite.

The caller owns the transaction: do the work inside ``with factory.begin() as session:`` and it is
committed on success and rolled back on any error.
"""
from __future__ import annotations

import os
from typing import Optional

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.orm import Base


def get_database_url() -> Optional[str]:
    """Return the database URL from the environment, if configured."""
    return os.getenv("DATABASE_URL")


def _normalise(url: str) -> str:
    for old in ("postgresql://", "postgres://"):
        if url.startswith(old):
            return "postgresql+psycopg://" + url[len(old):]
    return url


def make_engine(url: Optional[str] = None) -> Engine:
    """Create an engine for ``url`` (default ``DATABASE_URL``); ``sqlite://`` is in-memory."""
    url = url or get_database_url()
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    url = _normalise(url)
    if url.startswith("sqlite"):
        engine = create_engine(
            url, connect_args={"check_same_thread": False}, poolclass=StaticPool
        )

        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_connection, record):
            dbapi_connection.execute("PRAGMA foreign_keys=ON")

        return engine
    return create_engine(url, pool_pre_ping=True)


def init_db(engine: Engine) -> None:
    """Create any missing tables (a migration tool such as Alembic can replace this later)."""
    Base.metadata.create_all(engine)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def get_connection():
    """Open a raw connection to the configured database."""
    return make_engine().connect()

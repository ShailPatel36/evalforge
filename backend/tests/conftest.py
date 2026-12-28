"""Shared fixtures. Tests use their own database and Redis number, never the development ones.

Set EVALFORGE_TEST_SLOT to 1, 2, ... to run several pytest processes side by side.
"""

import os
from collections.abc import Iterator

SLOT = int(os.environ.get("EVALFORGE_TEST_SLOT", "0"))
if not 0 <= SLOT <= 14:
    # Redis has databases 0 to 15, and 0 belongs to development: the tests must never empty it.
    raise SystemExit("EVALFORGE_TEST_SLOT must be from 0 to 14")
PG = os.environ.get("EVALFORGE_TEST_PG", "postgresql+psycopg://evalforge:evalforge@127.0.0.1:5436")
REDIS = os.environ.get("EVALFORGE_TEST_REDIS", "redis://127.0.0.1:6380")
DB_NAME = f"evalforge_test_{SLOT}"

# Set before any evalforge import, so a developer's .env can never leak into tests.
os.environ.update(
    EVALFORGE_DATABASE_URL=f"{PG}/{DB_NAME}",
    EVALFORGE_REDIS_URL=f"{REDIS}/{15 - SLOT}",
    EVALFORGE_LLM_PROVIDER="mock",
    EVALFORGE_ADMIN_KEY="test-admin-key",
    GOOGLE_API_KEY="",
)

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from redis import Redis  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from evalforge.db import get_engine, session_factory  # noqa: E402

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="session")
def _migrated() -> None:
    admin = create_engine(f"{PG}/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"drop database if exists {DB_NAME} with (force)"))
        conn.execute(text(f"create database {DB_NAME}"))
    admin.dispose()
    cfg = Config(os.path.join(BACKEND, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND, "migrations"))
    command.upgrade(cfg, "head")


@pytest.fixture
def db(_migrated: None) -> Iterator[Session]:
    with get_engine().begin() as conn:
        tables = conn.scalars(
            text(
                "select tablename from pg_tables "
                "where schemaname = 'public' and tablename <> 'alembic_version'"
            )
        ).all()
        if tables:
            conn.execute(text(f"truncate {', '.join(tables)} cascade"))
    with session_factory()() as session:
        yield session


@pytest.fixture
def redis() -> Iterator[Redis]:
    client = Redis.from_url(os.environ["EVALFORGE_REDIS_URL"])
    client.flushdb()
    yield client
    client.flushdb()
    client.close()


@pytest.fixture
def project(db: Session):  # type: ignore[no-untyped-def]
    from evalforge.projects import create_project

    p = create_project(db, "Shop", "dev", "rag")
    db.commit()
    return p

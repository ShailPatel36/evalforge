"""Changes to stored rows, on a database of their own that starts at the older version."""

import json
import uuid

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from evalforge.db import get_engine, session_factory
from evalforge.hashing import content_hash
from evalforge.settings import get_settings
from tests.conftest import BACKEND, DB_NAME, PG

NAME = f"{DB_NAME}_migrations"


def forget():
    for cached in (get_settings, get_engine, session_factory):
        cached.cache_clear()


@pytest.fixture
def old(monkeypatch):
    """A database at 0008, and a function that upgrades it."""
    server = create_engine(f"{PG}/postgres", isolation_level="AUTOCOMMIT")
    with server.connect() as conn:
        conn.execute(text(f"drop database if exists {NAME} with (force)"))
        conn.execute(text(f"create database {NAME}"))
    monkeypatch.setenv("EVALFORGE_DATABASE_URL", f"{PG}/{NAME}")
    forget()
    cfg = Config(f"{BACKEND}/alembic.ini")
    cfg.set_main_option("script_location", f"{BACKEND}/migrations")
    command.upgrade(cfg, "0008")
    engine = create_engine(f"{PG}/{NAME}")
    yield engine, lambda: command.upgrade(cfg, "head")
    engine.dispose()
    monkeypatch.undo()
    forget()
    with server.connect() as conn:
        conn.execute(text(f"drop database {NAME} with (force)"))
    server.dispose()


def test_stored_hashes_follow_the_new_rule_for_numbers(old):
    engine, upgrade = old
    project = uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(
            text(
                "insert into projects (id, name, environment, app_type, redact_fields) values (:id, 'p', 'e', 'llm', '{}')"
            ),
            {"id": project},
        )

        def add(table, version, digest, body):
            columns = "definition" if table == "evaluator_versions" else "content_hash, body"
            values = ":body" if table == "evaluator_versions" else ":digest, :body"
            conn.execute(
                text(
                    f"insert into {table} (id, project_id, name, version, {columns}) values (:id, :p, 'x', :v, {values})"
                ),
                {"id": uuid.uuid4(), "p": project, "v": version, "digest": digest, "body": json.dumps(body)},
            )

        for table in ("experiment_configs", "gate_policies"):
            add(table, 1, "old-1", {"mark": 1.0})
            add(table, 2, "old-2", {"mark": 1})  # the same content: only the first may keep the hash
            add(table, 3, "old-3", {"mark": 0.5})
        add("evaluator_versions", "old-1", None, {"mark": 1.0})
        add("evaluator_versions", "old-2", None, {"mark": 1})
    upgrade()
    with engine.connect() as conn:
        for table in ("experiment_configs", "gate_policies"):
            hashes = conn.scalars(text(f"select content_hash from {table} order by version")).all()
            assert hashes == [content_hash({"mark": 1}), "old-2", content_hash({"mark": 0.5})]
        versions = conn.scalars(text("select version from evaluator_versions")).all()
        assert sorted(versions) == sorted([content_hash({"mark": 1}), "old-2"])

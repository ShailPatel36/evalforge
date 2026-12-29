"""Changes to stored rows, on a database of their own that starts at the older version."""

import json
import uuid

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from evalforge.db import get_engine, session_factory
from evalforge.hashing import content_hash
from evalforge.reviews.answers import answer_hash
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


def test_migration_fills_hashes_for_old_answers(old):
    engine, upgrade = old
    ids = {k: uuid.uuid4() for k in ("project", "dataset", "version", "config", "run")}
    found = [{"doc_id": "a", "text": "Größe 1", "score": 1.0, "rank": 1}]
    reply = {"retrieved": found, "tool_calls": [{"name": "t", "arguments": {"n": 2.0}}], "model": "m"}
    rows = [
        ("succeeded", "ä", reply),
        ("succeeded", None, None),
        ("app_failed", None, None),
        ("pending", None, None),
    ]
    cases = [uuid.uuid4() for _ in rows]
    with engine.begin() as conn:
        for sql in (
            "insert into projects (id, name, environment, app_type) values (:project, 'p', 'e', 'llm')",
            "insert into datasets (id, project_id, name) values (:dataset, :project, 'd')",
            "insert into dataset_versions (id, project_id, dataset_id, number, status, split, content_hash, case_count) "
            "values (:version, :project, :dataset, 1, 'draft', 'holdout', 'h', 4)",
            "insert into experiment_configs (id, project_id, name, version, content_hash, body) "
            "values (:config, :project, 'c', 1, 'h', '{}')",
            "insert into runs (id, project_id, dataset_version_id, config_id, limits, idempotency_key, request_hash, status, cancel_requested) "
            "values (:run, :project, :version, :config, '{}', 'k', 'h', 'completed', false)",
        ):
            conn.execute(text(sql), ids)
        for i, (status, output, response) in enumerate(rows):
            values = ids | {
                "id": cases[i],
                "case": f"c{i}",
                "s": status,
                "o": output,
                "r": json.dumps(response) if response else None,
            }
            conn.execute(
                text(
                    "insert into cases (id, project_id, version_id, case_id, input, reference_context, tags, difficulty, metadata) "
                    "values (:id, :project, :version, :case, 'q', '[]', '{}', 'easy', '{}')"
                ),
                values,
            )
            conn.execute(
                text(
                    "insert into run_cases (id, project_id, run_id, case_pk, case_id, status, output, response, simulated) "
                    "values (gen_random_uuid(), :project, :run, :id, :case, :s, :o, :r, false)"
                ),
                values,
            )
    upgrade()
    with engine.connect() as conn:
        hashes = conn.scalars(text("select answer_hash from run_cases order by case_id")).all()
    assert hashes == [
        answer_hash(cases[0], "ä", reply["retrieved"], reply["tool_calls"]),
        answer_hash(cases[1], None, [], []),
        None,
        None,
    ]

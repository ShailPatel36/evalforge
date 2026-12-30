"""The saved demo must fit the API as it is now. If this fails, record it again with demo/record_demo.py."""

import json
import sys
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from pydantic import TypeAdapter

from evalforge.api.routes import configs, datasets, policies, projects, proposals, reviews, runs, traces

ROOT = Path(__file__).parents[3]
DATA = ROOT / "frontend" / "demo-data"
sys.path.insert(0, str(ROOT / "demo"))
import record_demo  # noqa: E402


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


REPLIES = load(DATA / "replies.json")


def saved():
    for project, replies in REPLIES.items():
        for path, reply in replies.items():
            yield f"{project} {path}", path.partition("?")[0], reply
    for folder, start in (("cases", "/run-cases/"), ("traces", "/traces/")):
        for file in sorted((DATA / folder).glob("*.json")):
            for key, reply in load(file).items():
                yield f"{folder} {key}", start + key, reply


@pytest.fixture(scope="module")
def models():
    parts = (configs, datasets, policies, projects, runs, traces, reviews, proposals)
    routes = [r for p in parts for r in p.router.routes if isinstance(r, APIRoute) and "GET" in r.methods]
    return [(r.path_regex, TypeAdapter(r.response_model)) for r in routes if r.response_model]


def test_every_saved_reply_is_what_the_api_would_send_today(models):
    kept = 0
    for name, path, reply in saved():
        model = next(m for pattern, m in models if pattern.match(path))
        today = model.dump_json(model.validate_json(json.dumps(reply)), by_alias=True)
        assert json.loads(today) == reply, f"{name} no longer fits the API"
        kept += 1
    assert kept > 700


def test_nothing_private_is_saved():
    for file in DATA.rglob("*.json"):
        assert record_demo.check_safe(load(file), ["Shail", "Patel", "s_pat"], file.name) == []


def test_every_file_is_small_enough_to_load_quickly():
    sizes = [f.stat().st_size for f in DATA.rglob("*.json")]
    assert max(sizes) < 2_000_000 and sum(sizes) < 15_000_000

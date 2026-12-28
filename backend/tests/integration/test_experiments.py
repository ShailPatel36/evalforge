import pytest

from evalforge.errors import Conflict, InvalidInput
from evalforge.experiments import ConfigIn, save_config
from evalforge.projects import archive_project

CFG = ConfigIn.model_validate(
    {
        "name": "support",
        "adapter": {"type": "mock"},
        "model": "mock",
        "prompt_version": "p1",
        "prompt_text": "Answer politely.",
        "evaluators": [{"name": "normalized_match"}, {"name": "judge_correctness"}],
    }
)


def changed(**update):
    return ConfigIn.model_validate(CFG.model_dump() | update)


def test_changing_a_config_makes_a_new_version(db, project):
    a = save_config(db, project.id, CFG)
    b = save_config(db, project.id, changed(prompt_text="new"))
    same = save_config(db, project.id, CFG)
    assert (a.version, b.version, same.id) == (1, 2, a.id)
    assert a.body["prompt_text"] == "Answer politely."


@pytest.mark.parametrize(
    "update",
    [
        {"retrieval": {"api_key": "x"}},
        {"prompt_text": "Use sk-abcdefghijklmnopqrst1234"},
        {"tools": [{"headers": {"Authorization": "x"}}]},
    ],
)
def test_config_with_inline_secret_is_rejected(db, project, update):
    with pytest.raises(InvalidInput, match="secret"):
        save_config(db, project.id, changed(**update))


def test_config_with_bad_evaluator_is_rejected(db, project):
    with pytest.raises(InvalidInput):
        save_config(db, project.id, changed(evaluators=[{"name": "nope"}]))


def test_config_needs_an_evaluator():
    with pytest.raises(ValueError):
        changed(evaluators=[])


def test_archived_project_rejects_a_config(db, project):
    archive_project(db, project.id)
    with pytest.raises(Conflict):
        save_config(db, project.id, CFG)


@pytest.mark.parametrize(
    "url",
    [
        "https://svc:hunter2pass@shop.test/ask",
        "https://hunter2pass@shop.test/ask",
        "https://shop.test/ask?token=hunter2pass",
        "https://shop.test/ask?a=1&key=hunter2pass",
    ],
)
def test_credential_in_an_adapter_url_is_rejected(db, project, url):
    with pytest.raises(InvalidInput) as e:
        save_config(db, project.id, changed(adapter={"type": "rest", "url": url}))
    assert "hunter2pass" not in e.value.message


def test_ordinary_adapter_url_is_accepted(db, project):
    url = "https://shop.test/ask?tokens=5&lang=en"
    assert save_config(db, project.id, changed(adapter={"type": "rest", "url": url})).version == 1

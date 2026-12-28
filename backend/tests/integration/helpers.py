"""Builders shared by the integration tests."""

from evalforge.datasets.importer import CaseIn
from evalforge.datasets.service import create_dataset, create_version, publish_version
from evalforge.experiments import ConfigIn, save_config
from evalforge.runs.service import RunLimits, create_run

EVALUATORS = ["normalized_match", "judge_correctness"]


def make_cases(n, **extra):
    return [
        CaseIn(case_id=f"c{i:03}", input=f"question {i}", expected_output=f"alpha{i} beta{i}", **extra)
        for i in range(n)
    ]


def make_dataset(db, project, cases, name="support"):
    dataset = create_dataset(db, project.id, name)
    return publish_version(db, create_version(db, dataset.id, "holdout", cases).id)


def make_config(db, project, name="cfg", evaluators=EVALUATORS, **extra):
    body = {
        "name": name,
        "adapter": {"type": "mock"},
        "model": "mock",
        "evaluators": [e if isinstance(e, dict) else {"name": e} for e in evaluators],
    }
    return save_config(db, project.id, ConfigIn.model_validate(body | extra))


def make_run(db, project, cases=None, key="k", version=None, config=None, **limits):
    version = version or make_dataset(db, project, cases or make_cases(10))
    config = config or make_config(db, project)
    run = create_run(db, project.id, version.id, config.id, RunLimits(**{"concurrency": 1} | limits), key)
    db.commit()
    return run

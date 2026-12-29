import uuid
from collections.abc import Iterable, Sequence
from typing import Literal

from redis import Redis
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from evalforge.errors import InfraError, InvalidInput
from evalforge.evaluators import agent, deterministic, judge, retrieval
from evalforge.evaluators.base import Evaluator, EvaluatorSpec
from evalforge.evaluators.custom import load_custom
from evalforge.llm.base import LLMProvider
from evalforge.llm.gemini import GeminiLLM
from evalforge.llm.limiter import RateLimiter
from evalforge.llm.mock import MockLLM
from evalforge.models import EvaluatorVersion
from evalforge.settings import Settings, get_settings

EvaluatorKind = Literal["rule", "judge", "custom"]
_DETERMINISTIC = {e.name: e for e in [*deterministic.ALL, *retrieval.ALL, *agent.ALL]}
_JUDGES = {e.name: e for e in judge.ALL}


def _custom() -> dict[str, type[Evaluator]]:
    return load_custom(tuple(get_settings().evaluator_allowlist), frozenset([*_DETERMINISTIC, *_JUDGES]))


def catalogue() -> list[tuple[EvaluatorKind, type[Evaluator]]]:
    kinds: list[tuple[EvaluatorKind, Iterable[type[Evaluator]]]] = [
        ("rule", _DETERMINISTIC.values()),
        ("judge", _JUDGES.values()),
        ("custom", _custom().values()),
    ]
    return [(kind, e) for kind, group in kinds for e in group]


def default_llm(settings: Settings, redis: Redis | None) -> LLMProvider:
    if settings.llm_provider == "mock":
        return MockLLM(judge.mock_judge_reply)
    if settings.llm_provider == "gemini":
        if redis is None:
            raise InfraError("The gemini provider needs Redis to keep to its limits")
        limiter = RateLimiter(redis, settings.gemini_model, settings.llm_rpm, settings.llm_rpd)
        return GeminiLLM(settings, limiter)
    raise InfraError(f"Unknown EVALFORGE_LLM_PROVIDER '{settings.llm_provider}'")


def build_evaluators(specs: Sequence[EvaluatorSpec], llm: LLMProvider | None) -> list[Evaluator]:
    names = [s.name for s in specs]
    if len(set(names)) != len(names):
        raise InvalidInput("Each evaluator can appear only once in a suite")
    rules = _DETERMINISTIC | _custom()
    built: list[Evaluator] = []
    for spec in specs:
        if spec.name in rules:
            built.append(rules[spec.name](spec.params))
        elif spec.name in _JUDGES:
            built.append(_JUDGES[spec.name](spec.params, llm))
        else:
            known = ", ".join(sorted([*rules, *_JUDGES]))
            raise InvalidInput(f"Unknown evaluator '{spec.name}'. Known: {known}")
    return built


def ensure_version(db: Session, project_id: uuid.UUID, evaluator: Evaluator) -> EvaluatorVersion:
    key = {"project_id": project_id, "name": evaluator.name, "version": evaluator.version}
    db.execute(
        insert(EvaluatorVersion)
        .values(id=uuid.uuid4(), definition=evaluator.definition, **key)
        .on_conflict_do_nothing(index_elements=list(key))
    )
    return db.scalars(select(EvaluatorVersion).filter_by(**key)).one()

import uuid
from collections.abc import Sequence
from typing import Literal

from redis import Redis
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from evalforge.errors import InfraError, InvalidInput
from evalforge.evaluators import agent, deterministic, judge, retrieval
from evalforge.evaluators.base import Evaluator, EvaluatorSpec
from evalforge.llm.base import LLMProvider
from evalforge.llm.gemini import GeminiLLM
from evalforge.llm.limiter import RateLimiter
from evalforge.llm.mock import MockLLM
from evalforge.models import EvaluatorVersion
from evalforge.settings import Settings

_DETERMINISTIC = {e.name: e for e in [*deterministic.ALL, *retrieval.ALL, *agent.ALL]}
_JUDGES = {e.name: e for e in judge.ALL}


def catalogue() -> list[tuple[Literal["rule", "judge"], type[Evaluator]]]:
    rules: list[tuple[Literal["rule", "judge"], type[Evaluator]]] = [
        ("rule", e) for e in _DETERMINISTIC.values()
    ]
    return rules + [("judge", e) for e in _JUDGES.values()]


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
    built: list[Evaluator] = []
    for spec in specs:
        if spec.name in _DETERMINISTIC:
            built.append(_DETERMINISTIC[spec.name](spec.params))
        elif spec.name in _JUDGES:
            built.append(_JUDGES[spec.name](spec.params, llm))
        else:
            known = ", ".join(sorted([*_DETERMINISTIC, *_JUDGES]))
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

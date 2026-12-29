"""Compares judges with people, in reviews that are finished: nobody can rate after seeing these numbers."""

import uuid
from collections import Counter
from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from evalforge.analysis.agreement import Agreement, agreement
from evalforge.models import Case, EvaluationResult, EvaluatorVersion, ReviewItem, ReviewSet, RunCase
from evalforge.reviews.service import Question, Ratings, load_ratings

JUDGE_OF: dict[Question, str] = {"correctness": "judge_correctness", "groundedness": "judge_groundedness"}


class Difference(BaseModel):
    item_id: uuid.UUID
    position: int
    input: str
    judge: Literal["pass", "fail"]
    person: Literal["pass", "fail"]
    judge_reason: str
    run_id: uuid.UUID
    run_case_id: uuid.UUID


class JudgeAgreement(Agreement):
    """Every answer in the review is in exactly one of n, unrated, undecided, unsure, judge_error, not_judged."""

    evaluator: str
    evaluator_version_id: uuid.UUID
    judge_model: str
    simulated: bool
    status: Literal["done", "not_done"]  # not_done: there is no answer to compare yet
    unrated: int  # not yet rated by every reviewer
    undecided: int  # the reviewers disagree, and nobody has decided
    unsure: int  # people cannot tell
    judge_error: int
    not_judged: int  # this judge has not scored the answer
    differences: list[Difference]


class QuestionAgreement(BaseModel):
    question: Question
    judges: list[JudgeAgreement]


class JudgeCheck(BaseModel):
    review: str
    judge_model: str
    simulated: bool
    result: Agreement


def human_verdict(ratings: Ratings, reviewers: list[str], question: str) -> str:
    """What people say about an answer: pass or fail, or why that is not known."""
    given = [ratings.newest.get((who, question)) for who in reviewers]
    if None in given:
        return "unrated"
    if final := ratings.final.get(question):
        return final.verdict
    verdicts = {r.verdict for r in given if r}
    if len(verdicts) > 1:
        return "undecided"
    return verdicts.pop()


def judge_agreement(
    db: Session, review: ReviewSet, version_id: uuid.UUID | None = None
) -> list[QuestionAgreement]:
    """For each question, every judge that has scored these answers in any run. All of them are compared with
    the same ratings. If one judge scored an answer several times, its newest result counts."""
    items = db.execute(
        select(ReviewItem.id, ReviewItem.position, ReviewItem.answer_hash, Case.input)
        .join(RunCase, RunCase.id == ReviewItem.run_case_id)
        .join(Case, Case.id == RunCase.case_pk)
        .where(ReviewItem.set_id == review.id)
        .order_by(ReviewItem.position)
    ).all()
    ratings = load_ratings(db, review, [i.id for i in items])
    query = (
        select(
            RunCase.answer_hash,
            RunCase.run_id,
            EvaluationResult.run_case_id,
            EvaluationResult.evaluator_version_id,
            EvaluationResult.name,
            EvaluationResult.status,
            EvaluationResult.rationale,
            EvaluationResult.simulated,
        )
        .join(RunCase, RunCase.id == EvaluationResult.run_case_id)
        .where(
            RunCase.project_id == review.project_id,
            RunCase.answer_hash.in_([i.answer_hash for i in items]),
            EvaluationResult.name.in_([JUDGE_OF[q] for q in JUDGE_OF if q in review.questions]),
        )
        .order_by(EvaluationResult.created_at, EvaluationResult.id)
    )
    if version_id:
        query = query.where(EvaluationResult.evaluator_version_id == version_id)
    scored = {(r.evaluator_version_id, r.answer_hash): r for r in db.execute(query)}  # the newest one stays
    versions = db.scalars(
        select(EvaluatorVersion)
        .where(EvaluatorVersion.id.in_({version for version, _ in scored}))
        .order_by(EvaluatorVersion.created_at, EvaluatorVersion.id)
    ).all()

    def one(question: Question, version: EvaluatorVersion) -> JudgeAgreement:
        left_out: Counter[str] = Counter()
        pairs: list[tuple[bool, bool]] = []
        differences: list[Difference] = []
        for i in items:
            person = human_verdict(ratings[i.id], review.reviewers, question)
            found = scored.get((version.id, i.answer_hash))
            if person not in ("pass", "fail"):
                left_out[person] += 1
            elif found is None or found.status == "not_applicable":
                left_out["not_judged"] += 1
            elif found.status == "error":
                left_out["judge_error"] += 1
            else:
                pairs.append((found.status == "pass", person == "pass"))
                if found.status != person:
                    differences.append(
                        Difference.model_validate(
                            {
                                "item_id": i.id,
                                "position": i.position,
                                "input": i.input,
                                "judge": found.status,
                                "person": person,
                                "judge_reason": found.rationale,
                                "run_id": found.run_id,
                                "run_case_id": found.run_case_id,
                            }
                        )
                    )
        return JudgeAgreement(
            **agreement(pairs).model_dump(),
            evaluator=version.name,
            evaluator_version_id=version.id,
            judge_model=version.definition["judge_model"],
            simulated=any(r.simulated for (v, _), r in scored.items() if v == version.id),
            status="done" if pairs else "not_done",
            unrated=left_out["unrated"],
            undecided=left_out["undecided"],
            unsure=left_out["unsure"],
            judge_error=left_out["judge_error"],
            not_judged=left_out["not_judged"],
            differences=differences,
        )

    return [
        QuestionAgreement(question=q, judges=[one(q, v) for v in versions if v.name == JUDGE_OF[q]])
        for q in JUDGE_OF
        if q in review.questions
    ]


def check_judges(
    db: Session, project_id: uuid.UUID, evaluator_versions: Mapping[str, str]
) -> dict[str, JudgeCheck | None]:
    """For each judge among these evaluators: how it did in the newest review that can say so, or None.
    Only a finished review of all answers can: those picked for a failed or unclear check are not typical."""
    judges = {
        v.name: v
        for name, version in evaluator_versions.items()
        for v in db.scalars(
            select(EvaluatorVersion).where(
                EvaluatorVersion.project_id == project_id,
                EvaluatorVersion.name == name,
                EvaluatorVersion.version == version,
            )
        )
        if "judge_model" in v.definition
    }
    reviews = db.scalars(
        select(ReviewSet)
        .where(
            ReviewSet.project_id == project_id,
            ReviewSet.selection == "all",
            ReviewSet.finished_at.is_not(None),
        )
        .order_by(ReviewSet.created_at.desc(), ReviewSet.id.desc())
    ).all()

    def newest(version: EvaluatorVersion) -> JudgeCheck | None:
        for review in reviews if version.name in JUDGE_OF.values() else ():
            for asked in judge_agreement(db, review, version.id):
                for j in asked.judges:
                    if j.n:
                        return JudgeCheck(
                            review=review.name,
                            judge_model=j.judge_model,
                            simulated=j.simulated,
                            result=Agreement.model_validate(
                                j.model_dump(include=set(Agreement.model_fields))
                            ),
                        )
        return None

    return {name: newest(v) for name, v in sorted(judges.items())}

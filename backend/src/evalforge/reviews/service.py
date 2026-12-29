"""Ratings of answers by people. A reviewer never learns where an answer came from, and sees what others
said only after rating it. Ratings and overrides are only ever added: the newest one counts."""

import uuid
from collections.abc import Iterable, Mapping, Sequence
from hashlib import sha256
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from evalforge.errors import Conflict, InvalidInput
from evalforge.evaluators.judge import JudgeParams
from evalforge.models import (
    EvaluationResult,
    EvaluatorVersion,
    ResultOverride,
    ReviewItem,
    ReviewRating,
    ReviewSet,
    Run,
    RunCase,
)
from evalforge.projects import get_owned, require_writable
from evalforge.tracing.redact import redact

Question = Literal["correctness", "groundedness"]
Verdict = Literal["pass", "fail", "unsure"]
Select = Literal["all", "failed", "disputed"]
NEAR = 0.1


def is_disputed(status: str, score: float | None, definition: Mapping[str, Any]) -> bool:
    """Where a person's view helps most: no judgment at all, or a judge's score close to its pass mark."""
    if status == "error":
        return True
    if score is None or "judge_model" not in definition:
        return False
    mark = JudgeParams.model_validate(definition["params"]).pass_mark
    return abs(score - mark) <= NEAR + 1e-9


def _chosen(db: Session, run_ids: Sequence[uuid.UUID], which: Select) -> dict[str, uuid.UUID]:
    """The answers to rate, each with one of the cases that gave it."""
    query = select(RunCase.answer_hash, RunCase.id).where(
        RunCase.run_id.in_(run_ids), RunCase.answer_hash.is_not(None)
    )
    if which != "all":
        results = db.execute(
            select(
                EvaluationResult.run_case_id,
                EvaluationResult.status,
                EvaluationResult.score,
                EvaluatorVersion.definition,
            )
            .join(EvaluatorVersion, EvaluatorVersion.id == EvaluationResult.evaluator_version_id)
            .where(EvaluationResult.run_id.in_(run_ids))
        )
        wanted = {
            case
            for case, status, score, definition in results
            if (status == "fail" if which == "failed" else is_disputed(status, score, definition))
        }
        query = query.where(RunCase.id.in_(wanted))
    return {answer: case for answer, case in db.execute(query.order_by(RunCase.id.desc())) if answer}


def create_review_set(
    db: Session,
    project_id: uuid.UUID,
    name: str,
    questions: Sequence[Question],
    reviewers: Sequence[str],
    run_ids: Sequence[uuid.UUID],
    which: Select,
    limit: int,
) -> ReviewSet:
    for run_id in run_ids:
        if get_owned(db, Run, run_id, project_id).status in ("queued", "running"):
            raise InvalidInput("Wait until every chosen run has finished")
    require_writable(db, project_id)
    if len({r.casefold() for r in reviewers}) != len(reviewers):
        raise InvalidInput("Each reviewer needs a different name")
    if len(set(questions)) != len(questions):
        raise InvalidInput("Ask each question only once")
    if db.scalar(select(ReviewSet.id).where(ReviewSet.project_id == project_id, ReviewSet.name == name)):
        raise Conflict(f"There is already a review called '{name}'")
    answers = _chosen(db, run_ids, which)
    if not answers:
        raise InvalidInput("No answers in these runs match that choice")
    made = ReviewSet(
        id=uuid.uuid4(),
        project_id=project_id,
        name=name,
        questions=list(questions),
        reviewers=list(reviewers),
        selection=which,
    )
    db.add(made)
    db.flush()
    # Hashing the set with the answer mixes the runs, in an order that is new for every set.
    order = sorted(answers, key=lambda a: sha256(f"{made.id}{a}".encode()).digest())[:limit]
    db.add_all(
        ReviewItem(project_id=project_id, set_id=made.id, answer_hash=a, run_case_id=answers[a], position=i)
        for i, a in enumerate(order, 1)
    )
    db.flush()
    db.refresh(made)
    return made


def check_reviewer(review: ReviewSet, reviewer: str) -> None:
    if reviewer not in review.reviewers:
        raise InvalidInput(
            f"'{reviewer}' is not a reviewer here. The reviewers are {', '.join(review.reviewers)}"
        )


class Ratings:
    """What counts for one answer: everyone's newest rating of each question, and the newest final decision
    where they disagree. If they agree after all, a decision has nothing left to settle."""

    def __init__(self, review: ReviewSet, rows: Iterable[ReviewRating]) -> None:
        """`rows` must be in the order they were made."""
        self.questions: list[str] = review.questions
        self.newest: dict[tuple[str, str], ReviewRating] = {}
        self.final: dict[str, ReviewRating] = {}
        for r in rows:
            if r.final:
                self.final[r.question] = r
            else:
                self.newest[r.reviewer, r.question] = r
        self.final = {q: r for q, r in self.final.items() if self.disagree(q)}

    def rated_by(self, reviewer: str) -> bool:
        return all((reviewer, q) in self.newest for q in self.questions)

    def disagree(self, question: str) -> bool:
        return len({r.verdict for (_, q), r in self.newest.items() if q == question}) > 1

    def needs_decision(self) -> list[str]:
        return [q for q in self.questions if self.disagree(q) and q not in self.final]


def load_ratings(db: Session, review: ReviewSet, item_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, Ratings]:
    rows: dict[uuid.UUID, list[ReviewRating]] = {i: [] for i in item_ids}
    for r in db.scalars(
        select(ReviewRating)
        .where(ReviewRating.item_id.in_(item_ids))
        .order_by(ReviewRating.created_at, ReviewRating.id)
    ):
        rows[r.item_id].append(r)
    return {i: Ratings(review, found) for i, found in rows.items()}


def progress(db: Session, sets: Sequence[ReviewSet]) -> dict[uuid.UUID, tuple[int, dict[str, int]]]:
    """For each set: its number of answers, and how many each reviewer has rated in full."""
    ids = [s.id for s in sets]
    totals = {
        set_id: n
        for set_id, n in db.execute(
            select(ReviewItem.set_id, func.count())
            .where(ReviewItem.set_id.in_(ids))
            .group_by(ReviewItem.set_id)
        )
    }
    asked = {s.id: len(s.questions) for s in sets}
    done: dict[uuid.UUID, dict[str, int]] = {s.id: dict.fromkeys(s.reviewers, 0) for s in sets}
    for set_id, reviewer, answered in db.execute(
        select(ReviewItem.set_id, ReviewRating.reviewer, func.count(ReviewRating.question.distinct()))
        .join(ReviewRating, ReviewRating.item_id == ReviewItem.id)
        .where(ReviewItem.set_id.in_(ids), ReviewRating.final.is_(False))
        .group_by(ReviewItem.set_id, ReviewItem.id, ReviewRating.reviewer)
    ):
        done[set_id][reviewer] += answered == asked[set_id]
    return {i: (totals.get(i, 0), done[i]) for i in ids}


def add_ratings(
    db: Session,
    project_id: uuid.UUID,
    item_id: uuid.UUID,
    reviewer: str,
    answers: Mapping[Question, Verdict],
    note: str,
    final: bool,
) -> None:
    item = get_owned(db, ReviewItem, item_id, project_id)
    require_writable(db, project_id)
    review = db.get_one(ReviewSet, item.set_id)
    check_reviewer(review, reviewer)
    if extra := [q for q in answers if q not in review.questions]:
        raise InvalidInput(f"This review does not ask about {', '.join(extra)}")
    db.refresh(review, with_for_update={"read": True})  # it cannot be finished while this is saved
    if review.finished_at is not None:
        raise Conflict("This review is finished, so its ratings can no longer change")
    db.refresh(item, with_for_update=True)  # one at a time, so "newest" is never in doubt
    ratings = load_ratings(db, review, [item_id])[item_id]
    if final:
        # First, so that nothing below tells a reviewer about ratings they may not see yet.
        if not ratings.rated_by(reviewer):
            raise InvalidInput("Rate every question of this answer yourself before you decide")
        if not note:
            raise InvalidInput("A final decision needs a note that gives the reason")
        if "unsure" in answers.values():
            raise InvalidInput("A final decision must be yes or no")
        if agreed := [q for q in answers if not ratings.disagree(q)]:
            raise InvalidInput(f"The reviewers do not disagree about {', '.join(agreed)}")
    note = redact(note)
    for question, verdict in answers.items():
        last = ratings.final.get(question) if final else ratings.newest.get((reviewer, question))
        if last and (last.verdict, last.note, last.reviewer) == (verdict, note, reviewer):
            continue  # sent twice, for example after a lost reply
        db.add(
            ReviewRating(
                project_id=project_id,
                item_id=item_id,
                reviewer=reviewer,
                question=question,
                verdict=verdict,
                note=note,
                final=final,
                created_at=func.clock_timestamp(),
            )
        )
    db.flush()


def finish_review(db: Session, project_id: uuid.UUID, set_id: uuid.UUID) -> ReviewSet:
    """Closes the ratings, so that nobody can change one after seeing what the judges said."""
    review = get_owned(db, ReviewSet, set_id, project_id)
    require_writable(db, project_id)
    db.refresh(review, with_for_update=True)
    if review.finished_at is None:
        ids = db.scalars(select(ReviewItem.id).where(ReviewItem.set_id == set_id)).all()
        ratings = load_ratings(db, review, ids).values()
        if not any(all(r.rated_by(who) for who in review.reviewers) for r in ratings):
            raise InvalidInput("There is nothing to compare until every reviewer has rated the same answer")
        review.finished_at = func.now()
        db.flush()
        db.refresh(review)
    return review


def load_overrides(db: Session, result_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[ResultOverride]]:
    """Newest first."""
    found: dict[uuid.UUID, list[ResultOverride]] = {i: [] for i in result_ids}
    for o in db.scalars(
        select(ResultOverride)
        .where(ResultOverride.evaluation_result_id.in_(result_ids))
        .order_by(ResultOverride.created_at.desc(), ResultOverride.id.desc())
    ):
        found[o.evaluation_result_id].append(o)
    return found


def add_override(
    db: Session, project_id: uuid.UUID, result_id: uuid.UUID, status: str, reason: str, author: str
) -> ResultOverride:
    """Shown beside the result, which keeps its own status and score. Release gates do not look at it."""
    result = get_owned(db, EvaluationResult, result_id, project_id)
    require_writable(db, project_id)
    if result.status == "not_applicable":
        raise InvalidInput("This check does not apply to the case, so there is nothing to override")
    db.refresh(result, with_for_update=True)
    earlier = load_overrides(db, [result_id])[result_id]
    if (earlier[0].status if earlier else result.status) == status:
        raise InvalidInput(f"The result already counts as '{status}'")
    made = ResultOverride(
        project_id=project_id,
        evaluation_result_id=result_id,
        status=status,
        reason=redact(reason),
        author=author,
        created_at=func.clock_timestamp(),
    )
    db.add(made)
    db.flush()
    db.refresh(made)
    return made

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from evalforge.api.deps import Db, Reader, Writer
from evalforge.api.paging import Cursor, Limit, Page, newest_first, paginate
from evalforge.api.schemas import (
    AgreementOut,
    FoundDocument,
    OverrideIn,
    OverrideOut,
    RatingOut,
    RatingsIn,
    ReviewItemOut,
    ReviewItemRow,
    ReviewSetIn,
    ReviewSetOut,
    ReviewToolCall,
)
from evalforge.datasets.service import to_case_in
from evalforge.models import Case, ReviewItem, ReviewSet, RunCase
from evalforge.projects import get_owned
from evalforge.reviews.judges import judge_agreement
from evalforge.reviews.service import (
    add_override,
    add_ratings,
    check_reviewer,
    create_review_set,
    finish_review,
    load_ratings,
    progress,
)

router = APIRouter(tags=["reviews"])
Reviewer = Annotated[str, Query(max_length=100)]


def _sets_out(db: Session, rows: list[ReviewSet]) -> list[ReviewSetOut]:
    counts = progress(db, rows)
    return [
        ReviewSetOut(
            id=s.id,
            name=s.name,
            questions=s.questions,
            reviewers=s.reviewers,
            created_at=s.created_at,
            items=counts[s.id][0],
            progress=counts[s.id][1],
            select=s.selection,
            finished_at=s.finished_at,
        )
        for s in rows
    ]


@router.post("/review-sets", status_code=201)
def new_set(body: ReviewSetIn, db: Db, project_id: Writer) -> ReviewSetOut:
    """Collects answers for people to rate, in mixed order. The same answer from two runs is rated once."""
    made = create_review_set(
        db, project_id, body.name, body.questions, body.reviewers, body.run_ids, body.select, body.limit
    )
    return _sets_out(db, [made])[0]


@router.get("/review-sets")
def list_all(db: Db, project_id: Reader, limit: Limit = 50, cursor: Cursor = None) -> Page[ReviewSetOut]:
    """Newest first."""
    query = select(ReviewSet).where(ReviewSet.project_id == project_id)
    rows, after = paginate(db, query, newest_first(ReviewSet), limit, cursor, descending=True)
    return Page(items=_sets_out(db, list(rows)), next_cursor=after)


@router.get("/review-sets/{set_id}")
def detail(set_id: uuid.UUID, db: Db, project_id: Reader) -> ReviewSetOut:
    return _sets_out(db, [get_owned(db, ReviewSet, set_id, project_id)])[0]


@router.get("/review-sets/{set_id}/agreement")
def agreement(set_id: uuid.UUID, db: Db, project_id: Reader) -> AgreementOut:
    """How often each judge agrees with the reviewers. Only answers that every reviewer has rated are used.
    It says nothing about the judges until the review is finished, so that no rating can follow a judge."""
    review = get_owned(db, ReviewSet, set_id, project_id)
    total, done = progress(db, [review])[review.id]
    return AgreementOut(
        set_id=review.id,
        set_name=review.name,
        items=total,
        reviewers=review.reviewers,
        progress=done,
        select=review.selection,
        finished_at=review.finished_at,
        questions=judge_agreement(db, review) if review.finished_at else [],
    )


@router.post("/review-sets/{set_id}/finish")
def finish(set_id: uuid.UUID, db: Db, project_id: Writer) -> ReviewSetOut:
    """Closes the ratings for good and opens the comparison with the judges."""
    return _sets_out(db, [finish_review(db, project_id, set_id)])[0]


@router.get("/review-sets/{set_id}/items")
def items(set_id: uuid.UUID, db: Db, project_id: Reader, reviewer: Reviewer) -> list[ReviewItemRow]:
    """Every answer in the set, in the order to rate them."""
    review = get_owned(db, ReviewSet, set_id, project_id)
    check_reviewer(review, reviewer)
    rows = db.execute(
        select(ReviewItem.id, ReviewItem.position, Case.input)
        .join(RunCase, RunCase.id == ReviewItem.run_case_id)
        .join(Case, Case.id == RunCase.case_pk)
        .where(ReviewItem.set_id == set_id)
        .order_by(ReviewItem.position)
    ).all()
    ratings = load_ratings(db, review, [r.id for r in rows])
    return [
        ReviewItemRow(
            id=r.id,
            position=r.position,
            input=r.input,
            rated=(rated := ratings[r.id].rated_by(reviewer)),
            needs_decision=([] if review.finished_at else ratings[r.id].needs_decision()) if rated else None,
        )
        for r in rows
    ]


@router.get("/review-items/{item_id}")
def item(item_id: uuid.UUID, db: Db, project_id: Reader, reviewer: Reviewer) -> ReviewItemOut:
    """One answer to rate. It leaves out the run, the configuration and the automated scores on purpose, and
    shows other people's ratings only to a reviewer who has rated every question."""
    row = get_owned(db, ReviewItem, item_id, project_id)
    review = db.get_one(ReviewSet, row.set_id)
    check_reviewer(review, reviewer)
    answer = db.get_one(RunCase, row.run_case_id)
    case = to_case_in(db.get_one(Case, answer.case_pk))
    ratings = load_ratings(db, review, [item_id])[item_id]
    rated = ratings.rated_by(reviewer)
    reply = answer.response or {}
    return ReviewItemOut(
        id=row.id,
        set_id=review.id,
        set_name=review.name,
        position=row.position,
        total=db.scalar(select(func.count()).where(ReviewItem.set_id == review.id)) or 0,
        questions=review.questions,
        input=case.input,
        expected_output=case.expected_output,
        reference_context=[FoundDocument(doc_id=d.doc_id, text=d.text) for d in case.reference_context],
        retrieved=[FoundDocument(doc_id=d["doc_id"], text=d["text"]) for d in reply.get("retrieved", [])],
        tool_calls=[ReviewToolCall.model_validate(c) for c in reply.get("tool_calls", [])],
        output=answer.output,
        own=[RatingOut.model_validate(r) for (who, _), r in ratings.newest.items() if who == reviewer],
        others=[RatingOut.model_validate(r) for (who, _), r in ratings.newest.items() if who != reviewer]
        if rated
        else None,
        final=[RatingOut.model_validate(r) for r in ratings.final.values()] if rated else None,
        needs_decision=([] if review.finished_at else ratings.needs_decision()) if rated else None,
        finished=review.finished_at is not None,
    )


@router.post("/review-items/{item_id}/ratings", status_code=201)
def rate(item_id: uuid.UUID, body: RatingsIn, db: Db, project_id: Writer) -> ReviewItemOut:
    """Adds ratings. Earlier ones are kept, and the newest counts. `final` settles a disagreement."""
    add_ratings(db, project_id, item_id, body.reviewer, body.answers, body.note, body.final)
    return item(item_id, db, project_id, body.reviewer)


@router.post("/evaluation-results/{result_id}/overrides", status_code=201)
def override(result_id: uuid.UUID, body: OverrideIn, db: Db, project_id: Writer) -> OverrideOut:
    """Records that a person sees this result differently. The score stays, and gates ignore the override."""
    return OverrideOut.model_validate(
        add_override(db, project_id, result_id, body.status, body.reason, body.author)
    )

import base64
import json
import uuid
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Annotated, Any

from fastapi import Query
from pydantic import BaseModel
from sqlalchemy import Select, tuple_
from sqlalchemy.orm import Session

from evalforge.errors import InvalidInput

Limit = Annotated[int, Query(ge=1, le=200)]
Cursor = Annotated[str | None, Query()]


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None


def newest_first(model: Any) -> list[tuple[Any, Callable[[str], Any]]]:
    """Keys for rows ordered by when they were made. Use with `descending=True`."""
    return [(model.created_at, datetime.fromisoformat), (model.id, uuid.UUID)]


def paginate(
    db: Session,
    query: Select[Any],
    keys: Sequence[tuple[Any, Callable[[str], Any]]],
    limit: int,
    cursor: str | None,
    descending: bool = False,
) -> tuple[Sequence[Any], str | None]:
    """Page by the values of `keys` (column and parser), which together must be unique."""
    columns = [column for column, _ in keys]
    if cursor:
        try:
            values = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")))
            if not all(isinstance(v, str) for v in values):
                raise ValueError("cursor values are text")
            after = [parse(v) for (_, parse), v in zip(keys, values, strict=True)]
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidInput("The cursor is not valid") from exc
        here, there = tuple_(*columns), tuple_(*after)
        query = query.where(here < there if descending else here > there)
    order = [c.desc() for c in columns] if descending else columns
    rows = db.scalars(query.order_by(*order).limit(limit + 1)).all()
    if len(rows) <= limit:
        return rows, None
    last = [str(getattr(rows[limit - 1], column.key)) for column in columns]
    return rows[:limit], base64.urlsafe_b64encode(json.dumps(last).encode()).decode("ascii")

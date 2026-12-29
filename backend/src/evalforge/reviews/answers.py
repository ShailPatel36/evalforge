import uuid
from typing import Any

from evalforge.hashing import content_hash


def answer_hash(case_pk: uuid.UUID, output: str | None, retrieved: list[Any], tool_calls: list[Any]) -> str:
    """Names an answer by what a reviewer sees of it, so the same answer from two runs is rated once."""
    return content_hash([str(case_pk), output, retrieved, tool_calls])

"""Reads cases from JSONL or CSV. Never touches the database, so a preview cannot change data."""

import csv
import io
import json
from collections.abc import Iterator
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from evalforge.storable import is_storable_text

csv.field_size_limit(10 * 1024 * 1024)

Format = Literal["jsonl", "csv"]
_JSON_COLUMNS = {"reference_context", "expected_tool_calls", "metadata"}


class ReferenceDoc(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_id: str
    text: str


class ExpectedToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    arguments: dict[str, Any] = {}


def _unstorable(value: Any) -> bool:
    if isinstance(value, str):
        return not is_storable_text(value)
    if isinstance(value, dict):
        return any(_unstorable(k) or _unstorable(v) for k, v in value.items())
    return isinstance(value, list) and any(_unstorable(v) for v in value)


class CaseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1, max_length=200, pattern=r"\S")
    input: str = Field(min_length=1)
    expected_output: str | None = None
    reference_context: list[ReferenceDoc] = []
    expected_tool_calls: list[ExpectedToolCall] | None = None
    tags: list[str] = []
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    metadata: dict[str, Any] = {}

    @model_validator(mode="before")
    @classmethod
    def _can_be_stored(cls, data: Any) -> Any:
        if _unstorable(data):
            raise ValueError("contains a NUL or broken Unicode character, which cannot be stored")
        return data


class RowError(BaseModel):
    row: int  # JSONL line or CSV data row, from 1; 0 means the whole file
    field: str | None
    message: str


class ImportPreview(BaseModel):
    valid: list[CaseIn] = []
    errors: list[RowError] = []
    duplicates: list[str] = []


class _BadRow(Exception):
    def __init__(self, field: str | None, message: str) -> None:
        self.field, self.message = field, message


def _jsonl_rows(text: str) -> Iterator[tuple[int, Any]]:
    # Not splitlines(): it also splits on characters that are legal inside a JSON string.
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            yield number, json.loads(line)
        except (ValueError, RecursionError) as exc:
            yield number, _BadRow(None, f"Not valid JSON: {exc}")


def _csv_value(column: str, cell: str) -> Any:
    if column in _JSON_COLUMNS or (column == "tags" and cell.lstrip().startswith("[")):
        try:
            return json.loads(cell)
        except (ValueError, RecursionError) as exc:
            raise _BadRow(column, f"Not valid JSON: {exc}") from exc
    if column == "tags":
        return [t.strip() for t in cell.split("|") if t.strip()]
    return cell


def _csv_rows(text: str) -> Iterator[tuple[int, Any]]:
    reader = csv.DictReader(io.StringIO(text, newline=""))
    number = 0
    try:
        for number, row in enumerate(reader, start=1):
            cells = [c for v in row.values() for c in (v if isinstance(v, list) else [v])]
            if not any(c and c.strip() for c in cells):
                continue  # Excel often leaves rows of only commas at the end
            if None in row:
                yield number, _BadRow(None, "More cells than the header has columns")
                continue
            try:
                yield number, {k.strip(): _csv_value(k.strip(), v) for k, v in row.items() if v}
            except _BadRow as bad:
                yield number, bad
    except csv.Error as exc:
        yield number + 1, _BadRow(None, f"Not valid CSV: {exc}")


def parse_cases(data: bytes, fmt: Format) -> ImportPreview:
    preview = ImportPreview()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        preview.errors.append(RowError(row=0, field=None, message="The file is not UTF-8 text"))
        return preview

    seen: set[str] = set()
    empty = True
    for number, raw in _jsonl_rows(text) if fmt == "jsonl" else _csv_rows(text):
        empty = False
        if isinstance(raw, _BadRow):
            preview.errors.append(RowError(row=number, field=raw.field, message=raw.message))
            continue
        try:
            case = CaseIn.model_validate(raw)
        except ValidationError as exc:
            for err in exc.errors():
                field = ".".join(str(p) for p in err["loc"]) or None
                preview.errors.append(RowError(row=number, field=field, message=err["msg"]))
            continue
        if case.case_id in seen:
            if case.case_id not in preview.duplicates:
                preview.duplicates.append(case.case_id)
            continue
        seen.add(case.case_id)
        preview.valid.append(case)
    if empty:
        preview.errors.append(RowError(row=0, field=None, message="The file has no cases"))
    return preview

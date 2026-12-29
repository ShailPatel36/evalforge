import uuid
from typing import Annotated

from fastapi import APIRouter, File, UploadFile
from sqlalchemy import any_, func, literal, select

from evalforge.api.deps import Db, Reader, Writer
from evalforge.api.paging import Cursor, Limit, Page, paginate
from evalforge.api.schemas import CasePage, DatasetIn, DatasetOut, VersionDetail, VersionIn, VersionOut
from evalforge.datasets.importer import CaseIn, Format, ImportPreview, parse_cases
from evalforge.datasets.service import (
    add_case,
    clone_version,
    create_dataset,
    create_version,
    publish_version,
    to_case_in,
)
from evalforge.errors import InvalidInput
from evalforge.models import Case, Dataset, DatasetVersion
from evalforge.projects import get_owned
from evalforge.proposals import lineage

router = APIRouter(tags=["datasets"])
_FORMATS: dict[str, Format] = {"jsonl": "jsonl", "ndjson": "jsonl", "csv": "csv"}


@router.post("/datasets", status_code=201)
def create(body: DatasetIn, db: Db, project_id: Writer) -> DatasetOut:
    dataset = create_dataset(db, project_id, body.name)
    return DatasetOut(id=dataset.id, name=dataset.name, created_at=dataset.created_at)


@router.get("/datasets")
def list_all(
    db: Db, project_id: Reader, name: str | None = None, limit: Limit = 50, cursor: Cursor = None
) -> Page[DatasetOut]:
    query = select(Dataset).where(Dataset.project_id == project_id)
    if name is not None:
        query = query.where(Dataset.name == name)
    rows, after = paginate(db, query, [(Dataset.name, str)], limit, cursor)
    versions: dict[uuid.UUID, list[VersionOut]] = {}
    for v in db.scalars(
        select(DatasetVersion)
        .where(DatasetVersion.dataset_id.in_([r.id for r in rows]))
        .order_by(DatasetVersion.number)
    ):
        versions.setdefault(v.dataset_id, []).append(VersionOut.model_validate(v))
    items = [
        DatasetOut(id=r.id, name=r.name, created_at=r.created_at, versions=versions.get(r.id, []))
        for r in rows
    ]
    return Page(items=items, next_cursor=after)


@router.post("/datasets/{dataset_id}/import-preview")
def preview(
    dataset_id: uuid.UUID, file: Annotated[UploadFile, File()], db: Db, project_id: Writer
) -> ImportPreview:
    """Check a file without saving anything. Send the valid cases on to /versions."""
    get_owned(db, Dataset, dataset_id, project_id)
    fmt = _FORMATS.get((file.filename or "").rpartition(".")[2].lower())
    if fmt is None:
        raise InvalidInput("Upload a .jsonl or .csv file")
    return parse_cases(file.file.read(), fmt)


@router.post("/datasets/{dataset_id}/versions", status_code=201)
def new_version(dataset_id: uuid.UUID, body: VersionIn, db: Db, project_id: Writer) -> VersionOut:
    get_owned(db, Dataset, dataset_id, project_id)
    return VersionOut.model_validate(create_version(db, dataset_id, body.split, body.cases))


@router.get("/dataset-versions/{version_id}")
def version_detail(version_id: uuid.UUID, db: Db, project_id: Reader) -> VersionDetail:
    version = VersionOut.model_validate(get_owned(db, DatasetVersion, version_id, project_id))
    return VersionDetail(**version.model_dump(), dataset_name=db.get_one(Dataset, version.dataset_id).name)


@router.get("/dataset-versions/{version_id}/cases")
def version_cases(
    version_id: uuid.UUID,
    db: Db,
    project_id: Reader,
    tag: str | None = None,
    limit: Limit = 50,
    cursor: Cursor = None,
) -> CasePage:
    version = get_owned(db, DatasetVersion, version_id, project_id)
    query = select(Case).where(Case.version_id == version_id)
    if tag:
        query = query.where(literal(tag) == any_(Case.tags))
    matched = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows, after = paginate(db, query, [(Case.case_id, str)], limit, cursor)
    items = [to_case_in(r) for r in rows]
    return CasePage(
        items=items,
        next_cursor=after,
        matched=matched,
        total=version.case_count,
        lineage=lineage(db, version.dataset_id, items),
    )


@router.post("/dataset-versions/{version_id}/cases", status_code=201)
def new_case(version_id: uuid.UUID, body: CaseIn, db: Db, project_id: Writer) -> VersionOut:
    get_owned(db, DatasetVersion, version_id, project_id)
    return VersionOut.model_validate(add_case(db, version_id, body))


@router.post("/dataset-versions/{version_id}/publish")
def publish(version_id: uuid.UUID, db: Db, project_id: Writer) -> VersionOut:
    get_owned(db, DatasetVersion, version_id, project_id)
    return VersionOut.model_validate(publish_version(db, version_id))


@router.post("/dataset-versions/{version_id}/clone", status_code=201)
def clone(version_id: uuid.UUID, db: Db, project_id: Writer) -> VersionOut:
    get_owned(db, DatasetVersion, version_id, project_id)
    return VersionOut.model_validate(clone_version(db, version_id))

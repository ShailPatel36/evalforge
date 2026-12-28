import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from evalforge.datasets.importer import CaseIn
from evalforge.errors import Conflict, InvalidInput, NotFound
from evalforge.hashing import content_hash
from evalforge.models import Case, Dataset, DatasetVersion
from evalforge.projects import get_owned, require_writable


def to_case_in(row: Case) -> CaseIn:
    return CaseIn.model_validate(
        {name: getattr(row, "meta" if name == "metadata" else name) for name in CaseIn.model_fields}
    )


def _to_row(version: DatasetVersion, case: CaseIn) -> Case:
    values = case.model_dump(mode="json")
    values["meta"] = values.pop("metadata")
    return Case(project_id=version.project_id, version_id=version.id, **values)


def _hash(cases: Sequence[CaseIn]) -> str:
    return content_hash([c.model_dump(mode="json") for c in sorted(cases, key=lambda c: c.case_id)])


def version_cases(db: Session, version_id: uuid.UUID) -> list[CaseIn]:
    rows = db.scalars(select(Case).where(Case.version_id == version_id).order_by(Case.case_id))
    return [to_case_in(r) for r in rows]


def create_dataset(db: Session, project_id: uuid.UUID, name: str) -> Dataset:
    require_writable(db, project_id)
    if db.scalar(select(Dataset.id).where(Dataset.project_id == project_id, Dataset.name == name)):
        raise Conflict(f"A dataset named '{name}' already exists")
    dataset = Dataset(project_id=project_id, name=name)
    db.add(dataset)
    db.flush()
    return dataset


def create_version(db: Session, dataset_id: uuid.UUID, split: str, cases: Sequence[CaseIn]) -> DatasetVersion:
    # The row lock makes two simultaneous imports take different version numbers.
    dataset = db.scalars(select(Dataset).where(Dataset.id == dataset_id).with_for_update()).one_or_none()
    if dataset is None:
        raise NotFound("Dataset not found")
    require_writable(db, dataset.project_id)
    if len({c.case_id for c in cases}) != len(cases):
        raise InvalidInput("Case IDs must be unique within a version")
    latest = db.scalar(select(func.max(DatasetVersion.number)).where(DatasetVersion.dataset_id == dataset_id))
    version = DatasetVersion(
        project_id=dataset.project_id,
        dataset_id=dataset_id,
        number=(latest or 0) + 1,
        split=split,
        content_hash=_hash(cases),
        case_count=len(cases),
    )
    db.add(version)
    db.flush()
    db.add_all(_to_row(version, c) for c in cases)
    db.flush()
    return version


def _editable(db: Session, version_id: uuid.UUID) -> DatasetVersion:
    version = db.scalars(
        select(DatasetVersion).where(DatasetVersion.id == version_id).with_for_update()
    ).one_or_none()
    if version is None:
        raise NotFound("DatasetVersion not found")
    require_writable(db, version.project_id)
    if version.status == "published":
        raise Conflict("This version is published and cannot change. Clone it to make edits.")
    return version


def add_case(db: Session, version_id: uuid.UUID, case: CaseIn) -> DatasetVersion:
    version = _editable(db, version_id)
    cases = version_cases(db, version_id)
    if any(c.case_id == case.case_id for c in cases):
        raise Conflict(f"Case '{case.case_id}' already exists in this version")
    db.add(_to_row(version, case))
    version.content_hash = _hash([*cases, case])
    version.case_count = len(cases) + 1
    db.flush()
    return version


def publish_version(db: Session, version_id: uuid.UUID) -> DatasetVersion:
    version = _editable(db, version_id)
    if version.case_count == 0:
        raise InvalidInput("A version needs at least one case before it can be published")
    version.status = "published"
    db.flush()
    return version


def clone_version(db: Session, version_id: uuid.UUID) -> DatasetVersion:
    source = get_owned(db, DatasetVersion, version_id)
    return create_version(db, source.dataset_id, source.split, version_cases(db, version_id))

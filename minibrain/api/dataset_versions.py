from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from minibrain import provision
from minibrain.api.access import admin, builder
from minibrain.api.data import (
    LABEL_COUNTS,
    MORE_ROWS,
    OVER_LIMIT,
    PREVIEW_ROWS,
    TRANSCRIPT_ROWS,
    chat_example,
    column_change_info,
    viewpoint,
)
from minibrain.api.deps import SessionDep, SettingsDep, StoreDep
from minibrain.api.names_models import names_status
from minibrain.api.schemas import (
    ChangeCounts,
    ChangedRowInfo,
    CheckName,
    ColumnChangeInfo,
    ColumnInfo,
    DamagedArtifactInfo,
    DataSettings,
    DataSettingsUpdate,
    DatasetVersionDiff,
    DatasetVersionDiffRows,
    DatasetVersionInfo,
    DatasetVersionIntegrity,
    DatasetVersionRequest,
    DatasetVersionRows,
    DatasetVersionStats,
    DismissRequest,
    LabelCount,
    LabelShiftInfo,
    PreviewRow,
    QualityInfo,
    TranscriptInfo,
    TranscriptsInfo,
)
from minibrain.api.sorting import FILTER_VALUES
from minibrain.api.views import (
    dataset_version_info,
    sample_of,
)
from minibrain.data.dataset_versions import (
    cleanup,
    take_version,
    versions_of,
)
from minibrain.data.diff import CHANGE_KINDS, ChangeKind, changed_rows, compare
from minibrain.data.limits import DataLimits, load_limits, save_limits
from minibrain.data.repair import Integrity, checked_integrity, repair_dataset_version
from minibrain.data.schema_changes import (
    column_changes,
    usage_of,
)
from minibrain.data.shared import (
    get_dataset,
)
from minibrain.data.sources import (
    saved_quality,
    saved_rows,
)
from minibrain.data.transcripts import SHOWN, transcripts
from minibrain.registry.files import dataset_version_location
from minibrain.registry.models import DatasetVersion
from minibrain.registry.service import NotFoundError
from minibrain.settings import Settings

router = APIRouter(prefix="/api")

DIFF_ROWS = 50
DAMAGED: dict[int | str, dict[str, Any]] = {
    409: {"model": DamagedArtifactInfo, "description": "The version's file failed its integrity check."}
}


@router.get("/datasets/{slug}/versions", dependencies=[Depends(builder)], summary="List a dataset's versions")
def list_dataset_versions(slug: str, session: SessionDep) -> list[DatasetVersionInfo]:
    return [
        dataset_version_info(dataset_version, samples=True)
        for dataset_version in versions_of(get_dataset(session, slug))
    ]


@router.post(
    "/datasets/{slug}/versions",
    status_code=201,
    responses=OVER_LIMIT,
    dependencies=[Depends(builder)],
    summary="Save a dataset version",
    description="Refused with 409 and the row counts when the query returns more rows than the limit; send a sample "
    "to save a random sample instead. A sample is audited as dataset.sample, and a full version that follows a "
    "sample as dataset.full.",
)
def save_dataset_version(
    slug: str, session: SessionDep, settings: SettingsDep, body: DatasetVersionRequest | None = None
) -> DatasetVersionInfo:
    request = body or DatasetVersionRequest()
    dataset_version = take_version(session, settings, get_dataset(session, slug), sample_of(request.sample))
    cleanup(session, settings)
    session.commit()
    return dataset_version_info(dataset_version, samples=True)


def get_dataset_version(session: Session, dataset_version_id: int) -> DatasetVersion:
    found = session.get(DatasetVersion, dataset_version_id)
    if found is None:
        raise NotFoundError(f"no dataset version {dataset_version_id}")
    return found


def integrity_info(found: Integrity) -> DatasetVersionIntegrity:
    return DatasetVersionIntegrity(
        artifact=found.artifact,
        intact=found.intact,
        detail=found.detail,
        repaired=found.repaired,
        repairable=found.repairable,
    )


@router.post(
    "/dataset-versions/{dataset_version_id}/verify",
    dependencies=[Depends(builder)],
    summary="Check a dataset version's file against its SHA-256",
    description="Reads the whole file and hashes it. A damaged or missing file answers intact false, with whether "
    "repair can rebuild it from its sources.",
)
def verify_dataset_version(
    dataset_version_id: int, session: SessionDep, settings: SettingsDep
) -> DatasetVersionIntegrity:
    found = get_dataset_version(session, dataset_version_id)
    return integrity_info(checked_integrity(session, settings, found))


@router.post(
    "/dataset-versions/{dataset_version_id}/repair",
    dependencies=[Depends(builder)],
    summary="Repair a dataset version whose file failed its SHA-256 check",
    description="Saves the version's file again from the sources, query, sample and steps it recorded, and keeps it "
    "only when the rows hash to the version's SHA-256. Refused with 409 and the reason when it cannot be rebuilt: a "
    "source is gone, changed or unreachable, the dataset was deleted, or the rows come out different. A version "
    "whose file is intact is left as it is. Audited as dataset.repair.",
)
def repair_dataset_version_file(
    dataset_version_id: int, session: SessionDep, settings: SettingsDep
) -> DatasetVersionIntegrity:
    found = repair_dataset_version(session, settings, get_dataset_version(session, dataset_version_id))
    session.commit()
    return integrity_info(found)


@router.get(
    "/dataset-versions/{dataset_version_id}/stats",
    responses=DAMAGED,
    dependencies=[Depends(builder)],
    summary="Describe the rows a dataset version holds",
    description="Row, empty and duplicate counts and rows per label of the saved rows, the ones a model trains on.",
)
def dataset_version_stats(dataset_version_id: int, session: SessionDep, store: StoreDep) -> DatasetVersionStats:
    found = get_dataset_version(session, dataset_version_id)
    quality, counts = saved_quality(dataset_version_location(session, store, found), LABEL_COUNTS)
    return DatasetVersionStats(
        quality=QualityInfo.model_validate(quality, from_attributes=True),
        label_counts=[LabelCount(label=label, rows=size) for label, size in counts],
    )


@router.get(
    "/dataset-versions/{dataset_version_id}/rows",
    responses=DAMAGED,
    dependencies=[Depends(builder)],
    summary="Read the rows a dataset version holds",
    description="A page of the saved rows in stored order, with the column types and one training example.",
)
def dataset_version_rows(
    dataset_version_id: int,
    session: SessionDep,
    store: StoreDep,
    rows: int = Query(PREVIEW_ROWS, ge=1, le=MORE_ROWS),
    offset: int = Query(0, ge=0),
) -> DatasetVersionRows:
    found = get_dataset_version(session, dataset_version_id)
    saved = saved_rows(dataset_version_location(session, store, found), offset, rows)
    return DatasetVersionRows(
        columns=[ColumnInfo(name=name, type=kind) for name, kind in saved.columns],
        rows=[PreviewRow(input=text, label=expected) for _, text, expected in saved.rows],
        total=saved.total,
        offset=offset,
        example=chat_example(*saved.example),
    )


@router.get(
    "/dataset-versions/{dataset_version_id}/transcripts",
    responses=DAMAGED,
    dependencies=[Depends(builder)],
    summary="Show a dataset version's examples as training chats",
    description=f"The first {SHOWN} saved examples as the chat a model trains on, after the version's built-in "
    "steps: the system prompt of the model (or preset) first, then the turns and the answer.",
)
def dataset_version_transcripts(
    dataset_version_id: int,
    session: SessionDep,
    store: StoreDep,
    preset: str | None = Query(None, max_length=64),
    model: str | None = Query(None, max_length=200),
) -> TranscriptsInfo:
    found = get_dataset_version(session, dataset_version_id)
    saved = saved_rows(dataset_version_location(session, store, found), 0, TRANSCRIPT_ROWS)
    view = viewpoint(session, saved.rows, preset, model, found.dataset)
    return TranscriptsInfo(
        rows=len(saved.rows),
        preset=view.preset,
        model=view.model,
        system=view.instructions,
        transcripts=[
            TranscriptInfo.model_validate({"messages": item.messages, "changed_by": []})
            for item in transcripts(saved.rows, view)
        ],
    )


@router.get(
    "/dataset-versions/{dataset_version_id}/diff/{other_id}",
    responses=DAMAGED,
    dependencies=[Depends(builder)],
    summary="Compare two dataset versions",
    description="Rows added, removed, relabelled and unchanged, and rows per label in each. Rows match by their "
    "input after trimming spaces; rows with an empty input or label are left out.",
)
def diff_dataset_versions(
    dataset_version_id: int, other_id: int, session: SessionDep, store: StoreDep
) -> DatasetVersionDiff:
    before, after = get_dataset_version(session, dataset_version_id), get_dataset_version(session, other_id)
    found = compare(dataset_version_location(session, store, before), dataset_version_location(session, store, after))
    return DatasetVersionDiff(
        before=dataset_version_info(before),
        after=dataset_version_info(after),
        added=found.added,
        removed=found.removed,
        relabelled=found.relabelled,
        unchanged=found.unchanged,
        labels=[LabelShiftInfo(label=item.label, before=item.before, after=item.after) for item in found.labels],
        columns=version_columns(before, after),
    )


def version_columns(before: DatasetVersion, after: DatasetVersion) -> list[ColumnChangeInfo] | None:
    if not before.source_columns or not after.source_columns:
        return None
    usage = usage_of(after.sql, None)
    return [column_change_info(change) for change in column_changes(before.source_columns, after.source_columns, usage)]


@router.get(
    "/dataset-versions/{dataset_version_id}/diff/{other_id}/rows",
    responses=DAMAGED,
    dependencies=[Depends(builder)],
    summary="Page the rows that changed between two dataset versions",
    description="Added, removed and relabelled rows, in that order and then by input. `change` keeps some kinds, "
    "`search` keeps rows whose input or labels contain it, ignoring case; the counts per kind follow the search.",
)
def diff_dataset_version_rows(
    dataset_version_id: int,
    other_id: int,
    session: SessionDep,
    store: StoreDep,
    change: Annotated[list[ChangeKind] | None, Query(max_length=FILTER_VALUES)] = None,
    search: str = Query("", max_length=200),
    offset: int = Query(0, ge=0),
    rows: int = Query(DIFF_ROWS, ge=1, le=MORE_ROWS),
) -> DatasetVersionDiffRows:
    before, after = get_dataset_version(session, dataset_version_id), get_dataset_version(session, other_id)
    found = changed_rows(
        dataset_version_location(session, store, before),
        dataset_version_location(session, store, after),
        kinds=change or CHANGE_KINDS,
        search=search,
        offset=offset,
        limit=rows,
    )
    return DatasetVersionDiffRows(
        rows=[ChangedRowInfo.model_validate(item, from_attributes=True) for item in found.rows],
        total=found.total,
        offset=offset,
        counts=ChangeCounts.model_validate(found.counts),
    )


def data_settings(session: Session, settings: Settings, limits: DataLimits) -> DataSettings:
    locked = provision.provided("data").sources
    names = names_status(session, settings)
    return DataSettings.model_validate(
        asdict(limits) | {"checks_off": list(limits.checks_off), "locked": locked, "names": names}
    )


@router.put(
    "/datasets/{slug}/checks/{check}/dismissal",
    status_code=204,
    dependencies=[Depends(builder)],
    summary="Dismiss a data check",
)
def dismiss_check(slug: str, check: CheckName, body: DismissRequest, session: SessionDep) -> None:
    dataset = get_dataset(session, slug)
    dataset.dismissed = (dataset.dismissed or {}) | {check: body.signature}
    session.commit()


@router.delete(
    "/datasets/{slug}/checks/{check}/dismissal",
    status_code=204,
    dependencies=[Depends(builder)],
    summary="Restore a dismissed data check",
)
def restore_check(slug: str, check: CheckName, session: SessionDep) -> None:
    dataset = get_dataset(session, slug)
    dataset.dismissed = {name: value for name, value in (dataset.dismissed or {}).items() if name != check} or None
    session.commit()


@router.get("/settings/data", dependencies=[Depends(builder)], summary="Read data settings")
def read_data_settings(session: SessionDep, settings: SettingsDep) -> DataSettings:
    return data_settings(session, settings, load_limits(session))


@router.put("/settings/data", dependencies=[Depends(admin)], summary="Change data settings")
def update_data_settings(body: DataSettingsUpdate, session: SessionDep, settings: SettingsDep) -> DataSettings:
    limits = save_limits(session, body.model_dump(exclude_none=True))
    cleanup(session, settings)
    session.commit()
    return data_settings(session, settings, limits)

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from minibrain.api.access import builder
from minibrain.api.data import dataset_summary
from minibrain.api.deps import SessionDep, SettingsDep, StoreDep
from minibrain.api.schemas import (
    DatasetFolderChoice,
    DatasetFolderCreate,
    DatasetFolderInfo,
    DatasetFolderParent,
    DatasetFolderRename,
    DatasetSummary,
)
from minibrain.auth.identity import current_actor
from minibrain.data.dataset_folders import (
    create_folder,
    delete_folder,
    folder_or_root,
    get_folder,
    list_folders,
    move_dataset,
    move_folder,
    path_of,
    rename_folder,
)
from minibrain.data.dataset_versions import cleanup
from minibrain.data.demo_data import demo_folder_id
from minibrain.data.shared import get_dataset
from minibrain.registry.models import AuditEvent, DatasetFolder

router = APIRouter(prefix="/api")


def folder_info(folder: DatasetFolder, demo_id: int | None = None) -> DatasetFolderInfo:
    demo = folder.id == demo_id
    return DatasetFolderInfo(
        id=folder.id, name=folder.name, parent_id=folder.parent_id, created_at=folder.created_at, demo=demo
    )


def audit(session: Session, action: str, target: str, detail: dict[str, Any]) -> None:
    session.add(AuditEvent(actor=current_actor(), action=action, target=target, detail=detail))


def folder_target(folder: DatasetFolder) -> str:
    return f"dataset_folder:{folder.id}"


@router.get("/dataset-folders", dependencies=[Depends(builder)], summary="List dataset folders")
def read_folders(session: SessionDep) -> list[DatasetFolderInfo]:
    demo_id = demo_folder_id(session)
    return [folder_info(folder, demo_id) for folder in list_folders(session)]


@router.post("/dataset-folders", status_code=201, dependencies=[Depends(builder)], summary="Add a dataset folder")
def add_folder(body: DatasetFolderCreate, session: SessionDep) -> DatasetFolderInfo:
    folder = create_folder(session, body.name, body.parent_id)
    detail = {"name": folder.name, "path": path_of(session, folder)}
    audit(session, "dataset_folder.create", folder_target(folder), detail)
    session.commit()
    return folder_info(folder, demo_folder_id(session))


@router.patch("/dataset-folders/{folder_id}", dependencies=[Depends(builder)], summary="Rename a dataset folder")
def rename(folder_id: int, body: DatasetFolderRename, session: SessionDep) -> DatasetFolderInfo:
    folder = get_folder(session, folder_id)
    before = folder.name
    rename_folder(session, folder, body.name)
    if folder.name != before:
        detail = {"name": folder.name, "from": before, "to": folder.name}
        audit(session, "dataset_folder.rename", folder_target(folder), detail)
    session.commit()
    return folder_info(folder, demo_folder_id(session))


@router.put("/dataset-folders/{folder_id}/parent", dependencies=[Depends(builder)], summary="Move a dataset folder")
def move(folder_id: int, body: DatasetFolderParent, session: SessionDep) -> DatasetFolderInfo:
    folder = get_folder(session, folder_id)
    if body.parent_id != folder.parent_id:
        before = path_of(session, folder)
        move_folder(session, folder, body.parent_id)
        detail = {"name": folder.name, "from": before, "to": path_of(session, folder)}
        audit(session, "dataset_folder.move", folder_target(folder), detail)
    session.commit()
    return folder_info(folder, demo_folder_id(session))


@router.delete(
    "/dataset-folders/{folder_id}",
    status_code=204,
    dependencies=[Depends(builder)],
    summary="Delete a dataset folder and everything in it",
    description="Deletes its folders and datasets too. Refused with 409 while a model uses a dataset inside.",
)
def remove(folder_id: int, session: SessionDep, settings: SettingsDep) -> None:
    folder = get_folder(session, folder_id)
    target, name, path = folder_target(folder), folder.name, path_of(session, folder)
    removal = delete_folder(session, folder)
    detail: dict[str, Any] = {"name": name, "path": path, "folders": removal.folders, "datasets": removal.datasets}
    audit(session, "dataset_folder.delete", target, detail)
    cleanup(session, settings)
    session.commit()


@router.put("/datasets/{slug}/folder", dependencies=[Depends(builder)], summary="Move a dataset into a folder")
def place_dataset(
    slug: str, body: DatasetFolderChoice, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> DatasetSummary:
    dataset = get_dataset(session, slug)
    if body.folder_id != dataset.folder_id:
        before = path_of(session, folder_or_root(session, dataset.folder_id))
        move_dataset(session, dataset, body.folder_id)
        detail = {"name": dataset.name, "from": before, "to": path_of(session, folder_or_root(session, body.folder_id))}
        audit(session, "dataset.move", f"dataset:{dataset.slug}", detail)
    session.commit()
    return dataset_summary(settings, store, dataset)

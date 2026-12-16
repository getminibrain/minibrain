from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from minibrain.api.access import builder
from minibrain.api.deps import LocalNodeDep, QueueDep, SessionDep, SettingsDep, StoreDep
from minibrain.api.document_access import reads_kept
from minibrain.model_file.advance import RunRequest, RunStep, advance
from minibrain.model_file.apply import apply_file
from minibrain.model_file.export import model_file
from minibrain.model_file.spec import FILE_NAME, ModelFileSpec, render
from minibrain.registry.service import ConflictError, get_model, latest_dataset_version

router = APIRouter(prefix="/api/models")

APPLY_HELP = (
    "Creates the model from the file when no model has this API name, else changes what differs: name, "
    "description, tags, task and answers, instructions, graders, judge, the data's query or columns, the test "
    "examples (when the file lists them) and the target, which is the deploy rule. It then saves a dataset "
    "version, a new one only when the rows changed. A file with no changes changes nothing."
)
RUN_HELP = (
    "One step of minibrain run, safe to repeat: it finds or starts the prompt-only baseline on the newest data, "
    "and when that misses the target, finds or starts a training run with the recipe. Send back the "
    "dataset_version_id, baseline and trained of the step before to follow the same versions."
)


class FileApplied(BaseModel):
    model: str = Field(description="The model's API name.")
    name: str
    created: bool
    changes: list[str] = Field(description="What changed, in words; empty when the model already matched the file.")
    dataset_version: int | None = Field(description="The number of the dataset version the model now trains on.")


def exported(session: Session, name: str) -> ModelFileSpec:
    model = get_model(session, name)
    return model_file(session, model, reads_kept(session, model.id))


@router.get("/{name}/file", dependencies=[Depends(builder)], summary="Read a custom model as a model file")
def read_file(name: str, session: SessionDep) -> ModelFileSpec:
    return exported(session, name)


@router.get(
    f"/{{name}}/{FILE_NAME}",
    response_class=Response,
    dependencies=[Depends(builder)],
    summary="Download a custom model as model.yaml",
)
def download_file(name: str, session: SessionDep) -> Response:
    text = render(exported(session, name))
    headers = {"Content-Disposition": f'attachment; filename="{FILE_NAME}"'}
    return Response(content=text.encode(), media_type="application/yaml", headers=headers)


@router.put(
    "/{name}/file",
    dependencies=[Depends(builder)],
    summary="Create or change a custom model from a model file",
    description=APPLY_HELP,
)
def put_file(
    name: str,
    body: ModelFileSpec,
    session: SessionDep,
    settings: SettingsDep,
    store: StoreDep,
    queue: QueueDep,
    breaking: bool = False,
) -> FileApplied:
    if body.address != name:
        raise ConflictError(f"the file is for {body.address}, not {name}")
    applied = apply_file(session, settings, store, queue, body, breaking)
    model = applied.model
    current = latest_dataset_version(model)
    return FileApplied(
        model=model.slug,
        name=model.name,
        created=applied.created,
        changes=applied.changes,
        dataset_version=current.number if current is not None else None,
    )


@router.post(
    "/{name}/run",
    dependencies=[Depends(builder)],
    summary="Take the next step of minibrain run",
    description=RUN_HELP,
)
def run_step(
    name: str,
    body: RunRequest,
    session: SessionDep,
    settings: SettingsDep,
    store: StoreDep,
    node: LocalNodeDep,
) -> RunStep:
    return advance(session, settings, store, node, get_model(session, name), body)

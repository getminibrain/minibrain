from fastapi import APIRouter, Depends

from minibrain.api.access import sees_rows, viewer
from minibrain.api.deps import SessionDep, StoreDep
from minibrain.api.schemas import PassageTitle, PromptLayout, PromptLayoutChange
from minibrain.registry.service import get_model, get_version
from minibrain.tasks.layout import changed_parts, earlier_version, request_body, version_layout

router = APIRouter(prefix="/api")


@router.get(
    "/models/{name}/versions/{number}/prompt-layout",
    dependencies=[Depends(viewer)],
    summary="Show how a version read the passages in its data",
    description="For a version whose data carries passages (a dataset's Context columns), the prompt as the trainer "
    "built it: the system prompt minibrain adds, the user message with the question and numbered passages, and a "
    "POST /v1/chat/completions body that sends passages the same way. Read from the version's own dataset version "
    "with the trainer's code, and compared with the version before.",
)
def prompt_layout(name: str, number: int, session: SessionDep, store: StoreDep) -> PromptLayout:
    model = get_model(session, name)
    version = get_version(model, number)
    found = version_layout(session, store, version)
    if found is None:
        return PromptLayout(number=number, passages=False)
    earlier = earlier_version(version)
    parts = changed_parts(found, version_layout(session, store, earlier)) if earlier is not None else []
    titles = [PassageTitle(title=title, passages=count) for title, count in found.titles] if sees_rows() else []
    return PromptLayout(
        number=number,
        passages=True,
        system=found.system,
        shots=found.shots,
        message=found.message,
        fewest=found.fewest,
        most=found.most,
        titles=titles,
        request=request_body(f"{model.slug}@{number}", found.message),
        changed=PromptLayoutChange(number=earlier.number, parts=parts) if earlier is not None and parts else None,
    )

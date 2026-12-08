from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal

import mcp_types as types
from pydantic import BaseModel, ConfigDict, Field

from minibrain.auth.roles import Role
from minibrain.mcp.calls import Api, ApiRefusal, segment
from minibrain.mcp.views import (
    Json,
    base_view,
    custom_view,
    dataset_row,
    deployment_view,
    job_brief,
    job_view,
    model_row,
    present,
    rows_view,
    run_view,
    version_brief,
    version_view,
)

NAME = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$"
TARGET = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}(@[0-9]{1,6})?$"
COSTLY = "Costly: "

ModelName = Annotated[str, Field(pattern=NAME, description="The model's API name, such as support-triage.")]
VersionNumber = Annotated[int, Field(ge=0, description="A version number; 0 is the untrained baseline.")]
JobStatusName = Literal["queued", "running", "succeeded", "failed", "cancelled"]
JobKindName = Literal[
    "train", "eval", "judge", "general", "download", "import", "verify", "repair", "export", "catalog_sync"
]


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArguments(Arguments):
    pass


class ListModelsArguments(Arguments):
    kind: Literal["custom", "base"] | None = Field(
        default=None, description="custom: your models, with versions and scores. base: the models they build on."
    )


class ModelArguments(Arguments):
    model: ModelName


class VersionArguments(ModelArguments):
    version: VersionNumber


class CompareArguments(ModelArguments):
    version: VersionNumber
    against: int | None = Field(
        default=None, ge=0, description="The version to compare with; the deployed version, else v0, when left out."
    )


class JobsArguments(Arguments):
    model: ModelName | None = None
    status: JobStatusName | None = None
    kind: JobKindName | None = None
    limit: int = Field(default=20, ge=1, le=100)


class JobArguments(Arguments):
    job: int = Field(ge=1, description="The job's number, from list_jobs or a tool that started it.")


class CallArguments(Arguments):
    model: str = Field(pattern=TARGET, description="A deployed model's API name, or name@N for version N.")
    prompt: str = Field(min_length=1, max_length=32_000, description="The user message to answer.")
    max_tokens: int | None = Field(default=None, ge=1, le=4096)


class AddModelArguments(Arguments):
    name: str = Field(min_length=1, max_length=80, description="Display name; the API name is made from it.")
    dataset: str | None = Field(
        default=None,
        pattern=NAME,
        description="The dataset's slug, from list_datasets. Left out, the model starts with no data, and version 0 "
        "is Not scored until a dataset or test examples are added.",
    )
    base_model: str | None = Field(
        default=None, pattern=NAME, description="A base model's key from list_models; the install default if left out."
    )
    preset: Literal["general", "classify", "custom"] | None = Field(
        default=None,
        description="general: a chat assistant answering in free text. classify: answers with one of the labels. "
        "custom: your own output format. Left out, general.",
    )
    labels: list[str] = Field(
        default_factory=list, max_length=200, description="The labels a classify model answers with."
    )
    instructions: str | None = Field(default=None, max_length=32000, description="The model's instructions.")
    description: str = Field(default="", max_length=280)


class TrainArguments(ModelArguments):
    epochs: float | None = Field(default=None, gt=0, le=10, description="Passes over the training rows.")
    max_rows: int | None = Field(default=None, ge=10, description="Train on at most this many rows.")
    from_version: int | None = Field(default=None, ge=0, description="Start from this version's settings.")


class InstructionsArguments(ModelArguments):
    instructions: str = Field(min_length=1, max_length=32000, description="The new instructions to score.")


class DeployArguments(VersionArguments):
    pool: str | None = Field(
        default=None,
        pattern=NAME,
        description="The compute pool; the deployed pool, else where it fits, when left out.",
    )


class RollbackArguments(ModelArguments):
    version: int | None = Field(
        default=None, ge=0, description="The version to go back to; the one deployed before the current, when left out."
    )


Run = Callable[[Api, Any], Awaitable[Any]]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    title: str
    description: str
    arguments: type[Arguments]
    run: Run
    role: Role = Role.VIEWER
    changes: bool = False
    destructive: bool = False
    idempotent: bool = False
    doing: str = ""

    @property
    def costly(self) -> bool:
        return self.description.startswith(COSTLY)

    def tool(self) -> types.Tool:
        hints = types.ToolAnnotations(
            title=self.title,
            read_only_hint=not self.changes,
            destructive_hint=self.destructive if self.changes else None,
            idempotent_hint=self.idempotent if self.changes else None,
            open_world_hint=False,
        )
        schema = self.arguments.model_json_schema()
        schema.pop("title", None)
        return types.Tool(
            name=self.name, title=self.title, description=self.description, input_schema=schema, annotations=hints
        )


def model_path(name: str) -> str:
    return f"/api/models/{segment(name)}"


async def versions_of(api: Api, model: str) -> list[Json]:
    return await api.get(f"{model_path(model)}/versions")


def version_in(versions: list[Json], model: str, number: int) -> Json:
    for version in versions:
        if version["number"] == number:
            return version
    raise ApiRefusal(404, f"{model} has no version {number}")


async def list_models(api: Api, arguments: ListModelsArguments) -> Any:
    params = {"kind": arguments.kind} if arguments.kind else None
    return [model_row(row) for row in await api.get("/api/models", params)]


async def get_model(api: Api, arguments: ModelArguments) -> Any:
    detail = await api.get(model_path(arguments.model))
    if detail.get("kind") != "custom":
        return base_view(detail)
    return custom_view(detail, await versions_of(api, arguments.model))


async def get_version(api: Api, arguments: VersionArguments) -> Any:
    versions = await versions_of(api, arguments.model)
    return version_view(version_in(versions, arguments.model, arguments.version))


def default_other(detail: Json, number: int) -> int:
    current = detail.get("current_version")
    if detail.get("deployed") and current is not None and current != number:
        return current
    if number != 0:
        return 0
    raise ApiRefusal(422, "Name the version to compare v0 with in against")


async def compared_rows(api: Api, model: str, number: int, other: int) -> Json | None:
    try:
        answers = await api.get(f"{model_path(model)}/versions/{number}/answers", {"against": other})
    except ApiRefusal as refusal:
        if refusal.status == 403:
            return None
        raise
    return rows_view(answers)


def changes_between(mine: Json, theirs: Json) -> dict[str, float]:
    own = ((mine.get("held_out") or {}).get("scores")) or {}
    other = ((theirs.get("held_out") or {}).get("scores")) or {}
    return {metric: round(value - other[metric], 6) for metric, value in own.items() if metric in other}


async def compare_versions(api: Api, arguments: CompareArguments) -> Any:
    detail = await api.get(model_path(arguments.model))
    versions = await versions_of(api, arguments.model)
    other = arguments.against if arguments.against is not None else default_other(detail, arguments.version)
    mine = version_view(version_in(versions, arguments.model, arguments.version))
    theirs = version_view(version_in(versions, arguments.model, other))
    return present(
        {
            "model": arguments.model,
            "metric": mine.get("metric"),
            "version": mine,
            "against": theirs,
            "held_out_change": changes_between(mine, theirs),
            "rows": await compared_rows(api, arguments.model, arguments.version, other),
        }
    )


async def list_datasets(api: Api, _arguments: NoArguments) -> Any:
    return [dataset_row(dataset) for dataset in await api.get("/api/datasets")]


async def list_jobs(api: Api, arguments: JobsArguments) -> Any:
    params = {"limit": arguments.limit, "model": arguments.model, "status": arguments.status, "kind": arguments.kind}
    page = await api.get("/api/jobs", {key: value for key, value in params.items() if value is not None})
    return {"total": page.get("total"), "jobs": [job_brief(job) for job in page["items"]]}


async def get_job(api: Api, arguments: JobArguments) -> Any:
    return job_view(await api.get(f"/api/jobs/{arguments.job}"))


async def pause_job(api: Api, arguments: JobArguments) -> Any:
    return run_view(await api.post(f"/api/jobs/{arguments.job}/pause"))


async def resume_job(api: Api, arguments: JobArguments) -> Any:
    return run_view(await api.post(f"/api/jobs/{arguments.job}/resume"))


async def call_model(api: Api, arguments: CallArguments) -> Any:
    body: Json = {"model": arguments.model, "messages": [{"role": "user", "content": arguments.prompt}]}
    if arguments.max_tokens is not None:
        body["max_tokens"] = arguments.max_tokens
    reply = await api.post("/api/playground/chat/completions", body)
    choice = (reply.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    return present(
        {
            "model": reply.get("model"),
            "answer": message.get("content"),
            "refusal": message.get("refusal"),
            "tool_calls": message.get("tool_calls"),
            "finish_reason": choice.get("finish_reason"),
            "usage": reply.get("usage"),
        }
    )


async def add_model(api: Api, arguments: AddModelArguments) -> Any:
    body = arguments.model_dump(exclude_none=True)
    if not body.get("labels"):
        body.pop("labels", None)
    created = await api.post("/api/models", body)
    return custom_view(created, await versions_of(api, created["slug"]))


async def train_model(api: Api, arguments: TrainArguments) -> Any:
    body = {"kind": "lora"} | arguments.model_dump(exclude_none=True, exclude={"model"})
    return version_brief(await api.post(f"{model_path(arguments.model)}/versions", body))


async def try_instructions(api: Api, arguments: InstructionsArguments) -> Any:
    body = {"kind": "prompt", "instructions": arguments.instructions}
    return version_brief(await api.post(f"{model_path(arguments.model)}/versions", body))


async def rescore_model(api: Api, arguments: ModelArguments) -> Any:
    return await api.post(f"{model_path(arguments.model)}/rescore")


async def deploy_version(api: Api, arguments: DeployArguments) -> Any:
    body = {"pool": arguments.pool} if arguments.pool else None
    path = f"{model_path(arguments.model)}/versions/{arguments.version}/promote"
    return deployment_view(await api.post(path, body))


def rollback_target(versions: list[Json], current: int | None) -> int:
    earlier = [item for item in versions if item.get("live_at") is not None and item["number"] != current]
    if not earlier:
        raise ApiRefusal(409, "No other version has been deployed, so there is nothing to roll back to")
    return max(earlier, key=lambda item: item["live_at"])["number"]


async def rollback_model(api: Api, arguments: RollbackArguments) -> Any:
    detail = await api.get(model_path(arguments.model))
    current = detail.get("current_version")
    target = arguments.version
    if target is None:
        target = rollback_target(await versions_of(api, arguments.model), current)
    moved = await api.post(f"{model_path(arguments.model)}/versions/{target}/promote")
    return deployment_view(moved) | {"previous_version": current}


async def undeploy_model(api: Api, arguments: ModelArguments) -> Any:
    return deployment_view(await api.post(f"{model_path(arguments.model)}/deploy", {"deployed": False}))


TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        "list_models",
        "List models",
        "Lists the models on this minibrain install: custom models (yours, with versions, scores and deployment) "
        "and the base models they build on. Use a model's API name with the other tools.",
        ListModelsArguments,
        list_models,
    ),
    ToolSpec(
        "get_model",
        "Read a model",
        "Reads one model: its base, dataset, output format, deploy rule and every version with its held-out score, "
        "status and whether it passes the deploy rule.",
        ModelArguments,
        get_model,
    ),
    ToolSpec(
        "get_version",
        "Read a version's evaluation",
        "Reads one version's evaluation: held-out and test-set scores per metric, latency, the deploy rule's checks, "
        "its training settings and, for Builders, the held-out rows it got wrong.",
        VersionArguments,
        get_version,
    ),
    ToolSpec(
        "compare_versions",
        "Compare two versions",
        "Compares two versions of a model on the same held-out rows: scores side by side, the change per metric and, "
        "for Builders, how many rows got better or worse with examples of the worse ones.",
        CompareArguments,
        compare_versions,
    ),
    ToolSpec(
        "list_datasets",
        "List datasets",
        "Lists the datasets on this install with their rows, held-out splits and the models trained on them. "
        "add_model takes a dataset's slug.",
        NoArguments,
        list_datasets,
        role=Role.BUILDER,
        doing="Listing datasets",
    ),
    ToolSpec(
        "list_jobs",
        "List jobs",
        "Lists recent jobs, newest first: training, scoring, downloads and the rest, with status, progress, score "
        "and error. Filter by model, status or kind.",
        JobsArguments,
        list_jobs,
    ),
    ToolSpec(
        "get_job",
        "Read a job",
        "Reads one job: status, progress, time left, why it waits, its error and its result.",
        JobArguments,
        get_job,
    ),
    ToolSpec(
        "pause_job",
        "Pause a training run",
        "Pauses a training run: a running one saves a checkpoint at its current step, stops and frees its GPU; a "
        "queued one waits. Only training runs pause. Continue it with resume_job.",
        JobArguments,
        pause_job,
        role=Role.BUILDER,
        changes=True,
        doing="Pausing a training run",
    ),
    ToolSpec(
        "resume_job",
        "Resume a paused training run",
        "Queues a paused training run again on the machine that holds its checkpoint, where it continues from that "
        "step. Refused when that machine has left its pool.",
        JobArguments,
        resume_job,
        role=Role.BUILDER,
        changes=True,
        doing="Resuming a training run",
    ),
    ToolSpec(
        "call_model",
        "Call a model",
        "Sends a prompt to a deployed model, or to version N with name@N, and returns its answer. The call runs as "
        "in the Playground, with the model's instructions and output format.",
        CallArguments,
        call_model,
    ),
    ToolSpec(
        "add_model",
        "Add a model",
        f"{COSTLY}adds a custom model on a base, with a dataset or none yet. With a dataset, it starts scoring "
        "version 0 (the base with the model's instructions) on the dataset's held-out rows; on a base still "
        "downloading, once it is here. With no data, version 0 is Not scored until a dataset or test examples are "
        "added, and still deploys under the default deploy rule. A classify model with no data needs its labels.",
        AddModelArguments,
        add_model,
        role=Role.BUILDER,
        changes=True,
        doing="Adding a model",
    ),
    ToolSpec(
        "train_model",
        "Train a new version",
        f"{COSTLY}starts a training run on the model's newest dataset version, using GPU time. The new version is "
        "scored on the same held-out rows when training ends; follow it with get_job.",
        TrainArguments,
        train_model,
        role=Role.BUILDER,
        changes=True,
        doing="Training a version",
    ),
    ToolSpec(
        "try_instructions",
        "Score new instructions",
        f"{COSTLY}adds a prompt-only version with these instructions, saves them as the model's instructions and "
        "scores the version on the held-out rows, without training.",
        InstructionsArguments,
        try_instructions,
        role=Role.BUILDER,
        changes=True,
        doing="Scoring new instructions",
    ),
    ToolSpec(
        "rescore_model",
        "Score every version again",
        f"{COSTLY}scores every ready version again with the model's current graders and judge, so their scores "
        "stay comparable.",
        ModelArguments,
        rescore_model,
        role=Role.BUILDER,
        changes=True,
        doing="Scoring every version again",
    ),
    ToolSpec(
        "deploy_version",
        "Deploy a version",
        "Makes a version the one apps get under the model's API name, and deploys the model if it is not. A "
        "version that was never live must pass the model's deploy rule. Apps get the new answers within seconds.",
        DeployArguments,
        deploy_version,
        role=Role.BUILDER,
        changes=True,
        destructive=True,
        idempotent=True,
        doing="Deploying a version",
    ),
    ToolSpec(
        "rollback_model",
        "Roll back to an earlier version",
        "Deploys the version that was live before the current one, or the version given. Apps get its answers "
        "within seconds.",
        RollbackArguments,
        rollback_model,
        role=Role.BUILDER,
        changes=True,
        destructive=True,
        doing="Rolling back a model",
    ),
    ToolSpec(
        "undeploy_model",
        "Undeploy a model",
        "Stops serving the model: apps calling its API name get 404 until it is deployed again. Its versions, "
        "scores and data stay.",
        ModelArguments,
        undeploy_model,
        role=Role.BUILDER,
        changes=True,
        destructive=True,
        idempotent=True,
        doing="Undeploying a model",
    ),
)

BY_NAME = {spec.name: spec for spec in TOOLS}

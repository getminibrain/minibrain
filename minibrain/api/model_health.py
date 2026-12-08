from dataclasses import dataclass

from sqlalchemy.orm import Session

from minibrain.api.schemas import Health, HealthAction, HealthActionKind
from minibrain.models import hub
from minibrain.models.copies import BUCKET
from minibrain.models.hardware import NodeReport
from minibrain.models.health import (
    CANT_RUN,
    CORRUPT,
    NEEDS_ACCESS,
    NO_MEMORY,
    NO_SPACE,
    OFFLINE,
    SOURCE_GONE,
    base_changed,
    file_states,
    missing_message,
)
from minibrain.models.registry import TRANSFER_KINDS, gguf_file, missing_files, model_folder
from minibrain.models.sources import HUB
from minibrain.policy import load as load_policy
from minibrain.registry.compute import pools
from minibrain.registry.models import (
    ACTIVE_JOB_STATUSES,
    BaseModel,
    BaseModelStatus,
    CatalogVariant,
    Job,
    JobKind,
    JobStatus,
    Model,
    Version,
)
from minibrain.settings import Settings
from minibrain.storage import size_text

LABELS: dict[str, str] = {
    "repair": "Download again",
    "reimport": "Import again",
    "relocate": "Point to new location",
    "remove": "Remove",
    "resume": "Resume",
    "storage": "Free up space",
    "get_access": "Get access",
    "pick_variant": "View details",
    "find_smaller": "Find a smaller model",
    "try_again": "Try again",
    "verify": "Verify files",
    "open_base": "Open base model",
    "retrain": "Train again",
}
STOPPED = (JobStatus.FAILED, JobStatus.CANCELLED)


@dataclass(frozen=True)
class HealthContext:
    settings: Settings
    hub_ok: bool
    engines: frozenset[str] | None = None


def health_context(session: Session, settings: Settings, node: NodeReport | None = None) -> HealthContext:
    policy = load_policy(session)
    hub_ok = not hub.offline() and policy.outbound_allowed(hub.endpoint()) and policy["model_sources"] != "imports"
    if node is None:
        return HealthContext(settings=settings, hub_ok=hub_ok)
    online = [item for pool in pools(session, node) for item in pool.nodes if item.online]
    engines = frozenset(engine for item in online for engine in item.report.engines)
    return HealthContext(settings=settings, hub_ok=hub_ok, engines=engines)


def act(kind: HealthActionKind, label: str | None = None) -> HealthAction:
    return HealthAction(kind=kind, label=label or LABELS[kind])


def repairable(model: BaseModel, context: HealthContext) -> bool:
    return context.hub_ok and bool(model.repo and model.revision and model.files)


def complete_files(model: BaseModel, context: HealthContext) -> int:
    problems = missing_files(context.settings, model)
    return len(model.files) - len(problems)


def noun(job: Job | None, model: BaseModel) -> str:
    if job is None:
        return "Download" if model.source == "download" else "Import"
    if job.kind == JobKind.REPAIR:
        return "Download again" if job.params.get("source") == HUB else "Import again"
    return "Download" if job.kind == JobKind.DOWNLOAD else "Import"


def stopped(model: BaseModel, job: Job | None, context: HealthContext) -> Health:
    cancelled = job is not None and job.status == JobStatus.CANCELLED
    what = noun(job, model)
    error = (job.error if job else None) or model.error
    detail = "It was cancelled before it finished." if cancelled else f"{error or 'It stopped without a message'}."
    done = complete_files(model, context) if job is None or job.kind != JobKind.IMPORT else 0
    resumable = done > 0 and model.status != BaseModelStatus.AVAILABLE
    if resumable:
        detail += f" {done} of {len(model.files)} files are complete and kept; resuming fetches only the rest."
    else:
        detail += " Try again; files already complete are kept."
    actions = [act("resume", "Resume" if resumable or cancelled else "Retry")]
    if model.status == BaseModelStatus.AVAILABLE and what == "Download again":
        actions.append(act("reimport"))
    if model.status != BaseModelStatus.AVAILABLE:
        actions.append(act("remove"))
    label = f"{what} {'cancelled' if cancelled else 'failed'}"
    return Health(state="download_failed", label=label, detail=detail, actions=actions)


def transfer_failure(model: BaseModel, job: Job | None, context: HealthContext) -> Health | None:
    if job is None or job.kind not in TRANSFER_KINDS or job.status not in STOPPED:
        return None
    message = job.error or ""
    installed = model.status == BaseModelStatus.AVAILABLE
    if job.error_code == NEEDS_ACCESS:
        actions = [act("get_access"), act("resume", "Retry")]
        return Health(state="needs_access", label="Needs access", detail=message, actions=actions)
    if job.error_code in (SOURCE_GONE, OFFLINE):
        label = "Can't download again from source" if installed else "Can't download from source"
        others = [act("verify")] if installed else [act("remove")]
        return Health(state="source_gone", label=label, detail=message, actions=[act("reimport"), *others])
    if job.error_code == NO_SPACE:
        return Health(
            state="no_space",
            label="Not enough space",
            detail=f"{message} Infrastructure → Storage shows what uses the disk.",
            actions=[act("storage"), act("resume", "Try again")],
        )
    return stopped(model, job, context)


def corrupt(model: BaseModel, context: HealthContext) -> Health:
    states = file_states(model)
    count = len(states)
    message = (model.health_detail or {}).get("message") or "Some files do not match the SHA-256 saved at install."
    if repairable(model, context):
        detail = f"{message} Download again fetches only those files from {hub.endpoint()}."
        actions = [act("repair"), act("reimport"), act("verify")]
    else:
        detail = f"{message} Import them again from a folder or S3 path that holds an intact copy."
        actions = [act("reimport"), act("verify")]
    label = f"Corrupt ({count} file{'' if count == 1 else 's'})"
    return Health(state="corrupt", label=label, detail=detail, actions=actions, files=sorted(states))


def missing(model: BaseModel, problems: dict[str, str], context: HealthContext) -> Health:
    folder = "the bucket" if model.store == BUCKET else model_folder(context.settings, model)
    if model.store == BUCKET:
        fix = "Download them again, or import them again from a folder or S3 path."
        actions = [act("repair") if repairable(model, context) else act("reimport"), act("remove")]
        detail = f"{missing_message(problems)} in {folder}. {fix}"
        return Health(state="missing", label="Missing files", detail=detail, actions=actions, files=sorted(problems))
    if repairable(model, context):
        fix = "Download them again, or point to the folder they moved to."
        actions = [act("repair"), act("relocate"), act("remove")]
    else:
        fix = "Point to the folder they moved to, import them again, or remove the model."
        actions = [act("relocate"), act("reimport"), act("remove")]
    detail = f"{missing_message(problems)} in {folder}. {fix}"
    return Health(state="missing", label="Missing files", detail=detail, actions=actions, files=sorted(problems))


def smaller_variants(model: BaseModel) -> list[CatalogVariant]:
    variant = model.variant
    if variant is None:
        return []
    current = variant.weights_bytes or model.size_bytes
    found = [item for item in variant.model.variants if item.id != variant.id and 0 < item.weights_bytes < current]
    return sorted(found, key=lambda item: item.weights_bytes, reverse=True)


def other_variants(model: BaseModel) -> list[CatalogVariant]:
    variant = model.variant
    return [item for item in variant.model.variants if item.id != variant.id] if variant is not None else []


def load_failure(model: BaseModel, context: HealthContext) -> Health:
    detail = (model.health_detail or {}).get("message") or "The engine could not load it."
    if model.health == NO_MEMORY:
        smaller = smaller_variants(model)
        if smaller:
            names = ", ".join(f"{item.label} ({size_text(item.weights_bytes)})" for item in smaller[:3])
            detail += f" Pick a smaller or quantized variant: {names}."
        else:
            detail += " No smaller variant of it is in the catalogue; pick a smaller model on Discover."
        actions = [act("pick_variant") if smaller else act("find_smaller"), act("try_again")]
        return Health(state="no_memory", label="Failed to start", detail=detail, actions=actions)
    actions = [act("pick_variant"), act("try_again")] if other_variants(model) else [act("try_again")]
    return Health(state="cant_run", label="Can't run here", detail=detail, actions=actions)


def capability(model: BaseModel, context: HealthContext) -> Health | None:
    if context.engines is None or gguf_file(model) is None or "llamacpp" in context.engines:
        return None
    alternative = next((item for item in other_variants(model) if item.format != "gguf"), None)
    detail = (
        "GGUF weights need llama.cpp, and no machine in the compute pools has it. Install minibrain[llamacpp] on "
        "the machine that serves it"
    )
    detail += f", or add {alternative.label} instead." if alternative else "."
    actions = [act("pick_variant")] if alternative else []
    return Health(state="cant_run", label="Can't run here", detail=detail, actions=actions)


def base_health(model: BaseModel, job: Job | None, context: HealthContext) -> Health | None:
    if job is not None and job.status in ACTIVE_JOB_STATUSES:
        return None
    failed = transfer_failure(model, job, context)
    if failed is not None:
        return failed
    if model.status in STOPPED:
        return stopped(model, None, context)
    if model.status != BaseModelStatus.AVAILABLE:
        return None
    if model.health == CORRUPT:
        return corrupt(model, context)
    if model.health in (CANT_RUN, NO_MEMORY):
        return load_failure(model, context)
    problems = missing_files(context.settings, model)
    if problems:
        return missing(model, problems, context)
    return capability(model, context)


def custom_health(base: Health | None, base_name: str) -> Health | None:
    if base is None:
        return None
    label = f"Base {base.label[0].lower()}{base.label[1:]}"
    return Health(
        state="base_unusable",
        label=label,
        detail=f"Its base model {base_name}: {base.detail}",
        actions=[act("open_base")],
        files=base.files,
    )


def version_health(model: Model, version: Version, current: str | None) -> Health | None:
    if not version.trained:
        return None
    message = base_changed(f"v{version.number}", version.base_model, version.base_hash, current)
    if message is None:
        return None
    return Health(state="base_changed", label="Base changed", detail=message, actions=[act("retrain")])

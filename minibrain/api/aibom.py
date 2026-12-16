import json
import re
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from minibrain.api.card_builder import stamp
from minibrain.api.card_export import digest
from minibrain.api.card_schemas import (
    CardBaseModel,
    CardData,
    CardEvaluation,
    CardGeneralMix,
    CardRun,
    CardScore,
    CardSource,
    CardTraining,
    ModelCard,
)
from minibrain.models.rules import LICENCES
from minibrain.registry.models import Artifact, AuditEvent, Version

SPEC_VERSION = "1.6"
MEDIA_TYPE = "application/vnd.cyclonedx+json"
SCHEMA = "http://cyclonedx.org/schema/bom-1.6.schema.json"
SHA256_PROPERTY = "minibrain:aibom:sha256"
CANONICAL_FORM_PROPERTY = "minibrain:aibom:canonical_form"
AIBOM_CANONICAL_FORM = (
    "SHA-256 of the UTF-8 bytes of the BOM without serialNumber and metadata.properties, serialised as JSON with "
    "keys sorted, no whitespace and non-ASCII characters kept, as json.dumps(bom, sort_keys=True, "
    "separators=(',', ':'), ensure_ascii=False) writes it; serialNumber is a UUIDv8 made from its first 16 bytes"
)
SPDX_IDS = {"apache-2.0": "Apache-2.0", "mit": "MIT"}
TASKS = {"classify": "text-classification", "custom": "text-generation"}
MIME_TYPES = {"tar": "application/x-tar", "file": "application/octet-stream"}
UPLOAD = "upload"
EDITS = ("version.card", "version.note")
SHA256_HEX = re.compile(r"[0-9a-f]{64}")

Values = list[tuple[str, Any]]


@dataclass(frozen=True)
class Adapter:
    sha256: str
    size: int | None
    packing: str | None


@dataclass(frozen=True)
class Export:
    sha256: str
    size: int | None
    format: str
    base_hash: str
    files: int


@dataclass(frozen=True)
class Refs:
    version: str
    card: str
    base: str
    dataset_version: str | None
    adapter: str | None
    general_mix: str | None = None


def adapter_of(session: Session, version: Version) -> Adapter | None:
    if version.adapter_artifact_id is None:
        return None
    artifact = session.get(Artifact, version.adapter_artifact_id)
    return Adapter(
        sha256=version.adapter_artifact_id,
        size=artifact.size if artifact is not None else None,
        packing=artifact.packing if artifact is not None else None,
    )


def exports_of(session: Session, version: Version) -> list[Export]:
    found = sorted((item for item in version.exports if item.artifact_id), key=lambda item: item.id)
    return [
        Export(
            sha256=item.artifact_id or "",
            size=artifact.size if (artifact := session.get(Artifact, item.artifact_id)) is not None else None,
            format=item.format,
            base_hash=item.base_hash,
            files=len(item.files),
        )
        for item in found
    ]


def edited_at(session: Session, target: str) -> str | None:
    edits = AuditEvent.action.in_(EDITS)
    query = select(func.max(AuditEvent.at)).where(edits, AuditEvent.target == target)
    return stamp(session.scalar(query))


def kept(fields: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in fields.items() if value is not None and value != "" and value != []}


def text(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def props(prefix: str, values: Values) -> list[dict[str, str]]:
    return [
        {"name": f"minibrain:{prefix}{name}", "value": text(value)}
        for name, value in values
        if value is not None and value != ""
    ]


def sha256_hashes(value: str | None) -> list[dict[str, str]]:
    return [{"alg": "SHA-256", "content": value}] if value and SHA256_HEX.fullmatch(value) else []


def serial(sha256: str) -> str:
    value = int(sha256[:32], 16)
    value = (value & ~(0xF << 76)) | (8 << 76)
    value = (value & ~(0x3 << 62)) | (0x2 << 62)
    return f"urn:uuid:{uuid.UUID(int=value)}"


def refs_of(card: ModelCard, adapter: Adapter | None) -> Refs:
    data = card.training_data
    mix = card.training.general_mix
    return Refs(
        version=f"minibrain:{card.version.id}",
        card=f"model-card:{card.version.id}",
        base=f"base-model:{card.base_model.key}",
        dataset_version=f"dataset-version:{data.dataset_version_hash}" if data is not None else None,
        adapter=f"adapter:{adapter.sha256}" if adapter is not None else None,
        general_mix=f"general-mix:{mix.sha256}" if mix is not None and mix.rows else None,
    )


def source_ref(source: CardSource) -> str:
    return f"source:{source.table}"


def huggingface_purl(base: CardBaseModel) -> str | None:
    if not base.repo or not base.revision or "/" not in base.repo:
        return None
    owner, name = base.repo.split("/", 1)
    return f"pkg:huggingface/{quote(owner, safe='')}/{quote(name, safe='')}@{quote(base.revision.lower(), safe='')}"


def licences(base: CardBaseModel) -> list[dict[str, Any]]:
    if not base.licence:
        return []
    key = base.licence.strip().lower()
    named = {"id": SPDX_IDS[key]} if key in SPDX_IDS else {"name": base.licence_name or base.licence}
    url = LICENCES[key][2] if key in LICENCES else None
    return [{"license": kept(named | {"acknowledgement": "declared", "url": url})}]


def base_component(base: CardBaseModel, refs: Refs) -> dict[str, Any]:
    values: Values = [
        ("key", base.key),
        ("name", base.name),
        ("content_hash_recorded", base.content_hash_recorded),
        ("licence_use", base.licence_use),
        ("licence_accepted_by", base.licence_accepted_by),
        ("licence_accepted_at", base.licence_accepted_at),
    ]
    return kept(
        {
            "type": "machine-learning-model",
            "bom-ref": refs.base,
            "publisher": base.publisher,
            "name": base.repo or base.key,
            "version": base.revision,
            "hashes": sha256_hashes(base.content_hash),
            "licenses": licences(base),
            "purl": huggingface_purl(base),
            "properties": props("base_model:", values),
        }
    )


def full_weights(card: ModelCard) -> bool:
    return card.training.weights == "full"


def adapter_component(card: ModelCard, adapter: Adapter, refs: Refs) -> dict[str, Any]:
    values: Values = [("artifact_id", adapter.sha256), ("packing", adapter.packing), ("size", adapter.size)]
    base = card.base_model.repo or card.base_model.key
    return kept(
        {
            "type": "file",
            "mime-type": MIME_TYPES.get(adapter.packing or ""),
            "bom-ref": refs.adapter,
            "name": f"{card.version.slug}-v{card.version.number}-{'weights' if full_weights(card) else 'adapter'}",
            "version": str(card.version.number),
            "description": f"Fine-tuned weights of {base}" if full_weights(card) else f"LoRA adapter for {base}",
            "hashes": sha256_hashes(adapter.sha256),
            "properties": props("adapter:", values),
        }
    )


def export_ref(export: Export) -> str:
    return f"export:{export.sha256}"


def export_component(card: ModelCard, export: Export) -> dict[str, Any]:
    values: Values = [
        ("artifact_id", export.sha256),
        ("format", export.format),
        ("size", export.size),
        ("files", export.files),
        ("base_content_hash", export.base_hash),
    ]
    base = card.base_model.repo or card.base_model.key
    return kept(
        {
            "type": "file",
            "mime-type": MIME_TYPES["tar"],
            "bom-ref": export_ref(export),
            "name": f"{card.version.slug}-v{card.version.number}-merged-{export.format}",
            "version": str(card.version.number),
            "description": f"{base} with every weight fine-tuned, as {export.format}"
            if full_weights(card)
            else f"{base} with the LoRA adapter merged into its weights, as {export.format}",
            "hashes": sha256_hashes(export.sha256),
            "properties": props("export:", values),
        }
    )


def check_values(data: CardData) -> Values:
    found: Values = []
    for check in data.checks:
        found += [(f"check:{check.check}", check.status), (f"check:{check.check}:detail", check.detail)]
    return found


def dataset_entry(data: CardData) -> dict[str, Any]:
    splits = data.splits
    personal = data.personal_data
    flagged = [personal.detail] if personal is not None and personal.status == "warning" else []
    described = (
        f"{data.dataset_version_rows} labelled rows: {splits.train} train, {splits.held_out} held-out, "
        f"{splits.test} test, {splits.few_shot} few-shot"
    )
    return kept(
        {
            "type": "dataset",
            "name": data.dataset_name or data.dataset_slug or "dataset_version",
            "description": described,
            "sensitiveData": flagged,
        }
    )


def dataset_version_component(data: CardData, ref: str) -> dict[str, Any]:
    splits = data.splits
    values: Values = [
        ("dataset", data.dataset_slug),
        ("rows", data.dataset_version_rows),
        ("train_rows", splits.train),
        ("held_out_rows", splits.held_out),
        ("test_rows", splits.test),
        ("few_shot_rows", splits.few_shot),
        ("taken_at", data.dataset_version_taken_at),
        ("query", data.query),
    ]
    return kept(
        {
            "type": "data",
            "bom-ref": ref,
            "name": data.dataset_slug or "dataset_version",
            "version": data.dataset_version_taken_at,
            "hashes": sha256_hashes(data.dataset_version_hash),
            "data": [dataset_entry(data)],
            "properties": props("dataset_version:", values + check_values(data)),
        }
    )


def general_mix_component(mix: CardGeneralMix, ref: str) -> dict[str, Any]:
    values: Values = [("rows", mix.rows), ("share", mix.share), ("source", mix.source)]
    licence = [{"license": {"id": mix.licence, "acknowledgement": "declared"}}] if mix.licence else []
    return kept(
        {
            "type": "data",
            "bom-ref": ref,
            "name": mix.name,
            "version": str(mix.version),
            "hashes": sha256_hashes(mix.sha256),
            "licenses": licence,
            "data": [
                {
                    "type": "dataset",
                    "name": mix.name,
                    "description": f"{mix.rows} general instruction rows bundled with minibrain, from {mix.source}",
                }
            ],
            "properties": props("general_mix:", values),
        }
    )


def source_component(source: CardSource) -> dict[str, Any]:
    values: Values = [("table", source.table), ("kind", source.kind), ("fingerprint", source.fingerprint)]
    return kept(
        {
            "type": "data",
            "bom-ref": source_ref(source),
            "name": source.name or source.table,
            "hashes": sha256_hashes(source.fingerprint) if source.kind == UPLOAD else [],
            "data": [{"type": "dataset", "name": source.table}],
            "properties": props("source:", values),
        }
    )


def metric(kind: str, value: Any, slice_name: str) -> dict[str, str]:
    return {"type": kind, "value": text(value), "slice": slice_name}


def metric_kind(name: str | None) -> str:
    return "accuracy" if name is None or name == "label_accuracy" else name.replace("_", "-")


def score_metrics(score: CardScore | None, main: str | None, slice_name: str) -> list[dict[str, str]]:
    if score is None:
        return []
    values = [
        (metric_kind(main), score.accuracy),
        ("macro-f1", score.macro_f1),
        ("invalid-rate", score.invalid_rate),
        ("examples", score.examples),
    ]
    return [metric(kind, value, slice_name) for kind, value in values if value is not None]


def label_metrics(evaluation: CardEvaluation) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for label in evaluation.per_label or []:
        values = [
            ("precision", label.precision),
            ("recall", label.recall),
            ("f1", label.f1),
            ("support", label.support),
        ]
        name = f"held-out, label {label.label}"
        found += [metric(kind, value, name) for kind, value in values if value is not None]
    return found


def performance(evaluation: CardEvaluation) -> list[dict[str, str]]:
    latency = [("latency-p50-ms", evaluation.latency_p50_ms), ("latency-p95-ms", evaluation.latency_p95_ms)]
    timed = [metric(kind, value, "held-out") for kind, value in latency if value is not None]
    main = evaluation.metric
    scores = score_metrics(evaluation.held_out, main, "held-out") + score_metrics(evaluation.test_set, main, "test")
    return scores + label_metrics(evaluation) + timed


APPROACHES = {"grpo": "reinforcement-learning"}


def architecture(card: ModelCard) -> str:
    base = card.base_model.repo or card.base_model.key
    if full_weights(card):
        return f"{base} with every weight fine-tuned ({card.training.method_label})"
    if card.training.method != "prompt":
        return f"LoRA adapter on {base} ({card.training.method_label})"
    return f"{base} with the task prompt and {card.training.few_shot_examples or 0} few-shot examples"


def considerations(card: ModelCard) -> dict[str, Any] | None:
    intended = card.use.intended_use.strip()
    known = card.limits.known_limits.strip()
    limits = [limit.text for limit in card.limits.derived] + ([known] if known else [])
    found = kept({"useCases": [intended] if intended else [], "technicalLimitations": limits})
    return found or None


def model_card(card: ModelCard, refs: Refs) -> dict[str, Any]:
    trained = card.training.method != "prompt"
    approach = APPROACHES.get(card.training.method, "supervised")
    parameters = kept(
        {
            "approach": {"type": approach} if trained else None,
            "task": TASKS.get(card.purpose.task, card.purpose.task),
            "modelArchitecture": architecture(card),
            "datasets": [{"ref": ref} for ref in (refs.dataset_version, refs.general_mix) if ref],
            "inputs": [{"format": "text"}],
            "outputs": [{"format": "label" if card.purpose.labels else "text"}],
        }
    )
    metrics = performance(card.evaluation)
    return kept(
        {
            "bom-ref": refs.card,
            "modelParameters": parameters,
            "quantitativeAnalysis": {"performanceMetrics": metrics} if metrics else None,
            "considerations": considerations(card),
            "properties": [{"name": "minibrain:purpose:label", "value": label} for label in card.purpose.labels],
        }
    )


def run_values(prefix: str, run: CardRun | None) -> Values:
    if run is None:
        return []
    return [
        (f"{prefix}:job", run.job_id),
        (f"{prefix}:started_at", run.started_at),
        (f"{prefix}:finished_at", run.finished_at),
        (f"{prefix}:duration_seconds", run.duration_seconds),
        (f"{prefix}:device", run.device),
        (f"{prefix}:machine", run.machine),
    ]


def training_values(training: CardTraining) -> Values:
    found: Values = [
        ("training:method", training.method),
        ("training:weights", training.weights),
        ("training:preference_pairs", training.preference_pairs),
        ("training:preference_pairs_sha256", training.preference_pairs_sha256),
        ("training:rewards", ", ".join(training.rewards) if training.rewards else None),
        ("training:continued_from", f"v{training.continued_from}" if training.continued_from is not None else None),
        ("training:examples", training.examples),
        ("training:few_shot_examples", training.few_shot_examples),
        ("training:train_loss", training.train_loss),
        ("training:started_from", f"v{training.started_from}" if training.started_from is not None else None),
    ]
    if training.recipe is not None:
        found += [(f"recipe:{name}", value) for name, value in training.recipe.model_dump().items()]
    return found + run_values("training", training.run)


def version_values(card: ModelCard) -> Values:
    version = card.version
    identity: Values = [
        ("version:id", version.id),
        ("version:name", version.name),
        ("version:kind", version.kind),
        ("version:status", version.status),
        ("training_data", "not available: no data yet" if card.training_data is None else None),
        ("version:created_at", version.created_at),
        ("version:created_by", version.created_by),
        ("version:note", version.note),
        ("use:owner", card.use.owner),
    ]
    scored: Values = [("evaluation:scored", card.evaluation.scored)]
    return identity + training_values(card.training) + scored + run_values("evaluation", card.evaluation.run)


def version_component(card: ModelCard, refs: Refs) -> dict[str, Any]:
    version = card.version
    card_url = f"/api/models/{quote(version.slug, safe='')}/versions/{version.number}/card.json"
    reference = {"type": "model-card", "url": card_url, "comment": "minibrain model card and validation report"}
    return kept(
        {
            "type": "machine-learning-model",
            "bom-ref": refs.version,
            "authors": [{"name": version.created_by}] if version.created_by else [],
            "name": version.slug,
            "version": str(version.number),
            "description": card.purpose.description.strip(),
            "externalReferences": [reference],
            "modelCard": model_card(card, refs),
            "properties": props("", version_values(card)),
        }
    )


def timestamp(card: ModelCard, edited: str | None) -> str:
    moments = [
        card.version.created_at,
        card.training.run.finished_at if card.training.run else None,
        card.evaluation.run.finished_at if card.evaluation.run else None,
        card.base_model.licence_accepted_at,
        edited,
    ]
    return max(moment for moment in moments if moment)


def dependencies(card: ModelCard, refs: Refs, exports: list[Export]) -> list[dict[str, Any]]:
    data = card.training_data
    sources = [source_ref(source) for source in data.sources] if data is not None else []
    adapter = [refs.adapter] if refs.adapter else []
    dataset = [refs.dataset_version] if refs.dataset_version else []
    mix = [refs.general_mix] if refs.general_mix else []
    found = [
        {"ref": refs.version, "dependsOn": [refs.base, *adapter, *dataset, *mix]},
        {"ref": refs.base, "dependsOn": []},
    ]
    found += [{"ref": ref, "dependsOn": []} for ref in mix]
    found += [{"ref": ref, "dependsOn": [refs.base]} for ref in adapter]
    found += [{"ref": export_ref(export), "dependsOn": [refs.base, *adapter]} for export in exports]
    found += [{"ref": ref, "dependsOn": sources} for ref in dataset]
    return found + [{"ref": ref, "dependsOn": []} for ref in sources]


def components(card: ModelCard, adapter: Adapter | None, refs: Refs, exports: list[Export]) -> list[dict[str, Any]]:
    found = [base_component(card.base_model, refs)]
    if adapter is not None:
        found.append(adapter_component(card, adapter, refs))
        found += [export_component(card, export) for export in exports]
    data = card.training_data
    if data is not None and refs.dataset_version is not None:
        found.append(dataset_version_component(data, refs.dataset_version))
        found += [source_component(source) for source in data.sources]
    mix = card.training.general_mix
    if mix is not None and refs.general_mix is not None:
        found.append(general_mix_component(mix, refs.general_mix))
    return found


def build_aibom(
    card: ModelCard,
    adapter: Adapter | None,
    edited: str | None,
    tool_version: str,
    exports: list[Export] | None = None,
) -> dict[str, Any]:
    merged = (exports or []) if adapter is not None else []
    refs = refs_of(card, adapter)
    tool = {"type": "application", "name": "minibrain", "version": tool_version}
    metadata = {
        "timestamp": timestamp(card, edited),
        "tools": {"components": [tool]},
        "component": version_component(card, refs),
    }
    head: dict[str, Any] = {"$schema": SCHEMA, "bomFormat": "CycloneDX", "specVersion": SPEC_VERSION}
    rest: dict[str, Any] = {
        "components": components(card, adapter, refs, merged),
        "dependencies": dependencies(card, refs, merged),
    }
    sha256 = digest(head | {"version": 1, "metadata": metadata} | rest)
    sealed = metadata | {
        "properties": [
            {"name": SHA256_PROPERTY, "value": sha256},
            {"name": CANONICAL_FORM_PROPERTY, "value": AIBOM_CANONICAL_FORM},
        ]
    }
    return head | {"serialNumber": serial(sha256), "version": 1, "metadata": sealed} | rest


def export_aibom(bom: dict[str, Any]) -> str:
    return json.dumps(bom, indent=2, ensure_ascii=False) + "\n"

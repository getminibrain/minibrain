from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any

from fastapi.routing import APIRoute

MANAGEMENT_ROOT = "/api"
MODEL = "/api/models/{name}"


@dataclass(frozen=True)
class Section:
    name: str
    description: str
    prefixes: tuple[str, ...]


@dataclass(frozen=True)
class SectionGroup:
    name: str
    sections: tuple[Section, ...]


MODELS = Section(
    "Models",
    "Custom and base models under one API name: list, read, change, deploy, delete, add and import, "
    "plus each model's page.",
    ("/api/models", "/api/reserved-names", "/api/catalog", "/api/presets", "/api/sql-databases"),
)
VERSIONS = Section(
    "Versions",
    "A custom model's versions: add, promote, test, delete, their files, merged exports and model cards, and "
    "rebases that rebuild models on a new base.",
    (f"{MODEL}/versions", "/api/rebases"),
)
DATA = Section(
    "Data",
    "Sources, connections, datasets and their versions, and the data a custom model trains on.",
    (
        "/api/sources",
        "/api/demo-data",
        "/api/query",
        "/api/data",
        "/api/datasets",
        "/api/dataset-versions",
        "/api/dataset-folders",
        "/api/connections",
        "/api/extensions",
        f"{MODEL}/dataset",
        f"{MODEL}/dataset-versions",
        f"{MODEL}/mapping",
        f"{MODEL}/query",
        f"{MODEL}/preview",
        f"{MODEL}/golden",
    ),
)
RETRIEVAL = Section(
    "Retrieval",
    "A custom model's index: retrieval on or off, the sources it reads, its documents, sync and search.",
    (f"{MODEL}/index",),
)
TRAINING = Section(
    "Training and jobs",
    "Training plans, jobs, their events and metrics, and the artifacts they leave.",
    ("/api/jobs", "/api/artifacts", f"{MODEL}/training-plan"),
)
EVALUATIONS = Section(
    "Evaluations",
    "A custom model's golden set, target score, contract, graders, judge and deploy rule, the answers a version "
    "was scored on, and reference models scored on the same rows.",
    (
        "/api/test-examples",
        f"{MODEL}/golden-set",
        f"{MODEL}/target",
        f"{MODEL}/contract",
        f"{MODEL}/graders",
        f"{MODEL}/judge",
        f"{MODEL}/promotion",
        f"{MODEL}/label-proposal",
        f"{MODEL}/versions/{{number}}/answers",
        f"{MODEL}/reference-runs",
    ),
)
FEEDBACK = Section(
    "Feedback",
    "Ratings and corrections on answers, the review queue, saved test examples and labelling by a reference model.",
    ("/api/feedback", "/api/labelling-runs", f"{MODEL}/feedback", f"{MODEL}/test-examples", f"{MODEL}/labelling"),
)
PLAYGROUND = Section(
    "Playground",
    "Chat with any model from the browser, with saved presets and chats.",
    ("/api/playground",),
)
MONITORING = Section(
    "Monitoring",
    "Request logs, traffic and latency, across models or for one, and live scores with their failure modes.",
    ("/api/requests", f"{MODEL}/traffic", f"{MODEL}/live-scoring", f"{MODEL}/live-scores", f"{MODEL}/failure-modes"),
)
KEYS = Section("Keys", "API keys for the OpenAI-compatible API and the models they cover.", ("/api/keys",))
INFRASTRUCTURE = Section(
    "Infrastructure",
    "Compute pools, device prices, the install and its servers, what needs attention and your notifications.",
    ("/api/compute", "/api/system", "/api/problems", "/api/notifications"),
)
SETTINGS = Section(
    "Settings",
    "Install-wide settings: storage, data, judge, safety, catalogue, policies, encryption, reference models and "
    "upstream routes.",
    ("/api/settings", "/api/policies", "/api/catalog/settings", "/api/reference-models", "/api/upstream-routes"),
)
ACCOUNTS = Section(
    "Accounts",
    "Sign-in, your own account and sessions, the people who use this install, and feature requests and problem "
    "reports you send to the minibrain team.",
    ("/api/auth", "/api/me", "/api/accounts", "/api/product-feedback"),
)
AUDIT = Section("Audit", "The audit log, its export and its hash chain.", ("/api/audit",))
REFERENCE = Section("Reference", "The OpenAPI documents this page renders.", ("/api/openapi",))

GROUPS = (
    SectionGroup("Build", (MODELS, VERSIONS, DATA, RETRIEVAL, TRAINING, EVALUATIONS, FEEDBACK, PLAYGROUND)),
    SectionGroup("Operate", (MONITORING, KEYS, INFRASTRUCTURE)),
    SectionGroup("Administer", (SETTINGS, ACCOUNTS, AUDIT, REFERENCE)),
)
SECTIONS = tuple(section for group in GROUPS for section in group.sections)


def under(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith((f"{prefix}/", f"{prefix}."))


def section_of(path: str) -> Section | None:
    found = [(len(prefix), section) for section in SECTIONS for prefix in section.prefixes if under(path, prefix)]
    return max(found, key=lambda item: item[0])[1] if found else None


def routes_of(routes: Iterable[Any]) -> Iterator[APIRoute]:
    for route in routes:
        included = getattr(route, "original_router", None)
        if included is not None:
            yield from routes_of(included.routes)
        elif isinstance(route, APIRoute):
            yield route


def tag_sections(routes: Iterable[Any]) -> None:
    for route in routes_of(routes):
        if not route.path.startswith(f"{MANAGEMENT_ROOT}/"):
            continue
        section = section_of(route.path)
        if section is None:
            raise LookupError(f"{route.path} belongs to no API reference section; add it to minibrain/api/sections.py")
        route.tags = [section.name]


def section_tags() -> list[dict[str, str]]:
    return [{"name": section.name, "description": section.description} for section in SECTIONS]


def tag_groups() -> list[dict[str, Any]]:
    return [{"name": group.name, "tags": [section.name for section in group.sections]} for group in GROUPS]

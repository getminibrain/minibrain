import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from minibrain.registry.service import NotFoundError
from minibrain.sql.schema import placeholders, with_schema
from minibrain.tasks.contracts import Contract
from minibrain.tasks.promotion import Rule

DIRECTORY = Path(__file__).resolve().parent
KINDS = ("text", "json", "labels")
LABEL_SET = "labels"
FREE_TEXT_KIND = "text"
JSON_KIND = "json"
CHOOSE = "choose"
CONTRACTS = (*KINDS, CHOOSE)
KIND_NAMES = {
    FREE_TEXT_KIND: "free text",
    LABEL_SET: "one label from a set",
    JSON_KIND: "JSON fields held to a schema",
    CHOOSE: "any answer",
}
FROM_DATA = "data"
RETRIEVAL = ("off", "on", "required")
ANSWER_PRESETS = {LABEL_SET: "classify", FREE_TEXT_KIND: "general", "json": "custom"}
EXPECTED = (FROM_DATA,)
JUDGE = "judge"


class PresetError(NotFoundError):
    pass


@dataclass(frozen=True)
class Planned:
    key: str
    label: str
    hint: str


PLANNED: tuple[Planned, ...] = ()


def kind_of(contract: Contract) -> str:
    return LABEL_SET if contract.labels is not None else contract.kind


def render(template: str, contract: Contract, database: Mapping[str, object] | None = None) -> str:
    labels = "\n".join(contract.labels or ())
    schema = json.dumps(contract.schema, indent=2, ensure_ascii=False) if contract.schema else ""
    text = template.replace("{labels}", labels).replace("{schema}", schema)
    for placeholder, value in placeholders(dict(database) if database else None).items():
        text = text.replace(placeholder, value)
    return text.strip()


def own_instructions(template: str, contract: Contract, database: Mapping[str, object] | None) -> str:
    found = dict(database) if database else None
    return render(with_schema(template, found), contract, found)


def per_kind(value: Any) -> dict[str, Any]:
    if isinstance(value, dict) and value and set(value) <= set(KINDS):
        return dict(value)
    return dict.fromkeys(KINDS, value)


@dataclass(frozen=True)
class Preset:
    key: str
    label: str
    noun: str
    hint: str
    contract: str
    mapping: dict[str, str]
    prompts: dict[str, str]
    trained_prompts: dict[str, str]
    answer_tokens: int
    graders: dict[str, tuple[dict[str, Any], ...]]
    checks: tuple[str, ...]
    promotion: Rule
    views: dict[str, str]
    order: int = 0
    rubric: str | None = None
    expected: str = FROM_DATA
    database: bool = False
    retrieval: str = RETRIEVAL[0]
    shots: bool = True

    @property
    def labels_from_data(self) -> bool:
        return self.contract == LABEL_SET

    @property
    def free_text(self) -> bool:
        return self.contract == FREE_TEXT_KIND

    @property
    def needs_schema(self) -> bool:
        return self.contract == JSON_KIND

    @property
    def view(self) -> str | None:
        return self.views.get(self.contract)

    def view_for(self, contract: Contract) -> str | None:
        return self.views.get(kind_of(contract))

    def fits(self, contract: Contract) -> bool:
        return self.contract == CHOOSE or kind_of(contract) == self.contract

    def instructions(
        self, contract: Contract, trained: bool = False, database: Mapping[str, object] | None = None
    ) -> str:
        prompts = self.trained_prompts if trained else self.prompts
        template = prompts.get(kind_of(contract)) or self.prompts.get(kind_of(contract)) or ""
        return render(template, contract, database if self.database else None)

    def default_graders(self, contract: Contract, judged: bool = False) -> list[dict[str, Any]]:
        found = [dict(config) for config in self.graders.get(kind_of(contract), ())]
        if judged and self.rubric:
            return [{"name": JUDGE, "rubric": self.rubric}, *found]
        return found


def loaded(path: Path) -> Preset:
    data = yaml.safe_load(path.read_text())
    expected = str(data.get("expected") or FROM_DATA)
    if expected not in EXPECTED:
        raise ValueError(f"{path.name}: expected answers come from one of {', '.join(EXPECTED)}")
    if data["contract"] not in CONTRACTS:
        raise ValueError(f"{path.name}: the contract is one of {', '.join(CONTRACTS)}")
    retrieval = str(data.get("retrieval") or RETRIEVAL[0])
    if retrieval not in RETRIEVAL:
        raise ValueError(f"{path.name}: retrieval is one of {', '.join(RETRIEVAL)}")
    prompts = per_kind(data["prompt"])
    graders = per_kind(data.get("graders") or [])
    return Preset(
        key=str(data["key"]),
        label=str(data["label"]),
        noun=str(data["noun"]),
        hint=str(data["hint"]),
        contract=str(data["contract"]),
        mapping={str(key): str(value) for key, value in (data.get("mapping") or {}).items()},
        prompts={kind: str(text) for kind, text in prompts.items()},
        trained_prompts={kind: str(text) for kind, text in per_kind(data.get("trained_prompt") or prompts).items()},
        answer_tokens=int(data.get("answer_tokens", 256)),
        graders={kind: tuple(dict(item) for item in items) for kind, items in graders.items()},
        checks=tuple(str(check) for check in data.get("checks") or ()),
        promotion=Rule.from_dict(data.get("promotion")),
        views={kind: str(view) for kind, view in per_kind(data.get("view")).items() if view},
        order=int(data.get("order", 0)),
        rubric=str(data["rubric"]).strip() if data.get("rubric") else None,
        expected=expected,
        database=bool(data.get("database")),
        retrieval=retrieval,
        shots=bool(data.get("shots", True)),
    )


@cache
def presets() -> dict[str, Preset]:
    found = sorted((loaded(path) for path in DIRECTORY.glob("*.yaml")), key=lambda item: (item.order, item.key))
    return {item.key: item for item in found}


def preset(key: str) -> Preset:
    found = presets().get(key)
    if found is None:
        raise PresetError(f"no preset called {key}; pick one of {', '.join(presets())}")
    return found


def answer_preset(contract: Contract) -> Preset:
    return preset(ANSWER_PRESETS[kind_of(contract)])


def preset_for(current: Preset, before: Contract, after: Contract) -> Preset:
    if kind_of(before) == kind_of(after) and current.fits(after):
        return current
    return answer_preset(after)

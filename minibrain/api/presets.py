from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.api.access import admin, builder, viewer
from minibrain.api.catalog import variant_fit
from minibrain.api.deps import LocalNodeDep, SessionDep
from minibrain.api.schemas import (
    GraderKindInfo,
    JudgeSetting,
    JudgeUpdate,
    PlannedPresetInfo,
    PresetInfo,
    PresetsResponse,
    RecommendedJudge,
    SqlDatabaseOption,
)
from minibrain.api.views import base_name
from minibrain.auth.identity import current_actor
from minibrain.models.hardware import FIT_RANK, Hardware, NodeReport
from minibrain.models.registry import base_readiness
from minibrain.presets import PLANNED, Preset, presets
from minibrain.registry.compute import pools
from minibrain.registry.models import AuditEvent, BaseModel, CatalogModel
from minibrain.sql.choices import choices
from minibrain.tasks.graders import CATALOGUE
from minibrain.tasks.judges import RECOMMENDED, install_judge, set_install_judge

router = APIRouter(prefix="/api")


def preset_info(item: Preset) -> PresetInfo:
    return PresetInfo.model_validate(
        {
            "key": item.key,
            "label": item.label,
            "noun": item.noun,
            "hint": item.hint,
            "contract": item.contract,
            "mapping": item.mapping,
            "prompts": item.prompts,
            "graders": {kind: list(configs) for kind, configs in item.graders.items()},
            "rubric": item.rubric,
            "expected": item.expected,
            "checks": list(item.checks),
            "promotion": item.promotion.as_dict(),
            "view": item.view,
            "answer_tokens": item.answer_tokens,
        }
    )


@router.get("/presets", dependencies=[Depends(viewer)], summary="List model presets")
def list_presets() -> PresetsResponse:
    return PresetsResponse(
        presets=[preset_info(item) for item in presets().values()],
        planned=[PlannedPresetInfo(key=item.key, label=item.label, hint=item.hint) for item in PLANNED],
        graders=[
            GraderKindInfo(
                name=info.name,
                label=info.label,
                description=info.description,
                contracts=list(info.contracts),
                metrics=list(info.metrics),
                presets=list(info.presets),
            )
            for info in CATALOGUE
        ],
    )


@router.get(
    "/sql-databases",
    dependencies=[Depends(builder)],
    summary="List the databases a Text-to-SQL model can query",
    description="PostgreSQL and MySQL connections, and the demo databases this install ships.",
)
def list_sql_databases(session: SessionDep) -> list[SqlDatabaseOption]:
    return [
        SqlDatabaseOption(
            connection_id=item.ref.connection,
            demo=item.ref.demo,
            name=item.name,
            dialect=item.dialect,
            description=item.description,
        )
        for item in choices(session)
    ]


FitLevel = Literal["fits", "limited", "unknown", "insufficient"]


def best_fit(entry: CatalogModel, machines: list[Hardware]) -> FitLevel:
    levels = [variant_fit(variant, machines)["level"] for variant in entry.variants]
    return min(levels, key=lambda level: FIT_RANK[level], default="unknown")


def recommended_judge(session: Session, entry: CatalogModel, machines: list[Hardware]) -> RecommendedJudge | None:
    added = session.scalars(select(BaseModel.id).where(BaseModel.catalog_id == entry.id))
    states = {base_readiness(session, key) for key in added}
    fit = best_fit(entry, machines)
    if "ready" in states or fit == "insufficient":
        return None
    return RecommendedJudge(
        id=entry.id, name=entry.name, params_b=entry.params_b, fit=fit, downloading="pending" in states
    )


def recommended_judges(session: Session, node: NodeReport) -> list[RecommendedJudge]:
    machines = [machine for pool in pools(session, node) for machine in pool.machines()]
    entries = (session.get(CatalogModel, key) for key in RECOMMENDED)
    found = (recommended_judge(session, entry, machines) for entry in entries if entry is not None)
    return [item for item in found if item is not None]


def judge_setting(session: Session, node: NodeReport) -> JudgeSetting:
    found = install_judge(session)
    return JudgeSetting(
        model=found,
        name=base_name(session, found) if found else None,
        recommended=recommended_judges(session, node),
    )


@router.get(
    "/settings/judge",
    dependencies=[Depends(viewer)],
    summary="Read the default judge",
    description="The install's judge, and catalogue models suited to judging that are not downloaded yet.",
)
def read_judge(session: SessionDep, node: LocalNodeDep) -> JudgeSetting:
    return judge_setting(session, node)


@router.put("/settings/judge", dependencies=[Depends(admin)], summary="Change the default judge")
def update_judge(body: JudgeUpdate, session: SessionDep, node: LocalNodeDep) -> JudgeSetting:
    before = install_judge(session)
    set_install_judge(session, body.model)
    facts = {"from": before, "to": body.model or None}
    session.add(AuditEvent(actor=current_actor(), action="settings.judge", target="judge", detail=facts))
    session.commit()
    return judge_setting(session, node)

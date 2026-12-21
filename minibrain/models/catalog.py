import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from minibrain import provision
from minibrain.models.hub import offline
from minibrain.outbound import network_rule
from minibrain.policy import Policy, PolicyError
from minibrain.policy import load as load_policy
from minibrain.registry.models import BaseModel, CatalogModel, CatalogVariant, now
from minibrain.registry.settings_store import read, write

BUNDLED = Path(__file__).resolve().parent.parent / "catalog" / "catalog.json"
ENTRY_FIELDS = (
    "name",
    "description",
    "provider",
    "repo",
    "capabilities",
    "license",
    "license_name",
    "license_summary",
    "license_url",
    "gated",
    "recommended",
    "recommendation",
    "template_kwargs",
    "stop_tokens",
    "popularity",
    "context_tokens",
    "released",
    "position",
    "family",
    "generation",
    "architecture",
    "tier",
    "params_b",
    "moe",
    "shape",
    "superseded_by",
)
VARIANT_FIELDS = (
    "label",
    "format",
    "precision",
    "repo",
    "revision",
    "files",
    "size_bytes",
    "weights_bytes",
    "runtimes",
    "requires",
)


SNAPSHOT_KEY = "catalog_snapshot"
DAILY_SYNC_KEY = "catalog_daily_sync"
DEFAULT_URL = "https://getminibrain.com/catalog/v2.json"
URL_ENV = "MINIBRAIN_CATALOG_URL"
LABEL = "Catalogue updates"


def bundled() -> dict[str, Any]:
    return json.loads(BUNDLED.read_text())


def variant_in_use(session: Session, variant_id: str) -> bool:
    return session.scalar(select(BaseModel.id).where(BaseModel.variant_id == variant_id).limit(1)) is not None


def refresh_variant(session: Session, variant: CatalogVariant, data: dict[str, Any]) -> None:
    variant.latest_revision = data["revision"]
    if data["revision"] != variant.revision and not variant_in_use(session, variant.id):
        variant.revision = data["revision"]
        variant.files = data["files"]
        variant.size_bytes = data["size_bytes"]
        variant.weights_bytes = data["weights_bytes"]


def upsert(session: Session, entry: dict[str, Any]) -> None:
    model = session.get(CatalogModel, entry["id"])
    if model is None:
        model = CatalogModel(id=entry["id"])
        session.add(model)
    for key in ENTRY_FIELDS:
        if key in entry:
            setattr(model, key, entry[key])
    known = {variant.id: variant for variant in model.variants}
    for position, data in enumerate(entry["variants"]):
        variant = known.get(data["id"])
        if variant is None:
            fields = {key: data[key] for key in VARIANT_FIELDS}
            model.variants.append(CatalogVariant(id=data["id"], position=position, **fields))
            continue
        for key in ("label", "format", "precision", "repo", "runtimes", "requires"):
            setattr(variant, key, data[key])
        variant.position = position
        refresh_variant(session, variant, data)
    listed = {data["id"] for data in entry["variants"]}
    same = {(variant.repo, variant.revision): variant for variant in model.variants if variant.id in listed}
    for stale in [variant for variant in model.variants if variant.id not in listed]:
        renamed = same.get((stale.repo, stale.revision))
        if renamed is not None:
            session.flush()
            session.execute(update(BaseModel).where(BaseModel.variant_id == stale.id).values(variant_id=renamed.id))
        if not variant_in_use(session, stale.id):
            model.variants.remove(stale)


def seed(session: Session) -> bool:
    snapshot = bundled()
    stored = read(session, SNAPSHOT_KEY)
    empty = session.scalar(select(CatalogModel.id).limit(1)) is None
    if not empty and stored is not None and stored >= snapshot["snapshot"]:
        return False
    for entry in snapshot["entries"]:
        upsert(session, entry)
    write(session, SNAPSHOT_KEY, snapshot["snapshot"])
    session.commit()
    return True


def catalog_url() -> str:
    return os.environ.get(URL_ENV, "").strip() or DEFAULT_URL


def catalog_place(url: str) -> str:
    host = urlparse(url).hostname or url
    return f"on {host}" if url == DEFAULT_URL else f"at {host}"


def catalog_refusal(policy: Policy) -> str | None:
    url = catalog_url()
    if offline():
        return f"MINIBRAIN_OFFLINE=1 keeps this install from reaching the catalogue {catalog_place(url)}"
    try:
        policy.outbound(url)
    except PolicyError as error:
        return str(error)
    return None


def unreachable_text(url: str) -> str:
    return (
        f"The catalogue {catalog_place(url)} could not be reached; the catalogue bundled with this release stays in use"
    )


def apply_sync(session: Session, result: dict[str, Any]) -> None:
    if result.get("unreachable"):
        return
    moment = now()
    for entry in result.get("entries", []):
        upsert(session, entry)
        found = session.get(CatalogModel, entry["id"])
        if found is not None:
            found.synced_at = moment
    if result.get("snapshot"):
        write(session, SNAPSHOT_KEY, result["snapshot"])


def sync_params(session: Session) -> dict[str, Any]:
    return {"url": catalog_url(), "network": network_rule(load_policy(session))}


def daily_sync(session: Session) -> bool:
    found = provision.provided("catalogue")
    if found.source("daily_sync"):
        return bool(found.values["daily_sync"])
    return bool(read(session, DAILY_SYNC_KEY, False))

from dataclasses import replace

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.base_models import BaseModelSpec
from minibrain.models.deployments import full_key
from minibrain.models.registry import resolve_spec
from minibrain.registry.files import ref
from minibrain.registry.models import Model, Version, VersionKind
from minibrain.registry.service import NotFoundError
from minibrain.settings import Settings

SEPARATOR = "@"


def full_version(session: Session, key: str) -> Version | None:
    slug, separator, number = key.rpartition(SEPARATOR)
    if not separator or not number.isdigit():
        return None
    model = session.scalar(select(Model).where(Model.slug == slug))
    found = next((item for item in model.versions if item.number == int(number)), None) if model else None
    if found is None or found.kind != VersionKind.FULL or found.adapter_artifact_id is None:
        return None
    return found


def base_key_of(session: Session, key: str) -> str:
    found = full_version(session, key)
    return found.base_model if found is not None else key


def version_engine_spec(session: Session, settings: Settings, version: Version) -> BaseModelSpec:
    weights = ref(session, version.adapter_artifact_id)
    key = full_key(version.model.slug, version.number)
    if weights is None:
        raise NotFoundError(f"the weights of {key} are not on this install")
    base = resolve_spec(session, settings, version.base_model)
    return replace(
        base, key=key, path=None, weights_file=None, content_hash=None, format="safetensors", artifact=weights
    )


def engine_spec(session: Session, settings: Settings, key: str) -> BaseModelSpec:
    found = full_version(session, key)
    return version_engine_spec(session, settings, found) if found is not None else resolve_spec(session, settings, key)

from sqlalchemy.orm import Session

from minibrain.api.schemas import ServedModel
from minibrain.models.deployments import deployed_rows, live_version, pools_of, served_base, served_name
from minibrain.registry.models import Artifact, Model, Version


def adapter_bytes(session: Session, version: Version | None) -> int | None:
    if version is None or version.adapter_artifact_id is None:
        return None
    artifact = session.get(Artifact, version.adapter_artifact_id)
    return artifact.size if artifact is not None else None


def served_models(session: Session) -> dict[tuple[str, str], list[ServedModel]]:
    found: dict[tuple[str, str], list[ServedModel]] = {}
    for row, deployment in deployed_rows(session):
        live = live_version(row) if isinstance(row, Model) else None
        served = ServedModel(
            model=served_name(row),
            name=row.name,
            version=live.number if live is not None else None,
            adapter_bytes=adapter_bytes(session, live),
        )
        for pool in pools_of(deployment):
            found.setdefault((pool, served_base(row)), []).append(served)
    return found

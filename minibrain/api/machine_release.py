import logging

from fastapi import HTTPException, Request

from minibrain.releases import VERSION_HEADER, VERSION_REFUSED, mismatch

log = logging.getLogger("minibrain.api")
WORKER_PREFIX = "/internal/worker"
GATEWAY_PREFIX = "/internal/gateway/"
GATEWAY_CALLS = ("config", "logs", "feedback", "retrieve", "gateways", "demand")


def role_of(path: str) -> str:
    if path.startswith(WORKER_PREFIX):
        return "worker"
    call = path.removeprefix(GATEWAY_PREFIX).split("/")[0]
    return "gateway" if call in GATEWAY_CALLS else "engine"


def refuse_other_release(role: str, theirs: str | None) -> None:
    problem = mismatch(role, theirs) if theirs else None
    if problem is None:
        return
    log.warning("refused a %s on another release: %s", role, problem)
    raise HTTPException(status_code=VERSION_REFUSED, detail=problem)


def same_release(request: Request) -> None:
    refuse_other_release(role_of(request.url.path), request.headers.get(VERSION_HEADER))


def reported_release(hardware: dict[str, object]) -> str | None:
    versions = hardware.get("versions")
    found = versions.get("minibrain") if isinstance(versions, dict) else None
    return found if isinstance(found, str) else None

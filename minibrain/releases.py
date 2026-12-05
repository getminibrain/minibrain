from typing import Any

import httpx

from minibrain.versions import running

VERSION_HEADER = "X-Minibrain-Version"
VERSION_REFUSED = 426
UPGRADE_DOCS = "https://getminibrain.com/docs/install/upgrades#upgrade-machines-that-joined-the-coordinator"


def release(value: str) -> str:
    return value.split("+")[0]


def version_headers() -> dict[str, str]:
    return {VERSION_HEADER: running()}


def mismatch(role: str, theirs: str, ours: str | None = None) -> str | None:
    coordinator = ours or running()
    if release(theirs) == release(coordinator):
        return None
    return (
        f"this {role} runs minibrain {theirs} and the coordinator runs {coordinator}: install minibrain "
        f"{release(coordinator)} on this "
        f"machine and start the {role} again ({UPGRADE_DOCS})"
    )


def refusal(response: Any) -> str:
    try:
        return str(response.json().get("detail") or response.text)
    except ValueError:
        return str(response.text)


def refusal_of(error: Exception) -> str | None:
    if not isinstance(error, httpx.HTTPStatusError) or error.response.status_code != VERSION_REFUSED:
        return None
    return refusal(error.response)

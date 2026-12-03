import httpx

from minibrain.versions import library_version

VERSION_HEADER = "X-Minibrain-Version"
VERSION_REFUSED = 426
UPGRADE_DOCS = "https://getminibrain.com/docs/install/upgrades#upgrade-machines-that-joined-main"


def release(value: str) -> str:
    return value.split("+")[0]


def running() -> str:
    return library_version("minibrain") or "unknown"


def version_headers() -> dict[str, str]:
    return {VERSION_HEADER: running()}


def mismatch(role: str, theirs: str, ours: str | None = None) -> str | None:
    main = ours or running()
    if release(theirs) == release(main):
        return None
    return (
        f"this {role} runs minibrain {theirs} and main runs {main}: install minibrain {release(main)} on this "
        f"machine and start the {role} again ({UPGRADE_DOCS})"
    )


def refusal_of(error: Exception) -> str | None:
    if not isinstance(error, httpx.HTTPStatusError) or error.response.status_code != VERSION_REFUSED:
        return None
    try:
        found = error.response.json().get("detail")
    except ValueError:
        found = None
    return str(found or error.response.text)

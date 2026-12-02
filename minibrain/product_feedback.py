import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from minibrain.policy import Policy, PolicyError
from minibrain.telemetry.usage import secure
from minibrain.versions import library_version

DESTINATION = "https://getminibrain.com/feedback"
URL_ENV = "MINIBRAIN_FEEDBACK_URL"
CONTACT_EMAIL = "hello@getminibrain.com"
DISCUSSIONS = "https://github.com/getminibrain/minibrain/discussions"
THANKS = f"Thanks for trying minibrain. Ideas or problems: {DISCUSSIONS}"
LABEL = "Feature requests and problem reports"
MAX_TEXT = 4000
MAX_ROLE = 200
TIMEOUT_SECONDS = 10.0

Send = Callable[[str, dict[str, Any]], bool]


@dataclass(frozen=True)
class Reach:
    destination: str
    allowed: bool
    reason: str | None


def destination() -> str:
    return os.environ.get(URL_ENV, "").strip() or DESTINATION


def reach(policy: Policy) -> Reach:
    url = destination()
    try:
        policy.outbound(url)
    except PolicyError as error:
        return Reach(url, False, str(error))
    return Reach(url, True, None)


def payload(kind: str, text: str, role: str | None, email: str | None) -> dict[str, Any]:
    body: dict[str, Any] = {"kind": kind, "text": text, "version": library_version("minibrain") or "unknown"}
    if role:
        body["role"] = role
    if email:
        body["email"] = email
    return body


def post(url: str, body: dict[str, Any]) -> bool:
    if not secure(url):
        return False
    agent = f"minibrain/{library_version('minibrain') or 'unknown'}"
    try:
        response = httpx.post(
            url, json=body, timeout=TIMEOUT_SECONDS, follow_redirects=False, headers={"User-Agent": agent}
        )
    except httpx.HTTPError:
        return False
    return response.is_success

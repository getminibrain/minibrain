from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

import httpx

from minibrain.pinned_http import ProxiedTransport, outbound_proxy
from minibrain.policy import Policy, PolicyError

Rule = Policy | Callable[[], Policy]
ALLOWLIST = "allowlist"


class OutboundRefusedError(PolicyError):
    pass


def network_rule(policy: Policy) -> dict[str, Any]:
    return {"network": policy["network"], "allowed_hosts": list(policy["allowed_hosts"])}


def rule_of(found: dict[str, Any] | None) -> Policy:
    given = found or {}
    return Policy(
        {"network": str(given.get("network") or "offline"), "allowed_hosts": list(given.get("allowed_hosts") or [])}
    )


def checked(policy: Policy, url: str) -> None:
    try:
        policy.outbound(url)
    except PolicyError as error:
        host = urlparse(url).hostname or url
        hint = f"; add {host} to Allowed hosts in the Network settings to allow it"
        hint = hint if policy["network"] == ALLOWLIST else ""
        raise OutboundRefusedError(f"{error}{hint}") from error


def outbound_client(rule: Rule, **options: Any) -> httpx.Client:
    current = rule if callable(rule) else (lambda: rule)

    def check(request: httpx.Request) -> None:
        checked(current(), str(request.url))

    hooks = options.pop("event_hooks", {})
    proxy = outbound_proxy()
    if proxy is not None:
        options |= {"transport": ProxiedTransport(proxy, httpx.HTTPTransport(trust_env=False)), "trust_env": False}
    return httpx.Client(event_hooks=hooks | {"request": [check, *hooks.get("request", [])]}, **options)

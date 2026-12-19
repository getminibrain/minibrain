import ipaddress
import os
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from minibrain.auth.addresses import ip_of, loopback_name
from minibrain.auth.config import AuthConfig, AuthConfigError, Network, listed
from minibrain.policy import config_section

HOSTS_ENV = "MINIBRAIN_SERVER_HOSTS"
HOSTS = "server.hosts"
HOST_ENTRY = re.compile(r"(\*\.)?[a-z0-9_]([a-z0-9_-]*[a-z0-9_])?(\.[a-z0-9_]([a-z0-9_-]*[a-z0-9_])?)*")
HOST_HEADER = re.compile(r"(\[(?P<bracketed>[0-9a-f:.]+)\]|(?P<plain>[a-z0-9_.-]+))(:\d{1,5})?")
LOOPBACK_NETWORKS = (ipaddress.ip_network("127.0.0.0/8"), ipaddress.ip_network("::1/128"))
REBINDING = (
    "auth.proxy trusts an address on this machine and server.hosts is empty: a web page opened in a browser on "
    "this machine can reach minibrain under a name of its own and sign in as anyone. List the names minibrain "
    "answers to in server.hosts"
)


@dataclass(frozen=True)
class KnownHosts:
    names: frozenset[str] = frozenset()
    suffixes: tuple[str, ...] = ()

    @property
    def listed(self) -> bool:
        return bool(self.names or self.suffixes)

    def allows(self, header: str | None) -> bool:
        if not self.listed:
            return True
        name = host_name(header)
        if name is None:
            return False
        return name in self.names or name.endswith(self.suffixes) or ip_of(name) is not None or loopback_name(name)


def host_name(header: str | None) -> str | None:
    found = HOST_HEADER.fullmatch((header or "").strip().lower())
    if found is None:
        return None
    return found.group("bracketed") or found.group("plain").rstrip(".")


def entries_of(value: Any, label: str) -> list[str]:
    if value is not None and not isinstance(value, list | str):
        raise AuthConfigError(f"{label} is a list of host names, such as [minibrain.corp.example]")
    entries = [entry.lower().rstrip(".") for entry in listed(value or [])]
    for entry in entries:
        if not HOST_ENTRY.fullmatch(entry) and ip_of(entry) is None:
            raise AuthConfigError(
                f"{label}: {entry} is not a host name; list names such as minibrain.corp.example or "
                "*.corp.example, without a scheme or port"
            )
    return entries


def hosts_of(section: dict[str, Any]) -> KnownHosts:
    given = os.environ.get(HOSTS_ENV, "").strip()
    entries = entries_of(given, HOSTS_ENV) if given else entries_of(section.get("hosts"), HOSTS)
    return KnownHosts(
        names=frozenset(entry for entry in entries if not entry.startswith("*.")),
        suffixes=tuple(entry[1:] for entry in entries if entry.startswith("*.")),
    )


def load_hosts() -> KnownHosts:
    return hosts_of(config_section("server"))


def covers_loopback(networks: tuple[Network, ...]) -> bool:
    return any(
        network.overlaps(loopback)
        for network in networks
        for loopback in LOOPBACK_NETWORKS
        if network.version == loopback.version
    )


def host_warnings(auth: AuthConfig, hosts: KnownHosts) -> list[str]:
    found = []
    if auth.proxy is not None and not hosts.listed and covers_loopback(auth.proxy.networks):
        found.append(REBINDING)
    redirect = auth.oidc.redirect_url if auth.oidc is not None else None
    if redirect and not hosts.allows(urlsplit(redirect).netloc):
        found.append(f"auth.oidc.redirect_url names {urlsplit(redirect).hostname}, which server.hosts does not list")
    return found

import ipaddress
import os
import socket
from collections.abc import Iterable, Sequence

import httpcore
import httpx

SocketOption = tuple[int, int, int] | tuple[int, int, bytes | bytearray] | tuple[int, int, None, int]
OFF_LIMITS = "an address on this machine or a cloud metadata service"
METADATA_NETWORKS = (ipaddress.ip_network("fd00:ec2::/32"),)
IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address


class AddressRefused(httpcore.ConnectError):
    pass


def addresses_of(host: str) -> list[str]:
    try:
        return sorted({str(info[4][0]) for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)})
    except (OSError, UnicodeError):
        return []


def carried(found: IPAddress) -> list[IPAddress]:
    if not isinstance(found, ipaddress.IPv6Address):
        return [found]
    inside = [found.ipv4_mapped, found.sixtofour, found.teredo[1] if found.teredo else None]
    return [address for address in inside if address is not None] or [found]


def unusable(found: IPAddress) -> bool:
    metadata = any(found.version == network.version and found in network for network in METADATA_NETWORKS)
    return metadata or found.is_link_local or found.is_unspecified or found.is_multicast or found.is_reserved


def off_limits(address: str, loopback: bool = False) -> bool:
    try:
        found = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return True
    return any(not loopback if inner.is_loopback else unusable(inner) for inner in carried(found))


def literal_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    return True


def written_off_limits(host: str) -> bool:
    bare = host.strip().removeprefix("[").removesuffix("]")
    return literal_address(bare) and off_limits(bare, loopback=True)


def reachable(host: str, loopback: bool = False) -> list[str]:
    found = addresses_of(host)
    if not found:
        raise AddressRefused(f"{host} does not resolve to any address")
    refused = next((address for address in found if off_limits(address, loopback)), None)
    if refused is not None:
        raise AddressRefused(f"{host} resolves to {refused}, {OFF_LIMITS}")
    return found


class PinnedBackend(httpcore.NetworkBackend):
    def __init__(self, loopback: bool = False) -> None:
        self.direct = httpcore.SyncBackend()
        self.loopback = loopback

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[SocketOption] | None = None,
    ) -> httpcore.NetworkStream:
        failure: httpcore.ConnectError | None = None
        for address in reachable(host, self.loopback):
            try:
                return self.direct.connect_tcp(address, port, timeout, local_address, socket_options)
            except httpcore.ConnectError as error:
                failure = error
        raise failure or AddressRefused(f"{host} could not be reached")

    def connect_unix_socket(
        self, path: str, timeout: float | None = None, socket_options: Iterable[SocketOption] | None = None
    ) -> httpcore.NetworkStream:
        raise AddressRefused("a unix socket is never reached this way")

    def sleep(self, seconds: float) -> None:
        self.direct.sleep(seconds)


class PinnedTransport(httpx.HTTPTransport):
    def __init__(self, loopback: bool = False) -> None:
        super().__init__(trust_env=False)
        backend = PinnedBackend(loopback)
        self._pool = httpcore.ConnectionPool(ssl_context=httpx.create_ssl_context(), network_backend=backend)


def pinned_client(timeout: float) -> httpx.Client:
    return httpx.Client(transport=PinnedTransport(), timeout=timeout, follow_redirects=False, trust_env=False)


def refusal_of(error: Exception) -> AddressRefused | None:
    found: BaseException | None = error
    while found is not None:
        if isinstance(found, AddressRefused):
            return found
        found = found.__cause__ or found.__context__
    return None


PROXY_ENV = "MINIBRAIN_OUTBOUND_PROXY"
NO_PROXY_ENV = "MINIBRAIN_OUTBOUND_NO_PROXY"
LOCAL_NAMES = frozenset({"localhost", "localhost.localdomain"})


def outbound_proxy() -> str | None:
    return os.environ.get(PROXY_ENV, "").strip() or None


def bypass_list() -> tuple[str, ...]:
    entries = os.environ.get(NO_PROXY_ENV, "").split(",")
    return tuple(entry.strip().lower().lstrip(".") for entry in entries if entry.strip())


def loopback_literal(host: str) -> bool:
    try:
        return ipaddress.ip_address(host.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def goes_direct(host: str, bypass: Sequence[str]) -> bool:
    name = host.lower().rstrip(".")
    if name in LOCAL_NAMES or loopback_literal(name):
        return True
    return any(name == entry or name.endswith(f".{entry}") for entry in bypass)


def refuse_through_proxy(host: str) -> None:
    refused = next((address for address in addresses_of(host) if off_limits(address)), None)
    if refused is not None:
        reason = AddressRefused(f"{host} resolves to {refused}, {OFF_LIMITS}")
        raise httpx.ConnectError(str(reason)) from reason


class ProxiedTransport(httpx.BaseTransport):
    def __init__(self, proxy: str, direct: httpx.BaseTransport) -> None:
        self.direct = direct
        self.proxied = httpx.HTTPTransport(proxy=httpx.Proxy(proxy), trust_env=False)
        self.bypass = bypass_list()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if goes_direct(host, self.bypass):
            return self.direct.handle_request(request)
        refuse_through_proxy(host)
        return self.proxied.handle_request(request)

    def close(self) -> None:
        self.direct.close()
        self.proxied.close()


def provider_transport() -> httpx.BaseTransport:
    direct = PinnedTransport(loopback=True)
    proxy = outbound_proxy()
    return direct if proxy is None else ProxiedTransport(proxy, direct)

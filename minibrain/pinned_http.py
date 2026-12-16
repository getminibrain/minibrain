import ipaddress
import socket
from collections.abc import Iterable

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
    return any(unusable(inner) or (inner.is_loopback and not loopback) for inner in carried(found))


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

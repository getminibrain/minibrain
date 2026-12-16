import asyncio
import ipaddress
import socket

from aiohttp.abc import AbstractResolver, ResolveResult

from minibrain.pinned_http import AddressRefused, reachable


def family_of(address: str) -> socket.AddressFamily:
    return socket.AF_INET6 if ipaddress.ip_address(address.split("%", 1)[0]).version == 6 else socket.AF_INET


class PinnedResolver(AbstractResolver):
    def __init__(self, loopback: bool = True) -> None:
        self.loopback = loopback

    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
    ) -> list[ResolveResult]:
        try:
            found = await asyncio.to_thread(reachable, host, self.loopback)
        except AddressRefused as error:
            raise OSError(str(error)) from error
        wanted = [address for address in found if family in (socket.AF_UNSPEC, family_of(address))]
        if not wanted:
            raise OSError(f"{host} has no address of the requested family")
        return [
            ResolveResult(
                hostname=host,
                host=address,
                port=port,
                family=family_of(address),
                proto=0,
                flags=socket.AI_NUMERICHOST,
            )
            for address in wanted
        ]

    async def close(self) -> None:
        return None

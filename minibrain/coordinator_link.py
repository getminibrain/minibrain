import logging
import socket

import httpx

GATEWAY_KEY_ENV = "MINIBRAIN_GATEWAY_TOKEN"
REFUSED_TOKENS = (401, 403)


def causes(error: BaseException) -> list[BaseException]:
    found: list[BaseException] = []
    current: BaseException | None = error
    while current is not None and current not in found:
        found.append(current)
        current = current.__cause__ or current.__context__
    return found


def reason_of(error: BaseException) -> str:
    if isinstance(error, httpx.HTTPStatusError):
        response = error.response
        return f"it answered {response.status_code} {response.reason_phrase}".rstrip()
    chain = causes(error)
    if any(isinstance(item, httpx.TimeoutException | TimeoutError) for item in chain):
        return "timed out"
    if any(isinstance(item, ConnectionRefusedError) for item in chain):
        return "connection refused"
    if any(isinstance(item, socket.gaierror) for item in chain):
        return "name not found"
    return str(error) or type(error).__name__


def token_refused(error: BaseException) -> bool:
    return isinstance(error, httpx.HTTPStatusError) and error.response.status_code in REFUSED_TOKENS


class CoordinatorLink:
    def __init__(self, logger: logging.Logger, place: str, flag: str, token: str | None = None) -> None:
        self.logger = logger
        self.place = place
        self.flag = flag
        self.token = token
        self.said: str | None = None

    def check_of(self, error: BaseException) -> str:
        if self.token is not None and token_refused(error):
            return f"check {self.token}"
        return f"check {self.flag} and that minibrain coordinator runs there"

    def lost(self, error: BaseException, serving: str | None = None) -> None:
        parts = [f"cannot reach the coordinator {self.place} ({reason_of(error)})", serving, self.check_of(error)]
        self.tell(logging.WARNING, "; ".join(part for part in parts if part))

    def tell(self, level: int, text: str) -> None:
        if text != self.said:
            self.logger.log(level, "%s", text)
            self.said = text

    def back(self) -> None:
        if self.said is not None:
            self.logger.warning("coordinator reachable again %s", self.place)
            self.said = None

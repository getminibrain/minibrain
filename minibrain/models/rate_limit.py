import re
import time
from collections.abc import Iterator
from contextlib import contextmanager

import httpx

from minibrain.ml.context import emit
from minibrain.models import hub

TOO_MANY_REQUESTS = 429
RESET_SECONDS = re.compile(r";\s*t=(\d{1,9})")
DEFAULT_WAIT = 60
LONGEST_WAIT = 600
WAITS_PER_FILE = 6


class HubLimitedError(Exception):
    pass


def limited(response: httpx.Response) -> bool:
    return response.status_code == TOO_MANY_REQUESTS


def asked_wait(response: httpx.Response) -> int:
    asked = [int(seconds) for seconds in RESET_SECONDS.findall(response.headers.get("ratelimit", ""))]
    after = response.headers.get("retry-after", "").strip()
    if re.fullmatch(r"\d{1,9}", after):
        asked.append(int(after))
    return min(max(asked, default=DEFAULT_WAIT) + 1, LONGEST_WAIT)


def token_hint() -> str:
    return "" if hub.token() else "; a free HF_TOKEN on the minibrain server raises the limit"


@contextmanager
def patient_stream(client: httpx.Client, url: str, headers: dict[str, str]) -> Iterator[httpx.Response]:
    for _ in range(WAITS_PER_FILE):
        with client.stream("GET", url, headers=headers) as response:
            if not limited(response):
                yield response
                return
            wait = asked_wait(response)
        message = f"{hub.endpoint()} is limiting downloads, continuing in {wait} s{token_hint()}"
        emit("transfer.wait", message, "warning", seconds=wait)
        time.sleep(wait)
    raise HubLimitedError(f"{hub.endpoint()} is still limiting downloads, retry later{token_hint()}")

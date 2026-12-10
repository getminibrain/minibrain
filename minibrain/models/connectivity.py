import threading
import time

import httpx

from minibrain.models import hub
from minibrain.outbound import OutboundRefusedError, Rule, outbound_client

PROBE_SECONDS = 60.0
PROBE_TIMEOUT = 3.0


class Connectivity:
    def __init__(self) -> None:
        self.checked_at = 0.0
        self.online: bool | None = None
        self.lock = threading.Lock()

    def check(self, rule: Rule) -> bool | None:
        if hub.offline():
            return False
        with self.lock:
            if time.monotonic() - self.checked_at < PROBE_SECONDS:
                return self.online
            try:
                with outbound_client(rule, timeout=PROBE_TIMEOUT, follow_redirects=True) as client:
                    response = client.head(f"{hub.endpoint()}/api/models")
                self.online = response.status_code < 500
            except (httpx.HTTPError, OutboundRefusedError):
                self.online = False
            self.checked_at = time.monotonic()
            return self.online


CONNECTIVITY = Connectivity()

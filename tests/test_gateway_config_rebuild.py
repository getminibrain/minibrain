import threading
import time
from typing import Any

import pytest

from minibrain.gateway import config as gateway_config
from minibrain.gateway.config import GatewayConfig, LocalConfig
from tests.conftest import Harness


class Pausing:
    def __init__(self, newer_done: threading.Event) -> None:
        self.newer_done = newer_done
        self.first = threading.Event()

    def monotonic(self) -> float:
        if threading.current_thread().name == "older" and not self.first.is_set():
            self.first.set()
            self.newer_done.wait(0.5)
        return time.monotonic()


def test_an_older_rebuild_never_replaces_a_newer_config(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    built = iter(["older", "newer"])
    newer_done = threading.Event()
    clock = Pausing(newer_done)

    def build(*_args: Any) -> GatewayConfig:
        return GatewayConfig(version=next(built))

    monkeypatch.setattr(gateway_config, "advance_moves", lambda _session: None)
    monkeypatch.setattr(gateway_config, "build_config", build)
    monkeypatch.setattr(gateway_config, "registered_replicas", lambda _session, _problems: {})
    monkeypatch.setattr(gateway_config, "time", clock)
    source = LocalConfig(harness.sessions, harness.app.state.store, harness.settings, harness.app.state.auth)
    older = threading.Thread(target=source.rebuild, name="older")
    older.start()
    assert clock.first.wait(5)

    def rebuild_newer() -> None:
        source.rebuild()
        newer_done.set()

    newer = threading.Thread(target=rebuild_newer, name="newer")
    newer.start()
    older.join(5)
    newer.join(5)
    assert source.config.version == "newer"

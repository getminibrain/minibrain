import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import httpx

from minibrain.mcp.calls import detail_of, segment
from minibrain.model_file.spec import ModelFileError, ModelFileSpec, load

POLL_SECONDS = 10.0
MET = 0
MISSED = 1
REFUSED = 2
FAILED = 3
EXIT_CODES = {"met": MET, "no_target": MET, "missed": MISSED, "failed": FAILED}
FOLLOWED = ("dataset_version_id", "baseline", "trained")

Say = Callable[[str], None]
Wait = Callable[[float], None]


class Refused(Exception):
    pass


class Http(Protocol):
    def request(self, method: str, url: str, *, params: Any = ..., json: Any = ...) -> Any: ...


@dataclass
class Run:
    http: Http
    say: Say
    wait: Wait = time.sleep
    poll: float = POLL_SECONDS
    timeout: float | None = None
    breaking: bool = False
    trace_id: str | None = None
    said: set[str] = field(default_factory=set)

    def call(self, method: str, path: str, **options: Any) -> Any:
        try:
            response = self.http.request(method, path, **options)
        except httpx.HTTPError as error:
            raise Refused(f"cannot reach the coordinator: {error}") from error
        if response.status_code >= 400:
            raise Refused(f"the coordinator refused it ({response.status_code}): {detail_of(response)}")
        return response.json()

    def once(self, text: str) -> None:
        if text not in self.said:
            self.said.add(text)
            self.say(text)

    def apply(self, wanted: ModelFileSpec) -> None:
        body = wanted.model_dump(mode="json", by_alias=True)
        params = {"breaking": "true"} if self.breaking else None
        applied = self.call("PUT", f"/api/models/{segment(wanted.address)}/file", json=body, params=params)
        changes = applied.get("changes") or []
        self.say(f"{wanted.address}: {'; '.join(changes) if changes else 'no changes'}")

    def follow(self, wanted: ModelFileSpec) -> int:
        recipe = wanted.recipe.model_dump(mode="json", exclude_none=True) if wanted.recipe is not None else None
        request: dict[str, Any] = {"recipe": recipe}
        deadline = time.monotonic() + self.timeout if self.timeout is not None else None
        while True:
            step = self.call("POST", f"/api/models/{segment(wanted.address)}/run", json=request)
            self.once(f"{wanted.address}: {step['message']}")
            if step["done"]:
                return EXIT_CODES.get(str(step["phase"]), FAILED)
            request |= {key: step.get(key) for key in FOLLOWED}
            if deadline is not None and time.monotonic() > deadline:
                self.say(f"{wanted.address}: gave up waiting after {self.timeout:g} seconds; the jobs keep running")
                return FAILED
            self.wait(self.poll)

    def file(self, path: Path) -> int:
        try:
            wanted = load(path)
        except ModelFileError as error:
            self.say(f"{path}: {error}")
            return REFUSED
        if self.trace_id is not None:
            self.say(f"{wanted.address}: trace {self.trace_id}")
        try:
            self.apply(wanted)
            return self.follow(wanted)
        except Refused as error:
            self.say(f"{wanted.address}: {error}")
            return REFUSED

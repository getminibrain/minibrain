import os
import shutil
from pathlib import Path
from typing import Any

import httpx

from minibrain.data.names_models import NamesChoice
from minibrain.ml.context import JobSpec, emit, run_child, write_result
from minibrain.models.sources import HubSource
from minibrain.models.transfer import ChecksumError, Target, hub_errors, hub_ready, install, write_manifest
from minibrain.outbound import OutboundRefusedError, outbound_client, rule_of

TIMEOUT = httpx.Timeout(30.0, read=300.0)
OFFLINE = (
    "Offline: the names model needs a connection. Copy its folder from a connected install into the pii folder of "
    "the coordinator's home instead."
)


def fetch(choice: NamesChoice, out: Path, staging: Path, client: httpx.Client) -> list[dict[str, Any]]:
    files = list(choice.files)
    with hub_errors(choice.repo, choice.revision):
        source = HubSource(choice.repo, choice.revision, files, client)
        ready = hub_ready(source, choice.name, False, OFFLINE)
        recorded, _ = install(source, files, Target(out=staging), "downloading", ChecksumError, ready)
    write_manifest(staging, {"repo": choice.repo, "revision": choice.revision, "files": recorded})
    if out.exists():
        shutil.rmtree(out)
    os.replace(staging, out)
    return recorded


def choice_of(spec: JobSpec) -> NamesChoice:
    raw = spec.raw
    return NamesChoice(raw["name"], raw["repo"], raw["revision"], raw["version"], tuple(raw["files"]))


def main(spec: JobSpec) -> None:
    choice = choice_of(spec)
    with outbound_client(rule_of(spec.raw.get("network")), timeout=TIMEOUT, follow_redirects=True) as client:
        recorded = fetch(choice, spec.path("out"), spec.path("staging"), client)
    write_result(spec, {"model": choice.name, "files": len(recorded), "size_bytes": choice.size_bytes})
    emit("names_model.done", f"Downloaded and checked {choice.name}", progress=1.0, files=len(recorded))


if __name__ == "__main__":
    run_child(main, (OutboundRefusedError,))

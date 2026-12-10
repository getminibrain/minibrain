from typing import Any

import httpx

from minibrain.ml.context import JobSpec, emit, run_child, write_result
from minibrain.models.sources import HubSource
from minibrain.models.transfer import ChecksumError, Target, hub_errors, hub_ready, install
from minibrain.outbound import OutboundRefusedError, outbound_client, rule_of

TIMEOUT = httpx.Timeout(30.0, read=300.0)
OFFLINE = "Offline: downloads need a connection. Import the model files instead."


def main(spec: JobSpec) -> None:
    target = Target.of(spec)
    files: list[dict[str, Any]] = spec.raw["files"]
    repo, revision = spec.raw["repo"], spec.raw["revision"]
    rule = rule_of(spec.raw.get("network"))
    with outbound_client(rule, timeout=TIMEOUT, follow_redirects=True) as client, hub_errors(repo, revision):
        source = HubSource(repo, revision, files, client)
        ready = hub_ready(source, spec.raw["name"], bool(spec.raw.get("gated")), OFFLINE)
        recorded, _ = install(source, files, target, "downloading", ChecksumError, ready)
    target.finish({"repo": repo, "revision": revision, "files": recorded})
    size = sum(int(entry["size"]) for entry in files)
    write_result(spec, {"files": recorded, "size_bytes": size, "revision": revision})
    emit("download.done", f"Downloaded and checked {len(files)} files", progress=1.0, files=len(files), bytes=size)


if __name__ == "__main__":
    run_child(main, (OutboundRefusedError,))

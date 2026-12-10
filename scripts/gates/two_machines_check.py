import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from release_smoke import Api, SmokeError, answer, available, demo_model, wait

BASE, TOKEN, WORKER = sys.argv[1], sys.argv[2], sys.argv[3]
POOL = "gpu"


def note(text: str) -> None:
    print(f"ok: {text}", flush=True)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeError(message)
    note(message)


def waiting(api: Api) -> dict[str, object] | None:
    found = api.call("GET", "/api/compute/join-requests")
    return found[0] if found else None


def worker_node(api: Api) -> dict[str, object] | None:
    for pool in api.call("GET", "/api/compute/pools"):
        if pool["name"] != POOL:
            continue
        for node in pool["nodes"]:
            if node["online"] and "worker" in node["roles"]:
                return node
    return None


def pool_engine(api: Api, slug: str) -> dict[str, object] | None:
    for pool in api.call("GET", "/api/compute/pools"):
        if pool["name"] != POOL:
            continue
        for engine in pool["engines"]:
            if engine["state"] == "ready" and any(item.get("model") == slug for item in engine["serves"]):
                return engine
    return None


def journey() -> None:
    api = Api.at(BASE)
    api.sign_up(TOKEN)
    request = wait(lambda: waiting(api), 240, "the worker's join request")
    require(request["host"] == WORKER, f"the request comes from {WORKER}")
    api.call("POST", f"/api/compute/join-requests/{request['id']}/approve", {"pool": POOL})
    node = wait(lambda: worker_node(api), 240, f"{WORKER} online in pool {POOL}")
    require(node["host"] == WORKER, f"{WORKER} is online in pool {POOL}")

    catalog = api.call("GET", "/api/catalog")
    key = catalog["demo_base"]
    entry = next(item for item in catalog["entries"] if item["id"] == key)
    api.call("POST", f"/api/catalog/{key}/download", {"variant": entry["variants"][0]["id"], "accept_license": True})
    wait(lambda: available(api, key), 3600, f"{key} to download")
    slug = demo_model(api, key)
    wait(lambda: api.version(slug, 0), 3600, "version 0 to be scored")
    note(f"{slug} v0 is scored")

    api.call("POST", f"/api/models/{slug}/versions/0/promote", {"pool": POOL, "replicas": 1})
    scope = {"name": "two machines", "models": [{"kind": "custom", "key": slug}]}
    secret = api.call("POST", "/api/keys", scope)["secret"]
    text = wait(lambda: answer(BASE, secret, slug), 1200, "an answer from /v1")
    note(f"/v1 answered: {text!r}")

    engine = wait(lambda: pool_engine(api, slug), 120, f"an engine for {slug} in pool {POOL}")
    require(engine["host"] == WORKER, f"the engine runs on {WORKER}, not on the coordinator")
    require(str(engine["url"]).startswith(f"https://{WORKER}:"), f"the engine answers over TLS at {engine['url']}")
    print(f"ENGINE_URL={engine['url']}", flush=True)


try:
    journey()
except (SmokeError, httpx.HTTPError, StopIteration, KeyError) as error:
    traceback.print_exc()
    print(f"FAILED: {error}", file=sys.stderr, flush=True)
    raise SystemExit(1) from error

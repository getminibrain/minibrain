import argparse
import json
import re
import subprocess
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from scripts.release_smoke import MODEL, Api, SmokeError, wait
from scripts.release_smoke import QUESTION as TRAVEL_QUESTION

MIB = 2**20
SMI = ["nvidia-smi", "--query-gpu=index,memory.used,memory.total,utilization.gpu", "--format=csv,noheader,nounits"]
FREED_MIB = 2048
TP_FLAGS = ("--tp-size", "--tensor-parallel-size")
WEIGHTS_LOADED = re.compile(r"(?:mem usage=|loading took )([\d.]+) ?Gi?B")
QUESTION = "What is a mortgage?"
DONE = ("succeeded", "failed", "cancelled")
STRATEGIES = ("lora", "qlora")


class CheckError(Exception):
    pass


@dataclass(frozen=True)
class Gpu:
    index: int
    used_mib: int
    total_mib: int
    util: int


def parse_gpus(text: str) -> list[Gpu]:
    found = []
    for line in text.strip().splitlines():
        index, used, total, util = (int(part.strip()) for part in line.split(","))
        found.append(Gpu(index, used, total, util))
    return found


def read_gpus() -> list[Gpu]:
    try:
        done = subprocess.run(SMI, capture_output=True, text=True, timeout=10, check=True)
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_gpus(done.stdout)


@dataclass
class Sampler:
    read: Callable[[], list[Gpu]] = read_gpus
    every: float = 1.0
    peaks: dict[int, int] = field(default_factory=dict)
    busy: set[int] = field(default_factory=set)
    latest: list[Gpu] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def start(self) -> None:
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self) -> None:
        while True:
            self.take(self.read())
            time.sleep(self.every)

    def take(self, gpus: list[Gpu]) -> None:
        with self.lock:
            self.latest = gpus
            for gpu in gpus:
                self.peaks[gpu.index] = max(self.peaks.get(gpu.index, 0), gpu.used_mib)
                if gpu.util > 0:
                    self.busy.add(gpu.index)

    def reset(self) -> None:
        with self.lock:
            self.peaks = {}
            self.busy = set()

    def snapshot(self) -> list[dict[str, int]]:
        with self.lock:
            return [
                {"gpu": g.index, "used_mib": g.used_mib, "total_mib": g.total_mib, "util": g.util} for g in self.latest
            ]

    def free(self, gpus: list[int]) -> bool:
        with self.lock:
            used = {gpu.index: gpu.used_mib for gpu in self.latest}
        return all(used.get(index, 0) < FREED_MIB for index in gpus)


def ratio(measured_mib: int, planned_bytes: int | None) -> float | None:
    return None if not planned_bytes else round(measured_mib * MIB / planned_bytes, 2)


def tp_processes(listing: str, size: int) -> list[str]:
    wanted = [f"{flag} {size}" for flag in TP_FLAGS] + [f"{flag}={size}" for flag in TP_FLAGS]
    return [line for line in listing.splitlines() if any(flag in line for flag in wanted)]


def weights_loaded(lines: list[str]) -> list[float]:
    return [float(found.group(1)) for line in lines if (found := WEIGHTS_LOADED.search(line))]


def serves(engine: str, key: str) -> bool:
    return engine == key or engine.startswith(f"{key}@")


@dataclass
class Day:
    api: Api
    base: str
    sampler: Sampler
    results: Path
    pool: str

    def record(self, step: str, run: Callable[[], dict[str, Any]]) -> bool:
        started = time.monotonic()
        try:
            facts, ok = run(), True
        except (CheckError, SmokeError, httpx.HTTPError, KeyError, StopIteration) as error:
            facts, ok = {"error": str(error)}, False
        line = {
            "step": step,
            "ok": ok,
            "seconds": round(time.monotonic() - started, 1),
            "at": datetime.now(UTC).strftime("%H:%M:%S"),
            "gpu": self.sampler.snapshot(),
        } | facts
        with self.results.open("a") as out:
            out.write(json.dumps(line) + "\n")
        print(f"[{line['at']}] {'PASS' if ok else 'FAIL'} {step} ({line['seconds']} s) {json.dumps(facts)}", flush=True)
        return ok

    def rows(self) -> dict[str, dict[str, Any]]:
        return {row["key"]: row for row in self.api.call("GET", "/api/models")}

    def download(self, variant: str) -> str:
        catalog_id = variant.split(":")[0]
        try:
            body = {"variant": variant, "accept_license": True}
            return str(self.api.call("POST", f"/api/catalog/{catalog_id}/download", body)["key"])
        except SmokeError as error:
            if " 409:" not in str(error):
                raise
        matches = [row["key"] for row in self.rows().values() if row.get("catalog_id") == catalog_id]
        if len(matches) != 1:
            raise CheckError(f"{variant} is already downloaded but its key is unclear: {matches}")
        return matches[0]

    def available(self, key: str) -> bool:
        state = self.rows()[key]["availability"]["state"]
        if state == "failed":
            raise CheckError(f"{key} failed to download")
        return state == "available"

    def engine_gpus(self, key: str) -> list[list[int]]:
        copies: list[list[int]] = []
        for pool in self.api.call("GET", "/api/compute/pools"):
            for node in pool["nodes"]:
                held = node.get("engine_gpus", {})
                copies.extend(gpus for name, held_by in held.items() if serves(name, key) for gpus in held_by)
        return copies

    def copies(self, key: str, enough: Callable[[int], bool]) -> list[list[int]] | None:
        found = self.engine_gpus(key)
        return found if found and enough(len(found)) else None

    def engine_log(self, key: str) -> list[str]:
        lines: list[str] = []
        for pool in self.api.call("GET", "/api/compute/pools"):
            for engine in pool["engines"]:
                if engine["base_model"] == key or key in engine.get("serves", []):
                    log = self.api.call("GET", f"/api/compute/engines/{engine['id']}/log")
                    lines.extend(f"{line['message']} {line.get('detail') or ''}" for line in log["lines"])
        return lines

    def secret(self, key: str, kind: str) -> str:
        body = {"name": f"gpu-day {key} {time.time():.0f}", "models": [{"kind": kind, "key": key.split("@")[0]}]}
        return str(self.api.call("POST", "/api/keys", body)["secret"])

    def ask(self, secret: str, model: str, text: str = TRAVEL_QUESTION, tokens: int = 32) -> dict[str, Any] | None:
        body = {"model": model, "messages": [{"role": "user", "content": text}], "max_tokens": tokens}
        headers = {"Authorization": f"Bearer {secret}"}
        response = httpx.post(f"{self.base}/v1/chat/completions", json=body, headers=headers, timeout=600)
        if response.status_code in (401, 404, 503):
            return None
        if response.status_code != 200:
            raise CheckError(f"/v1 answered {response.status_code}: {response.text[:300]}")
        return dict(response.json())

    def deploy(self, key: str, deployed: bool, replicas: int | None = None) -> None:
        body: dict[str, Any] = {"deployed": deployed, "pool": self.pool}
        if replicas is not None:
            body["replicas"] = replicas
        self.api.call("POST", f"/api/models/{key}/deploy", body)

    def jobs(self, slug: str, kind: str) -> list[dict[str, Any]]:
        return list(self.api.call("GET", f"/api/jobs?model={slug}&kind={kind}&limit=50")["items"])

    def job_of(self, slug: str, kind: str, version: int) -> dict[str, Any] | None:
        found = [job for job in self.jobs(slug, kind) if job["version"] == version]
        return max(found, key=lambda job: job["id"]) if found else None

    def usage(self, job_id: int) -> dict[str, Any]:
        return dict(self.api.call("GET", f"/api/jobs/{job_id}/usage"))

    def version(self, slug: str, number: int) -> dict[str, Any]:
        return next(row for row in self.api.call("GET", f"/api/models/{slug}/versions") if row["number"] == number)


def serve_check(day: Day, args: argparse.Namespace) -> dict[str, Any]:
    key = day.download(args.variant)
    wait(lambda: day.available(key), args.timeout, f"{key} to download")
    placement = day.api.call("GET", f"/api/models/{key}/placement")
    fit = next((pool["fit"] for pool in placement["pools"] if pool["name"] == day.pool), {})
    facts: dict[str, Any] = {"key": key, "fit": {name: fit.get(name) for name in ("level", "gpus", "each_bytes")}}
    facts["fit"]["experts_in_ram"] = fit.get("experts_in_ram")
    if args.experts_in_ram and not fit.get("experts_in_ram"):
        raise CheckError(f"Deploy plans the whole model on the GPU, not experts in RAM: {fit}")
    day.sampler.reset()
    day.deploy(key, True, args.replicas)
    secret = day.secret(key, "base")
    started = time.monotonic()
    first = wait(lambda: day.ask(secret, key), args.timeout, f"{key} to answer /v1")
    facts["first_answer_s"] = round(time.monotonic() - started, 1)
    facts["answer"] = first["choices"][0]["message"]["content"]
    copies = wait(lambda: day.copies(key, lambda count: count >= args.replicas), 120, "its engine GPUs")
    facts["engine_gpus"] = copies
    if any(len(gpus) != args.gpus for gpus in copies) or len({tuple(gpus) for gpus in copies}) != len(copies):
        raise CheckError(f"expected {args.replicas} copies on {args.gpus} GPUs each, got {copies}")
    if args.gpus > 1:
        listing = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True, check=True).stdout
        if not tp_processes(listing, args.gpus):
            raise CheckError(f"no engine process runs with tensor parallelism {args.gpus}")
    facts["weights_loaded_gb"] = weights_loaded(day.engine_log(key))
    facts |= burst(day, secret, key, args.calls)
    facts["peak_mib"] = {str(gpu): day.sampler.peaks.get(gpu) for copy in copies for gpu in copy}
    facts["planned_each_mib"] = (fit.get("each_bytes") or 0) // MIB
    if args.scale_to is not None:
        facts |= scale(day, key, copies, args.scale_to)
    if not args.keep:
        held = [gpu for copy in day.engine_gpus(key) for gpu in copy]
        day.deploy(key, False)
        started = time.monotonic()
        wait(lambda: day.sampler.free(held), 180, f"GPUs {held} to free after undeploy")
        facts["freed_s"] = round(time.monotonic() - started, 1)
    return facts


def burst(day: Day, secret: str, key: str, calls: int) -> dict[str, Any]:
    if calls <= 0:
        return {}
    day.sampler.reset()
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=min(calls, 32)) as pool:
        answers = list(pool.map(lambda _: day.ask(secret, key, QUESTION, 128), range(calls)))
    seconds = time.monotonic() - started
    tokens = sum(answer["usage"]["completion_tokens"] for answer in answers if answer)
    failed = sum(1 for answer in answers if answer is None)
    if failed:
        raise CheckError(f"{failed} of {calls} parallel calls got no answer")
    return {
        "calls": calls,
        "calls_per_s": round(calls / seconds, 1),
        "tokens_per_s": round(tokens / seconds, 1),
        "busy_gpus": sorted(day.sampler.busy),
    }


def scale(day: Day, key: str, copies: list[list[int]], replicas: int) -> dict[str, Any]:
    day.deploy(key, True, replicas)
    started = time.monotonic()
    left = wait(lambda: day.copies(key, lambda count: count == replicas), 300, "the scale-down")
    dropped = [gpu for copy in copies if copy not in left for gpu in copy]
    wait(lambda: day.sampler.free(dropped), 180, f"GPUs {dropped} to free after the scale-down")
    return {"scaled_to": left, "scale_freed_s": round(time.monotonic() - started, 1)}


def custom_model(day: Day, key: str, dataset: str, name: str) -> str:
    existing = [row["key"] for row in day.rows().values() if row.get("name") == name]
    if existing:
        return existing[0]
    body = MODEL | {"base_model": key, "name": name, "dataset": dataset}
    return str(day.api.call("POST", "/api/models", body)["slug"])


def watch_job(day: Day, job_id: int) -> dict[str, Any]:
    usage: dict[str, Any] = {}
    while (job := day.api.call("GET", f"/api/jobs/{job_id}"))["status"] not in DONE:
        if job["status"] == "running" and job["kind"] == "train":
            usage = day.usage(job_id) or usage
        time.sleep(5)
    if job["status"] != "succeeded":
        raise CheckError(f"job {job_id} ended {job['status']}: {job.get('error')}")
    return usage


def v0(day: Day, slug: str, timeout: float) -> dict[str, Any]:
    job = wait(lambda: day.job_of(slug, "eval", 0), 120, "the v0 scoring job")
    day.sampler.reset()
    watch_job(day, job["id"])
    wait(lambda: day.version(slug, 0)["status"] == "ready", timeout, "v0 to be scored")
    gpus = sorted(day.sampler.busy)
    return {"v0_score": day.version(slug, 0)["score"], "v0_gpus": gpus, "v0_peak_mib": peaks(day, gpus)}


def peaks(day: Day, gpus: list[int]) -> dict[str, int | None]:
    return {str(gpu): day.sampler.peaks.get(gpu) for gpu in gpus}


def plan_of(day: Day, slug: str, query: dict[str, Any]) -> dict[str, Any]:
    plan = day.api.call("GET", f"/api/models/{slug}/training-plan?{httpx.QueryParams(query)}")
    chosen = plan.get("chosen")
    if chosen is None:
        raise CheckError(f"the planner refused: {plan.get('note') or plan.get('basis')}")
    return {
        "label": chosen["label"],
        "devices": chosen["devices"],
        "peak_bytes": chosen["peak_bytes"],
        "rows": plan["rows"],
        "general_rows": plan["general_rows"],
    }


def interrupt(day: Day, job_id: int, args: argparse.Namespace, gpus: list[int]) -> dict[str, Any]:
    wait(lambda: day.api.call("GET", f"/api/jobs/{job_id}")["progress"] >= args.at, args.timeout, "progress")
    before = day.api.call("GET", f"/api/jobs/{job_id}")["progress"]
    started = time.monotonic()
    if args.cancel:
        day.api.call("POST", f"/api/jobs/{job_id}/cancel", {})
        wait(lambda: day.api.call("GET", f"/api/jobs/{job_id}")["status"] == "cancelled", 120, "the cancel")
        wait(lambda: day.sampler.free(gpus), 120, f"GPUs {gpus} to free after the cancel")
        return {"cancelled_at": before, "cancel_freed_s": round(time.monotonic() - started, 1)}
    day.api.call("POST", f"/api/jobs/{job_id}/pause", {})
    wait(lambda: day.api.call("GET", f"/api/jobs/{job_id}")["status"] == "paused", 600, "the pause")
    paused_s = round(time.monotonic() - started, 1)
    day.api.call("POST", f"/api/jobs/{job_id}/resume", {})
    wait(lambda: day.api.call("GET", f"/api/jobs/{job_id}")["status"] == "running", 600, "the resume")
    wait(lambda: day.api.call("GET", f"/api/jobs/{job_id}")["progress"] > 0, 900, "progress after the resume")
    after = day.api.call("GET", f"/api/jobs/{job_id}")["progress"]
    return {"paused_at": before, "paused_s": paused_s, "resumed_progress": after}


def train_check(day: Day, args: argparse.Namespace) -> dict[str, Any]:
    key = day.download(args.variant)
    wait(lambda: day.available(key), args.timeout, f"{key} to download")
    slug = custom_model(day, key, args.dataset, args.name or f"GPU day {key}")
    facts: dict[str, Any] = {"slug": slug} | v0(day, slug, args.timeout)
    if args.v0_gpus and len(facts["v0_gpus"]) != args.v0_gpus:
        raise CheckError(f"v0 scoring took GPUs {facts['v0_gpus']}, expected {args.v0_gpus}")
    if args.v0_only:
        return facts
    recipe = {
        "method": args.method,
        "strategy": args.strategy,
        "max_rows": args.max_rows,
        "seed": args.seed,
        "general_share": args.general_share,
    }
    recipe = {name: value for name, value in recipe.items() if value is not None}
    facts["plan"] = plan_of(day, slug, recipe)
    if args.gpus and facts["plan"]["devices"] != args.gpus:
        raise CheckError(f"the planner chose {facts['plan']['label']}, expected {args.gpus} GPUs")
    number = day.api.call("POST", f"/api/models/{slug}/versions", {"kind": "lora"} | recipe)["number"]
    facts["version"] = number
    job = wait(lambda: day.job_of(slug, "train", number), 120, "the training job")
    started_states = ("running", *DONE)
    wait(lambda: day.api.call("GET", f"/api/jobs/{job['id']}")["status"] in started_states, args.timeout, "a start")
    day.sampler.reset()
    gpus = wait(lambda: day.usage(job["id"]).get("gpus"), 300, "the job's GPUs")
    facts["job"], facts["gpus"] = job["id"], gpus
    if args.cancel or args.pause:
        facts |= interrupt(day, job["id"], args, gpus)
    if args.cancel:
        return facts
    started = time.monotonic()
    watch_job(day, job["id"])
    facts["train_s"] = round(time.monotonic() - started, 1)
    facts["peak_mib"] = peaks(day, gpus)
    facts["ratio"] = {gpu: ratio(peak or 0, facts["plan"]["peak_bytes"]) for gpu, peak in facts["peak_mib"].items()}
    wait(lambda: day.version(slug, number)["status"] == "ready", args.timeout, f"v{number} to be scored")
    facts["score"] = day.version(slug, number)["score"]
    if args.general:
        facts["general"] = general(day, slug, number, args.timeout)
    if args.deploy:
        facts |= deployed_version(day, slug, number, args.timeout)
    return facts


def general(day: Day, slug: str, number: int, timeout: float) -> dict[str, Any]:
    def scored() -> dict[str, Any] | None:
        found = day.version(slug, number).get("general") or {}
        if found.get("state") == "failed":
            raise CheckError(f"general ability failed for v{number}")
        if found.get("state") == "none":
            day.api.call("POST", f"/api/models/{slug}/versions/{number}/general", {})
        return found if found.get("state") == "scored" else None

    found = wait(scored, timeout, f"general ability of v{number}")
    return {name: found.get(name) for name in ("score", "base_score", "change", "warning")}


def deployed_version(day: Day, slug: str, number: int, timeout: float) -> dict[str, Any]:
    day.api.call("POST", f"/api/models/{slug}/versions/{number}/promote", {})
    secret = day.secret(slug, "custom")
    started = time.monotonic()
    named = wait(lambda: day.ask(secret, f"{slug}@{number}", QUESTION, 96), timeout, f"{slug}@{number} to answer")
    plain = day.ask(secret, slug, QUESTION, 96)
    return {
        "deploy_s": round(time.monotonic() - started, 1),
        "engine_gpus": day.engine_gpus(f"{slug}@{number}") or day.engine_gpus(slug),
        "answer_named": named["choices"][0]["message"]["content"],
        "answer_plain": plain["choices"][0]["message"]["content"] if plain else None,
    }


def plan_check(day: Day, args: argparse.Namespace) -> dict[str, Any]:
    catalog = day.api.call("GET", "/api/catalog")
    variants = {variant["id"]: variant for entry in catalog["entries"] for variant in entry["variants"]}
    facts: dict[str, Any] = {}
    for wanted in args.variants:
        variant = variants[wanted]
        serve, train = variant.get("fit") or {}, variant.get("train_fit") or {}
        facts[wanted] = {
            "serve": [serve.get("level"), serve.get("gpus"), serve.get("experts_in_ram")],
            "train": [train.get("level"), train.get("gpus"), train.get("label")],
        }
    return facts


def undeploy_check(day: Day, args: argparse.Namespace) -> dict[str, Any]:
    held = sorted({gpu for copy in day.engine_gpus(args.key) for gpu in copy})
    day.deploy(args.key, False)
    started = time.monotonic()
    wait(lambda: day.sampler.latest and day.sampler.free(held), 180, f"GPUs {held} to free")
    return {"freed": held, "freed_s": round(time.monotonic() - started, 1)}


def setup_check(day: Day, args: argparse.Namespace) -> dict[str, Any]:
    day.api.call("POST", "/api/demo-data", {})
    keys = {variant: day.download(variant) for variant in args.variants}
    if args.sharing is not None:
        day.api.call("PUT", "/api/policies/gpu_sharing", {"value": args.sharing})
    return {"keys": keys}


def arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="GPU day checks against a running minibrain, one JSON line each.")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--results", type=Path, default=Path.home() / "gpu-day" / "results.jsonl")
    parser.add_argument("--pool", default="local")
    parser.add_argument("--setup-token", default=None, help="create the admin from this setup token first")
    parser.add_argument("--timeout", type=float, default=3600)
    checks = parser.add_subparsers(dest="check", required=True)

    setup = checks.add_parser("setup", help="demo data, start downloads, optionally set GPU sharing")
    setup.add_argument("variants", nargs="*")
    setup.add_argument("--sharing", type=lambda text: text == "on", default=None, help="on or off")

    undeploy = checks.add_parser("undeploy", help="undeploy a base or custom model and wait for its GPUs to free")
    undeploy.add_argument("key")

    plan = checks.add_parser("plan", help="Discover's serve and train fit for catalogue variants")
    plan.add_argument("variants", nargs="+")

    serve = checks.add_parser("serve", help="deploy a base, answer /v1, check its GPUs")
    serve.add_argument("variant")
    serve.add_argument("--gpus", type=int, default=1, help="GPUs each copy should hold")
    serve.add_argument("--replicas", type=int, default=1)
    serve.add_argument("--scale-to", type=int, default=None)
    serve.add_argument("--calls", type=int, default=0, help="parallel /v1 calls once it answers")
    serve.add_argument("--experts-in-ram", action="store_true")
    serve.add_argument("--keep", action="store_true", help="leave it deployed")

    train = checks.add_parser("train", help="score v0, train one version, compare planned and real memory")
    train.add_argument("variant")
    train.add_argument("--dataset", default=MODEL["dataset"])
    train.add_argument("--name", default=None)
    train.add_argument("--method", choices=("sft", "full"), default="sft")
    train.add_argument("--strategy", choices=STRATEGIES, default=None, help="pin LoRA or QLoRA instead of the plan's")
    train.add_argument("--gpus", type=int, default=None, help="GPUs the plan should take")
    train.add_argument("--v0-gpus", type=int, default=None)
    train.add_argument("--v0-only", action="store_true")
    train.add_argument("--max-rows", type=int, default=None)
    train.add_argument("--seed", type=int, default=None)
    train.add_argument("--general-share", type=float, default=None)
    train.add_argument("--general", action="store_true", help="wait for its general ability score")
    train.add_argument("--deploy", action="store_true", help="make it live and answer slug@N and slug")
    train.add_argument("--pause", action="store_true")
    train.add_argument("--cancel", action="store_true")
    train.add_argument("--at", type=float, default=0.3, help="progress at which to pause or cancel")
    return parser.parse_args(argv)


RUNS: dict[str, Callable[[Day, argparse.Namespace], dict[str, Any]]] = {
    "setup": setup_check,
    "plan": plan_check,
    "serve": serve_check,
    "train": train_check,
    "undeploy": undeploy_check,
}


def step_name(args: argparse.Namespace) -> str:
    named = ("gpus", "replicas", "method", "strategy", "general_share", "pause", "cancel")
    given = {name: getattr(args, name, None) for name in named}
    extra = [f"{name}={value}" for name, value in given.items() if value is not None and value is not False]
    subject = getattr(args, "variant", None) or getattr(args, "key", "")
    return " ".join([args.check, subject, *extra]).strip()


def main(argv: list[str] | None = None) -> None:
    args = arguments(argv)
    api = Api.at(args.url)
    if args.setup_token:
        api.sign_up(args.setup_token)
    else:
        api.sign_in()
    sampler = Sampler()
    sampler.start()
    args.results.parent.mkdir(parents=True, exist_ok=True)
    day = Day(api, args.url, sampler, args.results, args.pool)
    ok = day.record(step_name(args), lambda: RUNS[args.check](day, args))
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()

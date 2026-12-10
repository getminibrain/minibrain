import argparse
import contextlib
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, Self

import httpx

ADMIN = {"email": "smoke@example.com", "password": "correct horse battery staple"}
MODEL = {"name": "Smoke travel desk", "preset": "classify", "dataset": "demo-travel-intents"}
QUESTION = "My flight to Lisbon was cancelled, can I get my money back?"
TOKEN = re.compile(r"/setup\?token=([A-Za-z0-9_\-]+)")
STOP_SECONDS = 60.0
SLOW_STOP_SECONDS = 15.0


class SmokeError(Exception):
    pass


@dataclass
class Clock:
    started: float = field(default_factory=time.monotonic)
    steps: list[tuple[str, float]] = field(default_factory=list)
    last: float = field(default_factory=time.monotonic)

    def step(self, text: str) -> None:
        now = time.monotonic()
        self.steps.append((text, now - self.last))
        self.last = now
        print(f"[{now - self.started:7.1f} s] {text}", flush=True)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def wait[Found](check: Callable[[], Found | None], seconds: float, what: str) -> Found:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        found = check()
        if found:
            return found
        time.sleep(2)
    raise SmokeError(f"timed out after {seconds:.0f} s waiting for {what}")


@dataclass
class Install:
    command: list[str]
    home: Path
    port: int
    log: Path
    process: subprocess.Popen[bytes] | None = None
    slow_stop: float = SLOW_STOP_SECONDS

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def env(self) -> dict[str, str]:
        return os.environ | {"MINIBRAIN_HOME": str(self.home), "MINIBRAIN_TELEMETRY": "0"}

    def run(self, *arguments: str) -> str:
        found = subprocess.run([*self.command, *arguments], env=self.env(), capture_output=True, text=True)
        if found.returncode != 0:
            raise SmokeError(f"minibrain {' '.join(arguments)} failed: {found.stderr.strip()[-600:]}")
        return found.stdout + found.stderr

    def start(self) -> None:
        with self.log.open("a") as out:
            self.process = subprocess.Popen(
                [*self.command, "serve", "--port", str(self.port), "--no-browser"],
                stdout=out,
                stderr=subprocess.STDOUT,
                env=self.env(),
                start_new_session=True,
            )

        def ready() -> bool:
            if self.process is not None and self.process.poll() is not None:
                raise SmokeError(f"minibrain serve exited with {self.process.returncode}; see {self.log}")
            try:
                return httpx.get(f"{self.base}/readyz", timeout=5).status_code == 200
            except httpx.HTTPError:
                return False

        wait(ready, 180, "minibrain serve to answer /readyz")

    def stop(self) -> None:
        if self.process is None or self.process.poll() is not None:
            return
        started = time.monotonic()
        os.killpg(self.process.pid, signal.SIGTERM)
        try:
            self.process.wait(timeout=STOP_SECONDS)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(self.process.pid, signal.SIGKILL)
            self.process.wait()
            raise SmokeError(f"minibrain serve did not stop within {STOP_SECONDS:.0f} s of SIGTERM") from None
        if self.process.returncode != 0:
            raise SmokeError(f"minibrain serve stopped with exit code {self.process.returncode}")
        if time.monotonic() - started > self.slow_stop:
            raise SmokeError(f"minibrain serve took {time.monotonic() - started:.0f} s to stop")


class Client(Protocol):
    def request(self, method: str, url: str, *, json: Any = None, headers: Any = None) -> Any: ...


class Api:
    def __init__(self, client: Client) -> None:
        self.client = client
        self.headers: dict[str, str] = {}

    @classmethod
    def at(cls, base: str) -> Self:
        return cls(httpx.Client(base_url=base, timeout=120))

    def call(self, method: str, path: str, body: Any = None) -> Any:
        response = self.client.request(method, path, json=body, headers=self.headers)
        if response.status_code >= 400:
            raise SmokeError(f"{method} {path} answered {response.status_code}: {response.text[:400]}")
        return response.json() if response.content else None

    def sign_up(self, token: str) -> None:
        found = self.call("POST", "/api/auth/setup", {"token": token} | ADMIN)
        self.headers = {"x-csrf-token": found["csrf_token"]}

    def sign_in(self) -> None:
        found = self.call("POST", "/api/auth/login", ADMIN)
        self.headers = {"x-csrf-token": found["csrf_token"]}

    def version(self, slug: str, number: int) -> dict[str, Any] | None:
        for found in self.call("GET", f"/api/models/{slug}/versions"):
            if found["number"] == number:
                if found["status"] == "failed":
                    raise SmokeError(f"{slug} v{number} failed: {found.get('error') or found}")
                return found if found["status"] == "ready" else None
        return None


def setup_token(log: Path) -> str:
    found = wait(lambda: TOKEN.search(log.read_text()), 30, "the setup link in the log")
    return found.group(1)


def available(api: Api, key: str) -> bool:
    rows = api.call("GET", "/api/models")
    return any(row["key"] == key and row["availability"]["state"] == "available" for row in rows)


def answer(base: str, secret: str, model: str) -> str | None:
    body = {"model": model, "messages": [{"role": "user", "content": QUESTION}], "max_tokens": 16}
    response = httpx.post(
        f"{base}/v1/chat/completions", json=body, headers={"Authorization": f"Bearer {secret}"}, timeout=180
    )
    if response.status_code == 200:
        return str(response.json()["choices"][0]["message"]["content"])
    if response.status_code in (401, 503):
        return None
    raise SmokeError(f"/v1/chat/completions answered {response.status_code}: {response.text[:400]}")


def demo_model(api: Api, key: str) -> str:
    api.call("POST", "/api/demo-data", {})
    return str(api.call("POST", "/api/models", {"base_model": key} | MODEL)["slug"])


def journey(install: Install, clock: Clock, base_model: str | None, train: bool) -> str:
    api = Api.at(install.base)
    api.sign_up(setup_token(install.log))
    clock.step("admin created from the setup link")
    catalog = api.call("GET", "/api/catalog")
    key = base_model or catalog["demo_base"]
    entry = next(item for item in catalog["entries"] if item["id"] == key)
    api.call("POST", f"/api/catalog/{key}/download", {"variant": entry["variants"][0]["id"], "accept_license": True})
    wait(lambda: available(api, key), 3600, f"{key} to download")
    clock.step(f"{key} downloaded")
    slug = demo_model(api, key)
    wait(lambda: api.version(slug, 0), 3600, "version 0 to be scored")
    clock.step(f"{slug} v0 scored")
    live = 0
    if train:
        live = api.call("POST", f"/api/models/{slug}/versions", {"kind": "lora"})["number"]
        wait(lambda: api.version(slug, live), 7200, f"v{live} to train and be scored")
        clock.step(f"{slug} v{live} trained and scored")
    api.call("POST", f"/api/models/{slug}/versions/{live}/promote", {})
    secret = api.call("POST", "/api/keys", {"name": "smoke", "models": [{"kind": "custom", "key": slug}]})["secret"]
    text = wait(lambda: answer(install.base, secret, slug), 900, "an answer from /v1")
    clock.step(f"v{live} deployed and /v1 answered: {text!r}")
    return slug


def restored(install: Install, clock: Clock, slug: str) -> None:
    archive = install.home.parent / "smoke-backup.tar"
    install.run("backup", "--output", str(archive), "--with-master-key")
    clock.step(f"backed up to {archive.name} ({archive.stat().st_size / 2**20:.0f} MB)")
    install.stop()
    folder = install.home.parent
    fresh = Install(
        install.command, folder / "restored", free_port(), folder / "restored.log", slow_stop=install.slow_stop
    )
    fresh.run("restore", str(archive))
    fresh.start()
    try:
        api = Api.at(fresh.base)
        api.sign_in()
        if slug not in {row["key"] for row in api.call("GET", "/api/models")}:
            raise SmokeError(f"{slug} is missing after the restore")
        clock.step(f"restored into a new home; {slug} and the admin are there")
    finally:
        fresh.stop()


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run minibrain's core journey against a fresh install, end to end.")
    parser.add_argument("--command", default="minibrain", help="how to run minibrain (default %(default)s)")
    parser.add_argument("--model", default=None, help="catalogue id of the base (default: the demo base)")
    parser.add_argument("--no-train", action="store_true", help="deploy version 0 instead of training a LoRA")
    parser.add_argument("--no-restore", action="store_true", help="skip the backup and restore")
    parser.add_argument("--slow-stop", type=float, default=SLOW_STOP_SECONDS, help="seconds serve may take to stop")
    parser.add_argument("--keep", action="store_true", help="keep the throwaway home folders")
    return parser.parse_args()


def stopped(signum: int, _frame: object) -> None:
    raise SmokeError(f"stopped by signal {signum}")


def main() -> None:
    signal.signal(signal.SIGTERM, stopped)
    signal.signal(signal.SIGINT, stopped)
    args = arguments()
    folder = Path(tempfile.mkdtemp(prefix="minibrain-smoke-"))
    install = Install(
        shlex.split(args.command), folder / "home", free_port(), folder / "serve.log", slow_stop=args.slow_stop
    )
    clock = Clock()
    print(f"minibrain release smoke in {folder}, telemetry off", flush=True)
    failed = False
    try:
        install.start()
        clock.step(f"minibrain serve answers on {install.base}")
        slug = journey(install, clock, args.model, not args.no_train)
        if not args.no_restore:
            restored(install, clock, slug)
    except (SmokeError, httpx.HTTPError, StopIteration, KeyError) as error:
        failed = True
        print(f"FAILED: {error}", file=sys.stderr, flush=True)
    finally:
        try:
            install.stop()
        except SmokeError as error:
            failed = True
            print(f"FAILED: {error}", file=sys.stderr, flush=True)
    print(f"{'Failed' if failed else 'Passed'} in {time.monotonic() - clock.started:.0f} s", flush=True)
    if failed or args.keep:
        print(f"Logs and homes kept in {folder}", flush=True)
    else:
        shutil.rmtree(folder, ignore_errors=True)
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()

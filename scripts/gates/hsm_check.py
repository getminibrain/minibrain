import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

MINIBRAIN, LIBRARY, LOG = sys.argv[1], sys.argv[2], Path(sys.argv[3])
HOME = Path(os.environ["MINIBRAIN_HOME"])
ADMIN = {"email": "hsm@example.com", "password": "correct horse battery staple"}
TOKEN = re.compile(r"/setup\?token=([A-Za-z0-9_\-]+)")
FILES = re.compile(
    r"Files: (\d+) \((\d+) under the current key, (\d+) under older keys, (\d+) not encrypted, (\d+) unreadable\)"
)
MASTER_KEY = re.compile(r"Master key (\S+) -> (\S+)")
VALUES = {"encryption": "hsm", "hsm_token": "minibrain", "hsm_key": "minibrain-master"}


class GateError(Exception):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise GateError(message)
    print(f"ok: {message}", flush=True)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


PORT = free_port()
BASE = f"http://127.0.0.1:{PORT}"


def start(**extra: str) -> subprocess.Popen[bytes]:
    with LOG.open("a") as out:
        out.write(f"\n===== start {extra}\n")
        process = subprocess.Popen(
            [MINIBRAIN, "serve", "--port", str(PORT), "--no-browser"],
            stdout=out,
            stderr=subprocess.STDOUT,
            env=os.environ | extra,
            start_new_session=True,
        )
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise GateError(f"serve exited with {process.returncode}")
        try:
            if httpx.get(f"{BASE}/readyz", timeout=3).status_code == 200:
                return process
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise GateError("serve never answered /readyz")


def stop(process: subprocess.Popen[bytes]) -> None:
    os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=60)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        raise GateError("serve did not stop within 60 s of SIGTERM") from None


def signed_in(first: bool) -> httpx.Client:
    http = httpx.Client(base_url=BASE, timeout=60)
    if first:
        deadline = time.monotonic() + 60
        while not TOKEN.search(LOG.read_text()) and time.monotonic() < deadline:
            time.sleep(1)
        match = TOKEN.search(LOG.read_text())
        if match is None:
            raise GateError("no setup link in the log")
        found = http.post("/api/auth/setup", json={"token": match.group(1)} | ADMIN)
    else:
        found = http.post("/api/auth/login", json=ADMIN)
    require(found.status_code == 200, f"signed in as the admin ({found.status_code})")
    http.headers["x-csrf-token"] = found.json()["csrf_token"]
    return http


def rows_text(name: str) -> str:
    return f"text,label\n{name} row one,alpha\n{name} row two,beta\n"


def upload(http: httpx.Client, name: str) -> int:
    files = {"file": (f"{name}.csv", rows_text(name).encode(), "text/csv")}
    found = http.post("/api/sources", files=files)
    require(found.status_code < 400, f"uploaded {name}.csv ({found.status_code} {found.text[:200]})")
    return int(found.json()["id"])


def reads(http: httpx.Client, source: int, name: str) -> None:
    found = http.get(f"/api/sources/{source}/rows")
    require(
        found.status_code == 200 and f"{name} row one" in found.text, f"rows of {name} read back ({found.status_code})"
    )


def cli(*arguments: str) -> str:
    found = subprocess.run([MINIBRAIN, *arguments], env=os.environ, capture_output=True, text=True)
    print(f"$ minibrain {' '.join(arguments)} (exit {found.returncode})\n{found.stdout}{found.stderr}", flush=True)
    require(found.returncode == 0, f"minibrain {' '.join(arguments)} exited 0")
    return found.stdout


def counts(output: str) -> tuple[int, ...]:
    found = FILES.search(output)
    require(found is not None, "keys status reports the files")
    if found is None:
        raise GateError("keys status reports no files line")
    return tuple(int(value) for value in found.groups())


def journey() -> None:
    sources: dict[str, int] = {}
    server = start(MINIBRAIN_POLICY_ENCRYPTION="off")
    http = signed_in(first=True)
    sources["plain"] = upload(http, "plain")
    stop(server)

    server = start()
    http = signed_in(first=False)
    sources["local"] = upload(http, "local")
    stop(server)

    (HOME / "minibrain.yaml").write_text(f"policy:\n  hsm_library: {LIBRARY}\n")
    server = start()
    http = signed_in(first=False)
    tested = http.post("/api/settings/encryption/test", json={"values": VALUES})
    require(tested.status_code == 200 and tested.json()["ok"] is True, f"the HSM test passes: {tested.text[:300]}")
    switched = http.put("/api/settings/encryption", json={"values": VALUES})
    require(switched.status_code == 200, f"switched to the HSM ({switched.status_code} {switched.text[:300]})")
    require(switched.json()["provider"] == "hsm", "the provider is hsm")
    sources["hsm"] = upload(http, "hsm")
    refused = http.put("/api/settings/encryption", json={"values": {"hsm_library": "/tmp/evil.so"}})
    require(refused.status_code == 409, f"changing hsm_library through the API is refused ({refused.status_code})")
    status = cli("keys", "status")
    require("Provider: PKCS#11" in status, "keys status names the PKCS#11 provider")
    first_key = re.search(r"Current key: (\S+)", status)
    require(first_key is not None, "keys status names the current key")
    rotated = cli("keys", "rotate")
    moved = MASTER_KEY.search(rotated)
    require(moved is not None and moved.group(1) != moved.group(2), "rotate made a new key version")
    cli("keys", "encrypt-existing")
    total, _current, _older, plain, damaged = counts(cli("keys", "status"))
    require(total >= 3 and plain == 0 and damaged == 0, f"all {total} files are encrypted and readable")
    for name, source in sources.items():
        reads(http, source, name)
    stop(server)

    server = start()
    http = signed_in(first=False)
    for name, source in sources.items():
        reads(http, source, name)
    after = http.get("/api/settings/encryption").json()
    require(after["provider"] == "hsm" and after["problem"] is None, "the HSM is still the provider after a restart")
    stop(server)
    total, _current, _older, plain, damaged = counts(cli("keys", "status"))
    require(plain == 0 and damaged == 0, "keys status is clean with the server stopped")


try:
    journey()
except (GateError, httpx.HTTPError, KeyError) as error:
    print(f"FAILED: {error}", file=sys.stderr, flush=True)
    raise SystemExit(1) from error

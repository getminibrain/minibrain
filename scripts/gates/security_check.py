import argparse
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

ADMIN = {"email": "gate-admin@example.com", "password": "correct horse battery staple"}
SETUP = re.compile(r"/setup#token=([A-Za-z0-9_\-]+)")
LINK = re.compile(r"#token=([A-Za-z0-9_\-]+)")
SESSION_COOKIE = "minibrain_session"
CSRF_HEADER = "X-CSRF-Token"
METHODS = ("get", "post", "put", "patch", "delete")
OPEN_TO_STRANGERS = frozenset({("GET", "/api/auth/session")})
ENDS_THE_SESSION = frozenset({("POST", "/api/auth/logout")})
PAGE_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "same-origin",
    "cross-origin-opener-policy": "same-origin",
}
POLICY_PARTS = ("default-src 'self'", "script-src 'self'", "frame-ancestors 'none'", "object-src 'none'")
ADMIN_ONLY_WRITES = (
    ("PUT", "/api/policies/network", {"value": "open"}),
    ("POST", "/api/accounts", {"email": "climb@example.com", "role": "admin"}),
    ("POST", "/api/connections", {"name": "x", "kind": "postgres", "host": "db", "database": "d", "user": "u"}),
    ("POST", "/api/compute/join-tokens", {"pool": "rack"}),
)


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


@dataclass
class Server:
    command: Path
    log: Path
    port: int = field(default_factory=free_port)
    process: subprocess.Popen[bytes] | None = None

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> None:
        with self.log.open("a") as out:
            self.process = subprocess.Popen(
                [str(self.command), "serve", "--port", str(self.port), "--no-browser"],
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise GateError(f"serve exited with {self.process.returncode}")
            try:
                if httpx.get(f"{self.base}/readyz", timeout=3).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(1)
        raise GateError("serve never answered /readyz")

    def stop(self) -> None:
        if self.process is None or self.process.poll() is not None:
            return
        os.killpg(self.process.pid, signal.SIGTERM)
        try:
            self.process.wait(timeout=60)
        except subprocess.TimeoutExpired:
            os.killpg(self.process.pid, signal.SIGKILL)

    def setup_token(self) -> str:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            found = SETUP.search(self.log.read_text())
            if found:
                return found.group(1)
            time.sleep(1)
        raise GateError("serve never printed a setup link")


def session_client(base: str, answer: httpx.Response, http: httpx.Client) -> httpx.Client:
    if answer.status_code != 200:
        raise GateError(f"{answer.request.url.path} answered {answer.status_code}: {answer.text[:300]}")
    http.headers[CSRF_HEADER] = answer.json()["csrf_token"]
    return http


def first_admin(server: Server) -> httpx.Client:
    http = httpx.Client(base_url=server.base, timeout=60)
    body = {"token": server.setup_token(), "email": ADMIN["email"], "password": ADMIN["password"]}
    return session_client(server.base, http.post("/api/auth/setup", json=body), http)


def person(server: Server, admin: httpx.Client, role: str) -> httpx.Client:
    email = f"gate-{role}@example.com"
    made = admin.post("/api/accounts", json={"email": email, "role": role})
    require(made.status_code == 201, f"an Admin adds a {role}")
    token = LINK.search(made.json()["path"])
    if token is None:
        raise GateError(f"no token in the password link {made.json()['path']}")
    http = httpx.Client(base_url=server.base, timeout=60)
    http.post("/api/auth/reset", json={"token": token.group(1), "password": ADMIN["password"]}).raise_for_status()
    http.cookies.clear()
    signed = http.post("/api/auth/login", json={"email": email, "password": ADMIN["password"]})
    return session_client(server.base, signed, http)


def key(admin: httpx.Client, name: str, role: str | None) -> str:
    made = admin.post("/api/keys", json={"name": name, "all_models": True, "role": role})
    require(made.status_code == 201, f"an Admin makes the key {name}")
    return made.json()["secret"]


def keyed(server: Server, secret: str) -> httpx.Client:
    return httpx.Client(base_url=server.base, timeout=60, headers={"Authorization": f"Bearer {secret}"})


def filled(path: str, operation: dict[str, Any]) -> str:
    for parameter in operation.get("parameters", []):
        if parameter.get("in") != "path":
            continue
        kind = parameter.get("schema", {}).get("type")
        path = path.replace("{" + parameter["name"] + "}", "1" if kind == "integer" else "probe")
    return re.sub(r"\{[^}]+\}", "probe", path)


def operations(schema: dict[str, Any]) -> Iterator[tuple[str, str, str, bool]]:
    for template, item in sorted(schema["paths"].items()):
        for method in METHODS:
            operation = item.get(method)
            if operation is None:
                continue
            json_body = "application/json" in operation.get("requestBody", {}).get("content", {})
            yield method.upper(), template, filled(template, operation), json_body


def sweep(schema: dict[str, Any], callers: dict[str, httpx.Client]) -> None:
    server_errors: list[str] = []
    opened: list[str] = []
    let_in: dict[str, list[str]] = {name: [] for name in callers}
    for method, template, path, json_body in operations(schema):
        for name, http in callers.items():
            if name.endswith("session") and (method, template) in ENDS_THE_SESSION:
                continue
            answer = http.request(method, path, json={} if json_body else None)
            line = f"{name} {method} {template} {answer.status_code}"
            if answer.status_code < 300:
                let_in[name].append(f"{method} {template}")
            if answer.status_code >= 500:
                server_errors.append(f"{line} {answer.text[:200]}")
            elif answer.status_code < 300 and refuses(name, method, template):
                opened.append(line)
    for name, found in let_in.items():
        print(f"{name}: {len(found)} answered 2xx: {', '.join(found) if name == 'stranger' else ''}", flush=True)
    require(not server_errors, "no route answers any caller with a server error:\n" + "\n".join(server_errors))
    require(not opened, "no route lets a caller in that it must refuse:\n" + "\n".join(opened))


def refuses(caller: str, method: str, template: str) -> bool:
    if caller == "stranger":
        return (method, template) not in OPEN_TO_STRANGERS
    if caller == "app key":
        return template.startswith("/api/")
    return False


def admin_writes(callers: dict[str, httpx.Client]) -> None:
    for name in ("viewer session", "builder session", "viewer key", "app key"):
        for method, path, body in ADMIN_ONLY_WRITES:
            answer = callers[name].request(method, path, json=body)
            require(answer.status_code in (401, 403), f"{name} is refused {method} {path} ({answer.status_code})")


def headers(server: Server, admin: httpx.Client, app_key: str) -> None:
    pages = {"/": httpx.get(f"{server.base}/"), "/api/auth/session": admin.get("/api/auth/session")}
    pages["/v1/models"] = httpx.get(f"{server.base}/v1/models", headers={"Authorization": f"Bearer {app_key}"})
    for where, answer in pages.items():
        for name, value in PAGE_HEADERS.items():
            require(answer.headers.get(name) == value, f"{where} sends {name}: {value}")
        policy = answer.headers.get("content-security-policy", "")
        require(all(part in policy for part in POLICY_PARTS), f"{where} sends the content security policy")
        require("strict-transport-security" not in answer.headers, f"{where} sends no HSTS over plain HTTP")
        require("access-control-allow-origin" not in answer.headers, f"{where} opens itself to no other origin")
    for where in ("/api/auth/session", "/v1/models"):
        require(pages[where].headers.get("cache-control") == "no-store", f"{where} is never stored")
    signed = httpx.post(f"{server.base}/api/auth/login", json={"email": ADMIN["email"], "password": ADMIN["password"]})
    cookie = signed.headers.get("set-cookie", "")
    flags = [part.strip().lower() for part in cookie.split(";")]
    require(cookie.startswith(f"{SESSION_COOKIE}="), "a sign-in sets the session cookie")
    require("httponly" in flags and "samesite=lax" in flags and "path=/" in flags, "the cookie is HttpOnly, Lax, /")
    require(not any(flag.startswith("domain=") for flag in flags), "the cookie is host-only")
    wrong = httpx.post(f"{server.base}/api/auth/login", json={"email": ADMIN["email"], "password": "x" * 12})
    require(wrong.status_code == 401 and "set-cookie" not in wrong.headers, "a wrong password sets no cookie")


def canaries(server: Server, admin: httpx.Client, home: Path) -> None:
    planted = {name: f"canary-{name}-{secrets.token_hex(12)}" for name in ("database", "provider", "storage", "login")}
    database = {"name": "canary-db", "kind": "postgres", "host": "127.0.0.1", "port": 9, "database": "d", "user": "u"}
    admin.post("/api/connections/test", json=database | {"secret": planted["database"]})
    admin.post("/api/connections", json=database | {"secret": planted["database"]})
    for name, value in (("network", "open"), ("reference_models", True)):
        admin.put(f"/api/policies/{name}", json={"value": value})
    reference = {"name": "canary", "provider": "openai_compatible", "base_url": "http://127.0.0.1:9/v1", "model": "m"}
    admin.post("/api/reference-models/test", json=reference | {"key": planted["provider"]})
    admin.post("/api/reference-models", json=reference | {"key": planted["provider"]})
    storage = {"kind": "s3", "endpoint": "http://127.0.0.1:9", "bucket": "b", "region": "us-east-1"}
    admin.post("/api/settings/storage/test", json=storage | {"access_key": "AKIAGATE", "secret": planted["storage"]})
    httpx.post(f"{server.base}/api/auth/login", json={"email": ADMIN["email"], "password": planted["login"]})
    listed = " ".join(admin.get(path).text for path in ("/api/connections", "/api/reference-models", "/api/audit"))
    found = [name for name, value in planted.items() if value in listed]
    require(not found, f"no answer shows a secret once it is set ({found})")
    leaks: list[str] = []
    for path in sorted(item for item in [server.log, *home.rglob("*")] if item.is_file()):
        content = path.read_bytes()
        leaks += [f"{path}: {name}" for name, value in planted.items() if value.encode() in content]
    require(not leaks, "no log or file holds a secret in the clear:\n" + "\n".join(leaks))


def schemathesis(tool: str, schema_file: Path, server: Server, admin: httpx.Client, viewer_key: str) -> None:
    session = admin.cookies.get(SESSION_COOKIE) or ""
    as_admin = ["-H", f"Cookie: {SESSION_COOKIE}={session}", "-H", f"{CSRF_HEADER}: {admin.headers[CSRF_HEADER]}"]
    as_viewer_key = ["-H", f"Authorization: Bearer {viewer_key}"]
    for name, credentials in (("an Admin session", as_admin), ("a Viewer key", as_viewer_key)):
        command = [tool, "run", str(schema_file), "--url", server.base, "--checks", "not_a_server_error"]
        command += ["--max-examples", os.environ.get("GATES_FUZZ_EXAMPLES", "4"), "--workers", "4"]
        command += ["--exclude-path-regex", "^/api/auth/", "--no-color", *credentials]
        print(f"schemathesis as {name}", flush=True)
        done = subprocess.run(command, timeout=1800, check=False)
        require(done.returncode == 0, f"schemathesis found no server error as {name}")


def zap(server: Server, image: str, folder: Path) -> None:
    command = ["docker", "run", "--rm", "--network", "host", "-v", f"{folder}:/zap/wrk", image]
    command += ["zap-baseline.py", "-t", f"{server.base}/", "-c", "zap-rules.tsv", "-I", "-m", "2", "--autooff"]
    done = subprocess.run(command, timeout=1200, check=False)
    require(done.returncode == 0, f"the OWASP ZAP baseline fails no rule (exit {done.returncode})")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("minibrain", type=Path)
    parser.add_argument("log", type=Path)
    parser.add_argument("--schemathesis", default="")
    parser.add_argument("--zap-image", default="")
    parser.add_argument("--zap-dir", type=Path, default=None)
    args = parser.parse_args()
    home = Path(os.environ["MINIBRAIN_HOME"])
    args.log.write_text("")
    schema_file = args.log.with_name("security-openapi.json")
    exported = subprocess.run([str(args.minibrain), "openapi", "--output", str(schema_file)], check=False)
    require(exported.returncode == 0, "minibrain openapi writes the schema")
    schema = json.loads(schema_file.read_text())
    server = Server(args.minibrain, args.log)
    server.start()
    try:
        admin = first_admin(server)
        app_key, viewer_key = key(admin, "gate app", None), key(admin, "gate agent", "viewer")
        callers = {
            "stranger": httpx.Client(base_url=server.base, timeout=60),
            "app key": keyed(server, app_key),
            "viewer key": keyed(server, viewer_key),
            "viewer session": person(server, admin, "viewer"),
            "builder session": person(server, admin, "builder"),
        }
        headers(server, admin, app_key)
        admin_writes(callers)
        sweep(schema, callers)
        canaries(server, admin, home)
        if args.schemathesis:
            schemathesis(args.schemathesis, schema_file, server, admin, viewer_key)
        if args.zap_image and args.zap_dir is not None:
            zap(server, args.zap_image, args.zap_dir)
        require(server.process is not None and server.process.poll() is None, "serve is still running")
    finally:
        server.stop()


if __name__ == "__main__":
    try:
        main()
    except GateError as error:
        print(f"FAILED: {error}", flush=True)
        sys.exit(1)

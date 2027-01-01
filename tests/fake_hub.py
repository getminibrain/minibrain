import hashlib
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

REPO = "test/tiny"
REVISION = "a" * 40
FILES = {
    "config.json": json.dumps({"architectures": ["Qwen3ForCausalLM"]}).encode(),
    "tokenizer.json": b'{"version": "1.0"}',
    "model.safetensors": b"weights" * 1000,
}


def manifest() -> list[dict[str, Any]]:
    return [
        {"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        for name, data in sorted(FILES.items())
    ]


class Quiet(SimpleHTTPRequestHandler):
    limits: ClassVar[list[dict[str, str]]] = []

    def do_GET(self) -> None:
        if not self.limits:
            super().do_GET()
            return
        self.send_response(429)
        for name, value in self.limits.pop(0).items():
            self.send_header(name, value)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        return


@contextmanager
def serve_hub(root: Path) -> Iterator[tuple[Path, int]]:
    for name, data in FILES.items():
        target = root / REPO / "resolve" / REVISION / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    latest = {
        "sha": "b" * 40,
        "downloads": 42,
        "siblings": [
            {
                "rfilename": entry["path"],
                "size": entry["size"],
                "lfs": {"sha256": entry["sha256"], "size": entry["size"]},
            }
            for entry in manifest()
        ],
    }
    api = root / "api" / "models" / REPO
    api.parent.mkdir(parents=True, exist_ok=True)
    api.write_text(json.dumps(latest))
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield root, server.server_port
    finally:
        server.shutdown()

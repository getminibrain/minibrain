import functools
import importlib.metadata
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

from packaging.version import InvalidVersion, Version

from minibrain.child_env import only_runtime
from minibrain.models.hardware import NodeReport

ENGINES = ("sglang", "vllm", "mlx", "transformers", "llamacpp")
ENGINE_LABELS = {
    "sglang": "SGLang",
    "vllm": "vLLM",
    "mlx": "MLX",
    "transformers": "Transformers",
    "llamacpp": "llama.cpp",
}
PREFERRED = ("sglang", "vllm", "mlx")
GPU_KINDS = frozenset({"cuda", "rocm"})
MINIMUM_VERSIONS = {"vllm": "0.11.1", "sglang": "1.0.0"}
VERSION_CODE = "import importlib.metadata, sys; print(importlib.metadata.version(sys.argv[1]))"
VERSION_SECONDS = 60


class NoEngineError(Exception):
    pass


class EngineTooOldError(Exception):
    pass


def importable(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def sglang_python() -> str | None:
    explicit = os.environ.get("MINIBRAIN_SGLANG_PYTHON")
    if explicit:
        return explicit
    return sys.executable if importable("sglang") else None


def vllm_python() -> str | None:
    explicit = os.environ.get("MINIBRAIN_VLLM_PYTHON")
    if explicit:
        return explicit
    return sys.executable if importable("vllm") else None


def installed_engines(system: str, arch: str, accelerator: str) -> list[str]:
    found: list[str] = []
    if system == "linux" and accelerator in GPU_KINDS and sglang_python():
        found.append("sglang")
    if system == "linux" and accelerator in GPU_KINDS and vllm_python():
        found.append("vllm")
    if system == "darwin" and arch == "arm64" and importable("mlx_lm"):
        found.append("mlx")
    found.append("transformers")
    if importable("llama_cpp"):
        found.append("llamacpp")
    return found


def choose_engine(node: NodeReport, weights_format: str, requested: str | None = None) -> str:
    gguf = weights_format == "gguf"
    if requested and requested != "auto":
        if requested not in node.engines:
            raise NoEngineError(f"{requested} is not installed on {node.host}; it has {', '.join(node.engines)}")
        if gguf != (requested == "llamacpp"):
            raise NoEngineError(f"{requested} cannot serve {weights_format} weights")
        return requested
    if gguf:
        if "llamacpp" in node.engines:
            return "llamacpp"
        raise NoEngineError("GGUF weights need llama.cpp; install minibrain[llamacpp] on that machine")
    return next((engine for engine in PREFERRED if engine in node.engines), "transformers")


@functools.cache
def installed_version(python: str, package: str) -> str | None:
    if Path(python) == Path(sys.executable):
        try:
            return importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            return None
    command = [python, "-I", "-c", VERSION_CODE, package]
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, timeout=VERSION_SECONDS, check=False, env=only_runtime({})
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() or None if done.returncode == 0 else None


def version_problem(python: str, package: str) -> str | None:
    minimum = MINIMUM_VERSIONS[package]
    label = ENGINE_LABELS[package]
    found = installed_version(python, package)
    if found is None:
        return f"{label} at {python} reports no version; minibrain starts {label} {minimum} or later"
    try:
        old = Version(found) < Version(minimum)
    except InvalidVersion:
        return f"{label} at {python} reports version {found!r}; minibrain starts {label} {minimum} or later"
    return f"{label} {found} is older than {minimum}, the oldest minibrain starts: upgrade it" if old else None


def require_version(python: str, package: str) -> None:
    problem = version_problem(python, package)
    if problem is not None:
        raise EngineTooOldError(problem)

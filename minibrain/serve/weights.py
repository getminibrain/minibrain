from pathlib import Path

from minibrain.base_models import BaseModelSpec


def local_dir(spec: BaseModelSpec) -> Path:
    return spec.folder()


def gguf_path(spec: BaseModelSpec) -> Path:
    if not spec.weights_file:
        raise ValueError(f"{spec.key} has no GGUF weights file")
    return local_dir(spec) / spec.weights_file

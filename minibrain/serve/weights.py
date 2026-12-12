from pathlib import Path

from minibrain.base_models import BaseModelSpec, tokenizer_folder


def local_dir(spec: BaseModelSpec) -> Path:
    return spec.folder()


def tokenizer_flags(flag: str, spec: BaseModelSpec) -> list[str]:
    folder = local_dir(spec)
    found = tokenizer_folder(folder)
    return [flag, str(found)] if found != folder else []


def gguf_path(spec: BaseModelSpec) -> Path:
    if not spec.weights_file:
        raise ValueError(f"{spec.key} has no GGUF weights file")
    return local_dir(spec) / spec.weights_file

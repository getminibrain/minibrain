import io
import json
import re
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from minibrain.api.catalog import variant_fit
from minibrain.api.training_plan import train_fit
from minibrain.base_models import ExpertLayout
from minibrain.ml.planner import (
    EFFECTIVE_BATCH,
    HEADROOM,
    LORA,
    MICRO_BATCHES,
    REFERENCE_MACHINE,
    REFERENCE_SEQ,
    Machine,
    Settings,
    smallest_peak,
)
from minibrain.models.catalog import ENTRY_FIELDS, VARIANT_FIELDS
from minibrain.models.gguf import Header, read_header, variant_facts
from minibrain.models.hardware import FIXED_OVERHEAD, INFERENCE_OVERHEAD, Hardware
from minibrain.models.offload import least_gpu, offload
from minibrain.models.placement import RUNS
from minibrain.models.rules import (
    EMBEDDING_ARCHITECTURES,
    LICENCE_OVERRIDES,
    LICENCES,
    PUBLISHERS,
    SUPPORTED_ARCHITECTURES,
    context_of,
    has_experts,
    needed,
    released_of,
    shape_of,
    tier,
)
from minibrain.models.train_facts import catalogue_base
from minibrain.registry.models import CatalogModel, CatalogVariant
from minibrain.retrieval.embedders import is_embedder
from minibrain.serve.llamacpp_backend import CONTEXT_TOKENS

HUB = "https://huggingface.co"
OUT = Path(__file__).resolve().parent.parent / "minibrain" / "catalog" / "catalog.json"
PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"

QWEN3_TOKENS = {"stop_tokens": ["<|im_end|>", "<|endoftext|>"], "template_kwargs": {"enable_thinking": False}}
CHATML_TOKENS = {"stop_tokens": ["<|im_end|>", "<|endoftext|>"], "template_kwargs": {}}
GLM_STOPS = ["<|endoftext|>", "<|user|>", "<|observation|>"]
GLM_TOKENS = {"stop_tokens": GLM_STOPS, "template_kwargs": {}}
GLM_HYBRID_TOKENS = {"stop_tokens": GLM_STOPS, "template_kwargs": {"enable_thinking": False}}
GRANITE_HYBRID_TOKENS = {"stop_tokens": ["<|im_end|>"], "template_kwargs": {"enable_thinking": False}}
GEMMA4_TOKENS = {"stop_tokens": ["<turn|>", "<eos>"], "template_kwargs": {}}
UNSLOTH_QUANTS = ("UD-Q4_K_XL", "Q8_0")
ROOMY = 2**60
NVIDIA_GPU = Hardware(
    machine="An NVIDIA GPU",
    accelerator="NVIDIA GPU",
    kind="cuda",
    memory_bytes=ROOMY,
    ram_bytes=None,
    memory_label="GPU memory",
    gpus=1,
    gpu_bytes=ROOMY,
)
APPLE_GPU = Hardware(
    machine="A Mac",
    accelerator="Apple GPU",
    kind="mps",
    memory_bytes=ROOMY,
    ram_bytes=None,
    memory_label="GPU-usable unified memory",
)
APPLE_TRAINER = Machine("A Mac", "mps", None, None)
MEMORY_BASIS = {
    "serve_overhead": INFERENCE_OVERHEAD,
    "serve_fixed_bytes": FIXED_OVERHEAD,
    "gguf_context_tokens": CONTEXT_TOKENS,
    "train_seq_len": REFERENCE_SEQ,
    "train_micro_batch": min(MICRO_BATCHES),
    "train_effective_batch": EFFECTIVE_BATCH,
    "train_rank": Settings().rank,
    "train_share": HEADROOM,
}


def unsloth(repo: str, quants: tuple[str, ...] = UNSLOTH_QUANTS) -> dict[str, Any]:
    return {"gguf": f"unsloth/{repo.split('/', 1)[1]}-GGUF", "gguf_quants": quants}


def gemma4(repo: str, size: str, encoders: str) -> dict[str, Any]:
    return {
        "repo": repo,
        "family": "gemma",
        "generation": "4",
        "tokens": GEMMA4_TOKENS,
        "description": f"Google multimodal model, {size}; minibrain trains and serves it on text, "
        f"leaving its {encoders} as they are.",
    }


CANDIDATES: list[dict[str, Any]] = [
    {
        "repo": "Qwen/Qwen3-0.6B",
        "family": "qwen",
        "generation": "3",
        "tokens": QWEN3_TOKENS,
        "gguf": "Qwen/Qwen3-0.6B-GGUF",
        "recommendation": "Tested default base; trains on a laptop.",
    },
    {
        "repo": "Qwen/Qwen3-1.7B",
        "family": "qwen",
        "generation": "3",
        "tokens": QWEN3_TOKENS,
        "gguf": "Qwen/Qwen3-1.7B-GGUF",
    },
    {
        "repo": "Qwen/Qwen3-4B",
        "family": "qwen",
        "generation": "3",
        "tokens": QWEN3_TOKENS,
        "gguf": "Qwen/Qwen3-4B-GGUF",
    },
    {
        "repo": "Qwen/Qwen3-8B",
        "family": "qwen",
        "generation": "3",
        "tokens": QWEN3_TOKENS,
        "fp8": "Qwen/Qwen3-8B-FP8",
        "gguf": "Qwen/Qwen3-8B-GGUF",
    },
    {"repo": "Qwen/Qwen3-14B", "family": "qwen", "generation": "3", "tokens": QWEN3_TOKENS},
    {"repo": "Qwen/Qwen3-32B", "family": "qwen", "generation": "3", "tokens": QWEN3_TOKENS},
    {"repo": "Qwen/Qwen3-30B-A3B", "family": "qwen", "generation": "3", "tokens": QWEN3_TOKENS},
    {
        "repo": "Qwen/Qwen3-235B-A22B",
        "family": "qwen",
        "generation": "3",
        "tokens": QWEN3_TOKENS,
        **unsloth("Qwen/Qwen3-235B-A22B"),
    },
    {"repo": "Qwen/Qwen3-4B-Instruct-2507", "family": "qwen", "generation": "3.2507", "tokens": CHATML_TOKENS},
    {"repo": "Qwen/Qwen3-30B-A3B-Instruct-2507", "family": "qwen", "generation": "3.2507", "tokens": CHATML_TOKENS},
    {
        "repo": "Qwen/Qwen3-Coder-30B-A3B-Instruct",
        "family": "qwen-coder",
        "generation": "3",
        "tokens": CHATML_TOKENS,
        "extra": ["Code"],
        **unsloth("Qwen/Qwen3-Coder-30B-A3B-Instruct"),
    },
    {"repo": "Qwen/Qwen3.5-0.8B", "family": "qwen", "generation": "3.5", "tokens": QWEN3_TOKENS},
    {"repo": "Qwen/Qwen3.5-2B", "family": "qwen", "generation": "3.5", "tokens": QWEN3_TOKENS},
    {
        "repo": "Qwen/Qwen3.5-4B",
        "family": "qwen",
        "generation": "3.5",
        "tokens": QWEN3_TOKENS,
        "recommendation": "Best small model: the newest Qwen generation, Apache 2.0.",
    },
    {
        "repo": "Qwen/Qwen3.5-9B",
        "family": "qwen",
        "generation": "3.5",
        "tokens": QWEN3_TOKENS,
        "recommendation": "Best medium model: the newest Qwen generation, Apache 2.0.",
    },
    {
        "repo": "Qwen/Qwen3.8-27B",
        "family": "qwen",
        "generation": "3.8",
        "tokens": QWEN3_TOKENS,
        "fp8": "Qwen/Qwen3.8-27B-FP8",
        "recommendation": "Best large model: the newest Qwen generation, Apache 2.0; FP8 runs on one 48 GB GPU.",
    },
    {
        "repo": "Qwen/Qwen3.6-35B-A3B",
        "family": "qwen",
        "generation": "3.6",
        "tokens": QWEN3_TOKENS,
        "fp8": "Qwen/Qwen3.6-35B-A3B-FP8",
        **unsloth("Qwen/Qwen3.6-35B-A3B"),
    },
    {
        "repo": "Qwen/Qwen4-35B-A3B",
        "family": "qwen",
        "generation": "4",
        "tokens": QWEN3_TOKENS,
        "fp8": "Qwen/Qwen4-35B-A3B-FP8",
        **unsloth("Qwen/Qwen4-35B-A3B"),
        "params_b": 35.0,
        "tier": "L",
        "runtimes": ["transformers"],
        "description": "Qwen's newest generation: a 35B mixture of experts (3B active per token) with 20B of n-gram "
        "lookup tables held in RAM; minibrain trains and serves it on text, leaving its vision encoder as it is. "
        "Until your vLLM or SGLang release supports Qwen 4, the slower transformers engine serves it; its GGUF "
        "variants run with llama.cpp on a 16 to 24 GB GPU, with some experts in RAM, or on a CPU.",
    },
    {
        "repo": "Qwen/Qwen3.5-122B-A10B",
        "family": "qwen",
        "generation": "3.5",
        "tokens": QWEN3_TOKENS,
        "fp8": "Qwen/Qwen3.5-122B-A10B-FP8",
        **unsloth("Qwen/Qwen3.5-122B-A10B"),
    },
    {
        "repo": "Qwen/Qwen3.5-397B-A17B",
        "family": "qwen",
        "generation": "3.5",
        "tokens": QWEN3_TOKENS,
        "fp8": "Qwen/Qwen3.5-397B-A17B-FP8",
        **unsloth("Qwen/Qwen3.5-397B-A17B", ("UD-Q4_K_XL",)),
    },
    {
        "repo": "Qwen/Qwen3-Coder-Next",
        "family": "qwen-coder",
        "generation": "3.2601",
        "tokens": CHATML_TOKENS,
        "fp8": "Qwen/Qwen3-Coder-Next-FP8",
        "extra": ["Code"],
        **unsloth("Qwen/Qwen3-Coder-Next"),
    },
    {"repo": "Qwen/Qwen2.5-0.5B-Instruct", "family": "qwen", "generation": "2.5", "tokens": CHATML_TOKENS},
    {"repo": "Qwen/Qwen2.5-1.5B-Instruct", "family": "qwen", "generation": "2.5", "tokens": CHATML_TOKENS},
    {"repo": "Qwen/Qwen2.5-3B-Instruct", "family": "qwen", "generation": "2.5", "tokens": CHATML_TOKENS},
    {"repo": "Qwen/Qwen2.5-7B-Instruct", "family": "qwen", "generation": "2.5", "tokens": CHATML_TOKENS},
    {"repo": "Qwen/Qwen2.5-14B-Instruct", "family": "qwen", "generation": "2.5", "tokens": CHATML_TOKENS},
    {"repo": "Qwen/Qwen2.5-32B-Instruct", "family": "qwen", "generation": "2.5", "tokens": CHATML_TOKENS},
    {"repo": "Qwen/Qwen2.5-72B-Instruct", "family": "qwen", "generation": "2.5", "tokens": CHATML_TOKENS},
    {
        "repo": "Qwen/Qwen2.5-Coder-7B-Instruct",
        "family": "qwen-coder",
        "generation": "2.5",
        "tokens": CHATML_TOKENS,
        "extra": ["Code"],
    },
    gemma4("google/gemma-4-E2B-it", "2B effective parameters", "image and audio encoders"),
    gemma4("google/gemma-4-E4B-it", "4B effective parameters", "image and audio encoders"),
    gemma4("google/gemma-4-26B-A4B-it", "a mixture of experts with 4B active parameters", "image encoder")
    | unsloth("google/gemma-4-26B-A4B-it"),
    gemma4("google/gemma-4-31B-it", "31B parameters", "image encoder"),
    {"repo": "google/gemma-3-1b-it", "family": "gemma", "generation": "3"},
    {"repo": "google/gemma-2-2b-it", "family": "gemma", "generation": "2"},
    {"repo": "google/gemma-2-9b-it", "family": "gemma", "generation": "2"},
    {"repo": "google/gemma-2-27b-it", "family": "gemma", "generation": "2"},
    {"repo": "meta-llama/Llama-3.2-1B-Instruct", "family": "llama", "generation": "3.2"},
    {"repo": "meta-llama/Llama-3.2-3B-Instruct", "family": "llama", "generation": "3.2"},
    {"repo": "meta-llama/Llama-3.1-8B-Instruct", "family": "llama", "generation": "3.1"},
    {"repo": "meta-llama/Llama-3.3-70B-Instruct", "family": "llama", "generation": "3.3"},
    {"repo": "mistralai/Mistral-7B-Instruct-v0.3", "family": "mistral", "generation": "0.3"},
    {"repo": "mistralai/Mistral-Nemo-Instruct-2407", "family": "mistral-nemo", "generation": "2407"},
    {"repo": "mistralai/Mistral-Small-24B-Instruct-2501", "family": "mistral-small", "generation": "2501"},
    {"repo": "mistralai/Mixtral-8x7B-Instruct-v0.1", "family": "mixtral", "generation": "0.1"},
    {"repo": "microsoft/Phi-3.5-mini-instruct", "family": "phi-mini", "generation": "3.5"},
    {"repo": "microsoft/Phi-4-mini-instruct", "family": "phi-mini", "generation": "4"},
    {"repo": "microsoft/phi-4", "family": "phi", "generation": "4"},
    {"repo": "ibm-granite/granite-3.1-8b-instruct", "family": "granite", "generation": "3.1"},
    {"repo": "ibm-granite/granite-3.3-2b-instruct", "family": "granite", "generation": "3.3"},
    {"repo": "ibm-granite/granite-3.3-8b-instruct", "family": "granite", "generation": "3.3"},
    *[
        {"repo": repo, "family": "granite", "generation": "4.2", "tokens": GRANITE_HYBRID_TOKENS}
        for repo in ("ibm-granite/granite-4.2-3b", "ibm-granite/granite-4.2-8b", "ibm-granite/granite-4.2-30b")
    ],
    {"repo": "nvidia/Llama-3.1-Nemotron-Nano-8B-v1", "family": "nemotron-nano", "generation": "1"},
    {
        "repo": "deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B",
        "family": "deepseek-r1-distill",
        "generation": "1",
        "extra": ["Reasoning"],
    },
    {
        "repo": "deepseek-ai/DeepSeek-R1-Distill-Qwen-7B",
        "family": "deepseek-r1-distill",
        "generation": "1",
        "extra": ["Reasoning"],
    },
    {
        "repo": "deepseek-ai/DeepSeek-R1-Distill-Llama-8B",
        "family": "deepseek-r1-distill",
        "generation": "1",
        "extra": ["Reasoning"],
    },
    {
        "repo": "deepseek-ai/DeepSeek-R1-Distill-Qwen-14B",
        "family": "deepseek-r1-distill",
        "generation": "1",
        "extra": ["Reasoning"],
    },
    {
        "repo": "deepseek-ai/DeepSeek-R1-Distill-Qwen-32B",
        "family": "deepseek-r1-distill",
        "generation": "1",
        "extra": ["Reasoning"],
    },
    {
        "repo": "deepseek-ai/DeepSeek-R1-Distill-Llama-70B",
        "family": "deepseek-r1-distill",
        "generation": "1",
        "extra": ["Reasoning"],
    },
    {"repo": "deepseek-ai/DeepSeek-V3", "family": "deepseek-v3", "generation": "3"},
    *[
        {"repo": repo, "family": "gpt-oss", "generation": "1", "extra": ["Reasoning"], **unsloth(repo, ("Q8_0",))}
        for repo in ("openai/gpt-oss-20b", "openai/gpt-oss-120b")
    ],
    {"repo": "allenai/OLMo-2-0425-1B-Instruct", "family": "olmo", "generation": "2.2504"},
    {"repo": "allenai/OLMo-2-1124-7B-Instruct", "family": "olmo", "generation": "2.2411"},
    {"repo": "allenai/OLMo-2-1124-13B-Instruct", "family": "olmo", "generation": "2.2411"},
    {"repo": "allenai/Olmo-3-7B-Instruct", "family": "olmo", "generation": "3", "tokens": CHATML_TOKENS},
    {"repo": "allenai/Olmo-3.1-32B-Instruct", "family": "olmo", "generation": "3.1", "tokens": CHATML_TOKENS},
    {
        "repo": "allenai/Olmo-3-7B-Think",
        "family": "olmo-think",
        "generation": "3",
        "tokens": CHATML_TOKENS,
        "extra": ["Reasoning"],
    },
    {
        "repo": "allenai/Olmo-3.1-32B-Think",
        "family": "olmo-think",
        "generation": "3.1",
        "tokens": CHATML_TOKENS,
        "extra": ["Reasoning"],
    },
    {"repo": "HuggingFaceTB/SmolLM2-360M-Instruct", "family": "smollm", "generation": "2"},
    {"repo": "HuggingFaceTB/SmolLM2-1.7B-Instruct", "family": "smollm", "generation": "2"},
    {"repo": "HuggingFaceTB/SmolLM3-3B", "family": "smollm", "generation": "3"},
    {"repo": "zai-org/GLM-4-9B-0414", "family": "glm", "generation": "4.0414", "tokens": GLM_TOKENS},
    {"repo": "zai-org/GLM-4-32B-0414", "family": "glm", "generation": "4.0414", "tokens": GLM_TOKENS},
    {
        "repo": "zai-org/GLM-4.5-Air",
        "family": "glm",
        "generation": "4.5",
        "tokens": GLM_HYBRID_TOKENS,
        "extra": ["Reasoning"],
        **unsloth("zai-org/GLM-4.5-Air"),
    },
    {
        "repo": "zai-org/GLM-4.6",
        "family": "glm",
        "generation": "4.6",
        "tokens": GLM_HYBRID_TOKENS,
        "extra": ["Reasoning"],
    },
    *[
        {
            "repo": repo,
            "family": "glm",
            "generation": "4.7",
            "tokens": GLM_HYBRID_TOKENS,
            "extra": ["Reasoning"],
            **unsloth(repo),
        }
        for repo in ("zai-org/GLM-4.7-Flash", "zai-org/GLM-4.7")
    ],
    {
        "repo": "zai-org/GLM-5.2",
        "family": "glm",
        "generation": "5.2",
        "tokens": GLM_HYBRID_TOKENS,
        **unsloth("zai-org/GLM-5.2", ("UD-Q4_K_XL",)),
    },
    *[
        {
            "repo": repo,
            "family": family,
            "generation": generation,
            "tasks": ["Safety"],
            "description": f"Safety model: checks requests and answers against {policy}.",
        }
        for repo, family, generation, policy in (
            ("meta-llama/Llama-Guard-3-1B", "llama-guard", "3", "14 hazard categories (S1 to S14)"),
            ("meta-llama/Llama-Guard-3-8B", "llama-guard", "3", "14 hazard categories (S1 to S14)"),
            ("google/shieldgemma-2b", "shieldgemma", "1", "four policies, one at a time"),
            ("google/shieldgemma-9b", "shieldgemma", "1", "four policies, one at a time"),
            ("Qwen/Qwen3Guard-Gen-0.6B", "qwen3guard", "1", "nine categories, with a controversial grade"),
            ("Qwen/Qwen3Guard-Gen-4B", "qwen3guard", "1", "nine categories, with a controversial grade"),
            ("Qwen/Qwen3Guard-Gen-8B", "qwen3guard", "1", "nine categories, with a controversial grade"),
            ("openai/gpt-oss-safeguard-20b", "gpt-oss-safeguard", "1", "a written policy it reasons over"),
            ("openai/gpt-oss-safeguard-120b", "gpt-oss-safeguard", "1", "a written policy it reasons over"),
        )
    ],
    *[
        {
            "repo": repo,
            "family": "granite-embedding",
            "generation": generation,
            "tasks": ["Embedding"],
            "embedding": True,
            "description": description,
            "recommendation": recommendation,
        }
        for repo, generation, description, recommendation in (
            (
                "ibm-granite/granite-embedding-30m-english",
                "1",
                "Embedding model for model indexes: English, 384 dimensions, quick on a CPU.",
                "The default embedding model for indexes; quick on a CPU.",
            ),
            (
                "ibm-granite/granite-embedding-107m-multilingual",
                "1",
                "Embedding model for model indexes: 12 languages, 384 dimensions, runs on a CPU.",
                None,
            ),
            (
                "ibm-granite/granite-embedding-97m-multilingual-r2",
                "2",
                "Embedding model for model indexes: 52 languages and code, 384 dimensions, runs on a CPU.",
                None,
            ),
            (
                "ibm-granite/granite-embedding-311m-multilingual-r2",
                "2",
                "Embedding model for model indexes: 52 languages and code, 768 dimensions, slower on a CPU.",
                None,
            ),
        )
    ],
]


GGUF_PREFERENCE = ("Q8_0", "q8_0", "Q4_K_M")
HEADER_CHUNK = 1 << 24
HEADER_LIMIT = 1 << 28
TOOL_FAMILIES = {"mistral", "mistral-nemo", "mistral-small", "gpt-oss"}
TOOL_GENERATIONS = {
    ("qwen", "2.5"),
    ("qwen", "3"),
    ("qwen", "3.2507"),
    ("qwen-coder", "2.5"),
    ("qwen-coder", "3"),
    ("llama", "3.1"),
    ("llama", "3.2"),
    ("llama", "3.3"),
    ("smollm", "3"),
    ("qwen", "3.5"),
    ("qwen", "3.6"),
    ("qwen", "3.8"),
    ("qwen", "4"),
    ("qwen-coder", "3.2601"),
    ("granite", "4.2"),
    ("glm", "4.5"),
    ("glm", "4.6"),
    ("glm", "4.7"),
    ("glm", "5.2"),
}
THINKING_GENERATIONS = {
    ("qwen", "3"),
    ("qwen", "3.5"),
    ("qwen", "3.6"),
    ("qwen", "3.8"),
    ("qwen", "4"),
    ("granite", "4.2"),
    ("glm", "5.2"),
    ("smollm", "3"),
}


def tool_calling(candidate: dict[str, Any]) -> list[str]:
    family, generation = candidate["family"], candidate["generation"]
    return ["Tools"] if family in TOOL_FAMILIES or (family, generation) in TOOL_GENERATIONS else []


def hybrid_reasoning(candidate: dict[str, Any]) -> list[str]:
    hybrid = (candidate["family"], candidate["generation"]) in THINKING_GENERATIONS
    return ["Reasoning"] if hybrid and "Reasoning" not in candidate.get("extra", []) else []


def capabilities_of(candidate: dict[str, Any]) -> list[str]:
    tasks = list(candidate.get("tasks", ["Chat", "Classification", "Extraction"]))
    return tasks + candidate.get("extra", []) + hybrid_reasoning(candidate) + tool_calling(candidate)


def slug(repo: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "-", repo.split("/", 1)[1].lower()).strip("-")


def files_of(info: dict[str, Any], keep: Any) -> list[dict[str, Any]]:
    found = []
    for sibling in info.get("siblings", []):
        if keep(sibling["rfilename"]):
            lfs = sibling.get("lfs") or {}
            size = sibling.get("size") or lfs.get("size") or 0
            found.append({"path": sibling["rfilename"], "size": size, "sha256": lfs.get("sha256")})
    return sorted(found, key=lambda item: item["path"])


def quant_file(path: str, quant: str, stem: str) -> bool:
    folder, _, name = path.rpartition("/")
    if not folder:
        return name == f"{stem}-{quant}.gguf"
    return folder == quant and name.endswith(".gguf") and f"-{quant}-" in name


class Builder:
    def __init__(self, client: httpx.Client) -> None:
        self.client = client
        self.rejected: list[str] = []

    def info(self, repo: str) -> dict[str, Any] | None:
        response = self.client.get(f"{HUB}/api/models/{repo}", params={"blobs": "true"})
        return response.json() if response.status_code == 200 else None

    def config(self, repo: str, revision: str) -> dict[str, Any]:
        response = self.client.get(f"{HUB}/{repo}/resolve/{revision}/config.json")
        return response.json() if response.status_code == 200 else {}

    def reject(self, repo: str, reason: str) -> None:
        self.rejected.append(f"{repo}: {reason}")

    def licence(self, repo: str, info: dict[str, Any]) -> str | None:
        card = info.get("cardData") or {}
        found = card.get("license")
        if found == "other":
            found = card.get("license_name")
        found = LICENCE_OVERRIDES.get(repo) or found
        return found if found in LICENCES else None

    def variant(self, entry_id: str, repo: str, info: dict[str, Any], precision: str, requires: dict) -> dict:
        files = files_of(info, needed)
        weights = sum(item["size"] for item in files if item["path"].endswith(".safetensors"))
        return {
            "id": f"{entry_id}:{precision}:safetensors",
            "label": f"{precision.upper()} safetensors",
            "format": "safetensors",
            "precision": precision,
            "repo": repo,
            "revision": info["sha"],
            "files": files,
            "size_bytes": sum(item["size"] for item in files),
            "weights_bytes": weights,
            "runtimes": ["transformers", "sglang", "vllm"] + (["mlx"] if not requires.get("accelerator") else []),
            "requires": requires,
        }

    def gguf_header(self, repo: str, revision: str, path: str) -> Header | None:
        size = HEADER_CHUNK
        while size <= HEADER_LIMIT:
            headers = {"Range": f"bytes=0-{size - 1}"}
            response = self.client.get(f"{HUB}/{repo}/resolve/{revision}/{path}", headers=headers)
            if response.status_code not in (200, 206):
                return None
            try:
                return read_header(io.BytesIO(response.content))
            except ValueError:
                if len(response.content) < size:
                    return None
                size *= 2
        return None

    def with_facts(self, repo: str, revision: str, files: list[dict[str, Any]]) -> list[dict[str, Any]]:
        headers: dict[str, tuple[Header, int]] = {}
        for item in files:
            if item["path"].endswith(".gguf") and (found := self.gguf_header(repo, revision, item["path"])):
                headers[item["path"]] = (found, item["size"])
        facts = variant_facts(headers)
        return [item | facts.get(item["path"], {}) for item in files]

    def gguf_file_variant(
        self, entry_id: str, repo: str, info: dict[str, Any], quant: str, files: list[dict[str, Any]]
    ) -> dict[str, Any]:
        return {
            "id": f"{entry_id}:{quant.lower()}:gguf",
            "label": f"GGUF {quant.upper()}",
            "format": "gguf",
            "precision": quant.lower(),
            "repo": repo,
            "revision": info["sha"],
            "files": files,
            "size_bytes": sum(item["size"] for item in files),
            "weights_bytes": sum(item["size"] for item in files if item["path"].endswith(".gguf")),
            "runtimes": ["llama.cpp"],
            "requires": {},
        }

    def gguf_variant(self, entry_id: str, repo: str) -> dict[str, Any] | None:
        info = self.info(repo)
        if info is None:
            return None
        ggufs = [s["rfilename"] for s in info.get("siblings", []) if s["rfilename"].endswith(".gguf")]
        chosen = next((name for marker in GGUF_PREFERENCE for name in ggufs if marker in name), None)
        if chosen is None:
            return None
        files = files_of(info, lambda path: path in (chosen, "LICENSE"))
        quant = next(marker for marker in GGUF_PREFERENCE if marker in chosen)
        return self.gguf_file_variant(entry_id, repo, info, quant, files)

    def gguf_quant_variants(self, entry_id: str, repo: str, quants: tuple[str, ...]) -> list[dict[str, Any]]:
        info = self.info(repo)
        if info is None:
            return []
        found = []
        stem = repo.split("/", 1)[1].removesuffix("-GGUF")
        for quant in quants:
            files = files_of(info, lambda path, quant=quant: path == "LICENSE" or quant_file(path, quant, stem))
            if any(item["path"].endswith(".gguf") for item in files):
                files = self.with_facts(repo, info["sha"], files)
                found.append(self.gguf_file_variant(entry_id, repo, info, quant, files))
        return found

    def entry(self, candidate: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any] | None:
        repo = candidate["repo"]
        organisation = repo.split("/", 1)[0]
        if organisation not in PUBLISHERS:
            self.reject(repo, "publisher not approved")
            return None
        info = self.info(repo)
        if info is None:
            self.reject(repo, "not found on the hub")
            return None
        licence = self.licence(repo, info)
        if licence is None:
            self.reject(repo, f"licence {(info.get('cardData') or {}).get('license')} not enterprise-acceptable")
            return None
        config = (info.get("config") or {}) | self.config(repo, info["sha"])
        architecture = config.get("model_type", "")
        embedding = bool(candidate.get("embedding")) and architecture in EMBEDDING_ARCHITECTURES
        if architecture not in SUPPORTED_ARCHITECTURES and not embedding:
            self.reject(repo, f"architecture {architecture or 'unknown'} not supported by our engines")
            return None
        if not any(s["rfilename"].endswith(".safetensors") for s in info.get("siblings", [])):
            self.reject(repo, "no safetensors weights")
            return None
        entry_id = previous["id"] if previous else slug(repo)
        variant = self.variant(entry_id, repo, info, "bf16", {})
        params = (
            candidate.get("params_b")
            or ((info.get("safetensors") or {}).get("total") or variant["weights_bytes"] / 2) / 1e9
        )
        moe = (
            "moe" in architecture
            or "num_experts" in config
            or "num_local_experts" in config
            or "n_routed_experts" in config
            or has_experts(config)
            or architecture == "gpt_oss"
        )
        size_tier = candidate.get("tier") or tier(params, moe and params > 15, variant["weights_bytes"] / 1e9)
        if size_tier == "XL":
            variant["runtimes"] = ["sglang", "vllm"]
        if embedding:
            variant["runtimes"] = ["transformers"]
        variants = [variant]
        if candidate.get("fp8"):
            fp8 = self.info(candidate["fp8"])
            if fp8 is not None:
                requires = {"accelerator": "cuda", "note": "FP8 weights need an NVIDIA GPU (CUDA)."}
                variants.append(self.variant(entry_id, candidate["fp8"], fp8, "fp8", requires))
        if candidate.get("runtimes"):
            for found in variants:
                found["runtimes"] = list(candidate["runtimes"])
        if candidate.get("gguf_quants"):
            variants += self.gguf_quant_variants(entry_id, candidate["gguf"], candidate["gguf_quants"])
        elif candidate.get("gguf"):
            gguf = self.gguf_variant(entry_id, candidate["gguf"])
            if gguf is not None:
                variants.append(gguf)
        name, summary, url = LICENCES[licence]
        tokens = candidate.get("tokens", {"stop_tokens": [], "template_kwargs": {}})
        base = {
            "id": entry_id,
            "name": repo.split("/", 1)[1].replace("-", " ").replace("_", " "),
            "description": candidate.get("description")
            or f"{PUBLISHERS[organisation]} instruct model, {params:.1f}B parameters"
            + (" (mixture of experts)" if moe else "")
            + ".",
            "provider": PUBLISHERS[organisation],
            "repo": repo,
            "capabilities": capabilities_of(candidate),
            "recommended": bool(candidate.get("recommendation")),
            "recommendation": candidate.get("recommendation"),
            "gated": bool(info.get("gated")),
            "stop_tokens": tokens["stop_tokens"],
            "template_kwargs": tokens["template_kwargs"],
        }
        if previous:
            base |= {
                key: previous[key]
                for key in (
                    "name",
                    "description",
                    "stop_tokens",
                    "template_kwargs",
                )
                if key in previous
            }
            kept = {variant["id"]: variant for variant in previous["variants"]}
            variants = [
                kept.get(variant["id"], variant) | {"runtimes": variant["runtimes"], "requires": variant["requires"]}
                for variant in variants
            ]
        return base | {
            "min_version": candidate.get("min_version") or (previous or {}).get("min_version") or release(),
            "popularity": int(info.get("downloads") or 0),
            "context_tokens": context_of(config) or (previous or {}).get("context_tokens"),
            "released": released_of(info),
            "license": licence,
            "license_name": name,
            "license_summary": summary,
            "license_url": url,
            "family": candidate["family"],
            "generation": candidate["generation"],
            "architecture": architecture,
            "tier": size_tier,
            "params_b": round(params, 2),
            "moe": moe,
            "shape": shape_of(config) or (previous or {}).get("shape"),
            "variants": variants,
        }


def catalogue_rows(entry: dict[str, Any]) -> tuple[CatalogModel, list[CatalogVariant]]:
    model = CatalogModel(id=entry["id"], **{key: entry[key] for key in ENTRY_FIELDS if key in entry})
    variants = [
        CatalogVariant(id=data["id"], position=position, **{key: data[key] for key in VARIANT_FIELDS})
        for position, data in enumerate(entry["variants"])
    ]
    return model, variants


def serve_need(variant: CatalogVariant, hardware: Hardware) -> int | None:
    found = variant_fit(variant, [hardware])
    return int(found["needed_bytes"]) if found["level"] in RUNS else None


def experts_in_ram(variant: CatalogVariant) -> dict[str, int] | None:
    layout = ExpertLayout.of(variant.files)
    found = offload(layout, least_gpu(layout)) if layout is not None else None
    return None if found is None else {"gpu_bytes": found.gpu_bytes, "ram_bytes": found.ram_bytes}


def train_needs(entry: CatalogModel, variant: CatalogVariant) -> dict[str, int | None]:
    reference = train_fit(entry, variant, [])
    if reference.needed_bytes is None or is_embedder(entry.repo):
        return {"lora_bytes": None, "qlora_bytes": None, "lora_mac_bytes": None}
    base = catalogue_base(entry, variant)
    return {
        "lora_bytes": smallest_peak(base, REFERENCE_MACHINE, Settings(strategy=LORA), REFERENCE_SEQ),
        "qlora_bytes": reference.needed_bytes,
        "lora_mac_bytes": smallest_peak(base, APPLE_TRAINER, Settings(), REFERENCE_SEQ),
    }


def memory_of(entry: dict[str, Any]) -> list[dict[str, Any]]:
    model, variants = catalogue_rows(entry)
    return [
        {
            "run_bytes": serve_need(variant, NVIDIA_GPU),
            "run_mac_bytes": serve_need(variant, APPLE_GPU),
            "experts_in_ram": experts_in_ram(variant),
            **train_needs(model, variant),
        }
        for variant in variants
    ]


def with_memory(entries: list[dict[str, Any]]) -> None:
    for entry in entries:
        for variant, memory in zip(entry["variants"], memory_of(entry), strict=True):
            variant["memory"] = memory


def write(stamp: str, entries: list[dict[str, Any]]) -> None:
    with_memory(entries)
    found = {"snapshot": stamp, "source": HUB, "memory": MEMORY_BASIS, "entries": entries}
    OUT.write_text(json.dumps(found, indent=1) + "\n")


def release() -> str:
    return str(tomllib.loads(PYPROJECT.read_text())["project"]["version"])


def generation_key(value: str) -> tuple[float, ...]:
    key: list[float] = []
    for position, part in enumerate(value.split(".")):
        if part.isdigit():
            key.extend((0.0, float(part)) if position and len(part) == 4 else (float(part),))
    return tuple(key)


def mark_superseded(entries: list[dict[str, Any]]) -> None:
    for entry in entries:
        newer = [
            other
            for other in entries
            if other["family"] == entry["family"]
            and generation_key(other["generation"]) > generation_key(entry["generation"])
            and other["moe"] == entry["moe"]
            and 1 / 1.5 <= other["params_b"] / entry["params_b"] <= 1.5
        ]
        best = max(
            newer,
            key=lambda e: (generation_key(e["generation"]), -abs(e["params_b"] - entry["params_b"])),
            default=None,
        )
        entry["superseded_by"] = best["id"] if best else None


def refresh_memory() -> None:
    found = json.loads(OUT.read_text())
    write(found["snapshot"], found["entries"])
    print(f"memory estimates for {len(found['entries'])} entries -> {OUT}", file=sys.stderr)


def main() -> None:
    if "--memory" in sys.argv[1:]:
        refresh_memory()
        return
    previous = {entry["repo"]: entry for entry in json.loads(OUT.read_text())["entries"]} if OUT.exists() else {}
    with httpx.Client(timeout=httpx.Timeout(30.0), follow_redirects=True) as client:
        builder = Builder(client)
        entries = []
        for candidate in CANDIDATES:
            found = builder.entry(candidate, previous.get(candidate["repo"]))
            if found is not None:
                entries.append(found)
                print(f"ok  {found['tier']:>2} {found['id']}", file=sys.stderr)
    mark_superseded(entries)
    for position, entry in enumerate(entries):
        entry["position"] = position
    for line in builder.rejected:
        print(f"skip {line}", file=sys.stderr)
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M")
    write(stamp, entries)
    print(f"{len(entries)} entries, {len(builder.rejected)} rejected -> {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()

import os
from collections.abc import Mapping

HUB_OFFLINE = {"HF_HUB_OFFLINE": "1", "USE_HUB_KERNELS": "NO"}

DENIED = frozenset(
    {
        "MINIBRAIN_ADMIN_PASSWORD",
        "MINIBRAIN_ADMIN_PASSWORD_FILE",
        "MINIBRAIN_API_KEY",
        "MINIBRAIN_DATABASE_URL",
        "MINIBRAIN_ENGINE_TOKEN",
        "MINIBRAIN_FRONT_DOOR_KEY",
        "MINIBRAIN_GATEWAY_TOKEN",
        "MINIBRAIN_HSM_PIN",
        "MINIBRAIN_HSM_PIN_FILE",
        "MINIBRAIN_JOB_CONNECTION",
        "MINIBRAIN_JOIN_TOKEN",
        "MINIBRAIN_MASTER_KEY_FILE",
        "MINIBRAIN_METRICS_TOKEN",
        "MINIBRAIN_OIDC_CLIENT_SECRET",
        "MINIBRAIN_REFERENCE_KEY",
        "MINIBRAIN_VAULT_SECRET_ID",
        "MINIBRAIN_VAULT_SECRET_ID_FILE",
        "MINIBRAIN_VAULT_TOKEN",
        "MINIBRAIN_VAULT_TOKEN_FILE",
        "MINIBRAIN_WORKER_TOKEN",
        "PGPASSWORD",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "OPENROUTER_API_KEY",
        "GOOGLE_API_KEY",
    }
)
DENIED_PREFIXES = ("MINIBRAIN_CONNECTION_", "VAULT_")

ALLOWED = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "SHELL",
        "LANG",
        "LANGUAGE",
        "TZ",
        "TMPDIR",
        "TMP",
        "TEMP",
        "VIRTUAL_ENV",
        "MINIBRAIN_ENGINE_OWNER",
        "MINIBRAIN_ENGINE_SLOT",
        "LD_LIBRARY_PATH",
        "DYLD_LIBRARY_PATH",
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "TOKENIZERS_PARALLELISM",
        "HF_HOME",
        "HF_HUB_CACHE",
        "HF_DATASETS_CACHE",
        "TRANSFORMERS_CACHE",
        "XDG_CACHE_HOME",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "REQUESTS_CA_BUNDLE",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "no_proxy",
        "all_proxy",
    }
)
ALLOWED_PREFIXES = (
    "LC_",
    "PYTHON",
    "UV_",
    "CONDA_",
    "CUDA_",
    "CUDNN_",
    "NVIDIA_",
    "NCCL_",
    "ROCM_",
    "ROCR_",
    "HIP_",
    "HSA_",
    "TORCH",
    "PYTORCH_",
    "TRITON_",
    "VLLM_",
    "SGLANG_",
    "FLASHINFER_",
)


def denied(name: str) -> bool:
    return name in DENIED or name.startswith(DENIED_PREFIXES)


def allowed(name: str) -> bool:
    return name in ALLOWED or name.startswith(ALLOWED_PREFIXES)


def without_credentials(given: Mapping[str, str], parent: Mapping[str, str] | None = None) -> dict[str, str]:
    source = os.environ if parent is None else parent
    return {name: value for name, value in source.items() if not denied(name)} | HUB_OFFLINE | dict(given)


def only_runtime(given: Mapping[str, str], parent: Mapping[str, str] | None = None) -> dict[str, str]:
    source = os.environ if parent is None else parent
    kept = {name: value for name, value in source.items() if allowed(name) and not denied(name)}
    return kept | HUB_OFFLINE | dict(given)

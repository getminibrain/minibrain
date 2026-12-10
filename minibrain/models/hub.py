import os


def endpoint() -> str:
    return (
        os.environ.get("MINIBRAIN_HF_ENDPOINT") or os.environ.get("HF_ENDPOINT") or "https://huggingface.co"
    ).rstrip("/")


def offline() -> bool:
    return os.environ.get("MINIBRAIN_OFFLINE", "").strip().lower() in {"1", "true", "yes"}


def token() -> str | None:
    return os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN") or None


def headers() -> dict[str, str]:
    found = token()
    return {"Authorization": f"Bearer {found}"} if found else {}


def file_url(repo: str, revision: str, path: str) -> str:
    return f"{endpoint()}/{repo}/resolve/{revision}/{path}"

import os
import secrets
from collections.abc import Callable, Hashable, Iterator
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from minibrain import provision, shared_secrets
from minibrain.artifacts import ArtifactStore, is_artifact_id
from minibrain.encryption.envelope import HEADER
from minibrain.pinned_http import OFF_LIMITS, refusal_of, written_off_limits
from minibrain.registry.models import AuditEvent
from minibrain.registry.settings_store import read, write
from minibrain.settings import Settings

KEY = "storage"
FIRST_PART = 5 * 1024 * 1024
COPY_PART = 5 * 1024 * 1024 * 1024
CREDENTIAL_FILE = shared_secrets.BUCKET_KEY
CREDENTIAL_ENV = "MINIBRAIN_STORAGE_S3_SECRET"
LOCAL = "local"
AWS_DOMAIN = "amazonaws.com"
S3 = "s3"


SAVED_ENDPOINT_ONLY = "the saved secret goes only to {saved}; give the secret again to {action} {draft}"


class StorageError(Exception):
    pass


@dataclass(frozen=True)
class StorageConfig:
    kind: str = LOCAL
    endpoint: str = ""
    bucket: str = ""
    prefix: str = "minibrain"
    region: str = ""
    access_key: str = ""


def load_config(session: Session) -> StorageConfig:
    found = provision.provided("storage")
    if found:
        return replace(
            StorageConfig(),
            **{name: str(found.values[name]) for name in asdict(StorageConfig()) if name in found.values},
        )
    stored = read(session, KEY, {}) or {}
    known = {name: str(stored[name]) for name in asdict(StorageConfig()) if name in stored}
    return replace(StorageConfig(), **known)


def secret_path(settings: Settings) -> Path:
    return settings.secrets_dir() / CREDENTIAL_FILE


def outside_secret() -> str | None:
    named = provision.read_storage_secret(provision.provided("storage"))
    if named is not None:
        return named
    return os.environ.get(CREDENTIAL_ENV, "").strip() or None


def read_secret(session: Session, settings: Settings) -> str:
    found = outside_secret()
    if found is not None:
        return found
    try:
        held = shared_secrets.stored(session, settings, CREDENTIAL_FILE)
    except shared_secrets.UNREADABLE as error:
        raise StorageError(f"the bucket's secret key cannot be decrypted: {error}") from error
    if held is not None:
        return held
    return shared_secrets.file_value(settings, CREDENTIAL_FILE)


def secret_saved(session: Session, settings: Settings) -> bool:
    found = outside_secret()
    if found is not None:
        return bool(found)
    return shared_secrets.held(session, CREDENTIAL_FILE) or bool(shared_secrets.file_value(settings, CREDENTIAL_FILE))


def write_secret(session: Session, settings: Settings, value: str) -> None:
    shared_secrets.store(session, settings, CREDENTIAL_FILE, value)
    secret_path(settings).unlink(missing_ok=True)


def clean(config: StorageConfig) -> StorageConfig:
    endpoint = config.endpoint.strip().rstrip("/")
    if endpoint and urlparse(endpoint).scheme not in ("http", "https"):
        raise StorageError("the endpoint must start with https:// or http://")
    host = urlparse(endpoint).hostname or ""
    if written_off_limits(host):
        raise StorageError(f"the endpoint {host} is {OFF_LIMITS}")
    return replace(
        config,
        endpoint=endpoint,
        bucket=config.bucket.strip(),
        prefix=config.prefix.strip().strip("/"),
        region=config.region.strip(),
        access_key=config.access_key.strip(),
    )


def require_complete(config: StorageConfig, secret: str) -> None:
    missing = [
        label
        for label, value in (
            ("endpoint", config.endpoint),
            ("bucket", config.bucket),
            ("access key", config.access_key),
            ("secret key", secret),
        )
        if not value
    ]
    if missing:
        raise StorageError(f"S3 storage needs {', '.join(missing)}")


def addressing(endpoint: str) -> str:
    host = urlparse(endpoint).hostname or ""
    return "virtual" if host == AWS_DOMAIN or host.endswith(f".{AWS_DOMAIN}") else "path"


def s3_filesystem(config: StorageConfig, secret: str) -> Any:
    import s3fs

    from minibrain.pinned_aio import PinnedResolver

    return s3fs.S3FileSystem(
        key=config.access_key,
        secret=secret,
        endpoint_url=config.endpoint,
        skip_instance_cache=True,
        client_kwargs={"region_name": config.region or "us-east-1"},
        config_kwargs={
            "s3": {"addressing_style": addressing(config.endpoint)},
            "signature_version": "s3v4",
            "retries": {"max_attempts": 2, "mode": "standard"},
            "connect_timeout": 5,
            "read_timeout": 60,
            "connector_args": {"resolver": PinnedResolver()},
        },
    )


FILESYSTEMS: dict[str, Callable[[StorageConfig, str], Any]] = {S3: s3_filesystem}


class BucketBlobs:
    def __init__(self, filesystem: Any, config: StorageConfig) -> None:
        self.fs = filesystem
        self.root = "/".join(part for part in (config.bucket, config.prefix, "artifacts") if part)
        self.location = f"s3://{self.root} at {config.endpoint}"

    def key(self, artifact_id: str) -> str:
        if not is_artifact_id(artifact_id):
            raise StorageError(f"not an artifact id: {artifact_id}")
        return f"{self.root}/{artifact_id[:2]}/{artifact_id}"

    def describe(self) -> str:
        return self.location

    def has(self, artifact_id: str) -> bool:
        return bool(self.fs.exists(self.key(artifact_id)))

    def upload(self, source: Path, artifact_id: str) -> None:
        try:
            self.fs.put_file(str(source), self.key(artifact_id), mode="create")
        except FileExistsError:
            return

    def replace(self, source: Path, artifact_id: str) -> None:
        self.fs.put_file(str(source), self.key(artifact_id))

    def download(self, artifact_id: str, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        self.fs.get_file(self.key(artifact_id), str(target))

    def open(self, artifact_id: str) -> BinaryIO:
        return self.fs.open(self.key(artifact_id), "rb")

    def delete(self, artifact_id: str) -> None:
        key = self.key(artifact_id)
        if self.fs.exists(key):
            self.fs.rm_file(key)

    def ids(self) -> Iterator[str]:
        for path in sorted(self.fs.find(self.root)):
            name = str(path).rsplit("/", 1)[-1]
            if is_artifact_id(name) and str(path).rstrip("/").endswith(f"{name[:2]}/{name}"):
                yield name

    def head(self, artifact_id: str) -> bytes:
        return bytes(self.fs.cat_file(self.key(artifact_id), start=0, end=HEADER))

    def identity(self, stream: BinaryIO) -> Hashable | None:
        details = getattr(stream, "details", None)
        if not isinstance(details, dict) or not details.get("ETag"):
            return None
        version = details.get("VersionId") or ""
        return (self.location, str(details["ETag"]), str(version), str(details.get("LastModified")), details["size"])

    def sign(self, artifact_id: str, seconds: int) -> str:
        return str(self.fs.sign(self.key(artifact_id), expiration=seconds))

    def rewrite_head(self, artifact_id: str, head: bytes) -> None:
        path = self.key(artifact_id)
        size = int(self.fs.info(path)["size"])
        if size <= FIRST_PART + len(head):
            self.fs.pipe_file(path, head + bytes(self.fs.cat_file(path, start=len(head), end=size)))
            return
        bucket, key = path.split("/", 1)
        etag = self.fs.call_s3("head_object", Bucket=bucket, Key=key)["ETag"]
        first = head + bytes(self.fs.cat_file(path, start=len(head), end=FIRST_PART))
        upload = self.fs.call_s3("create_multipart_upload", Bucket=bucket, Key=key)["UploadId"]
        target = {"Bucket": bucket, "Key": key, "UploadId": upload}
        try:
            parts = [
                {"PartNumber": 1, "ETag": self.fs.call_s3("upload_part", PartNumber=1, Body=first, **target)["ETag"]}
            ]
            for number, start in enumerate(range(FIRST_PART, size, COPY_PART), start=2):
                copied = self.fs.call_s3(
                    "upload_part_copy",
                    PartNumber=number,
                    CopySource={"Bucket": bucket, "Key": key},
                    CopySourceRange=f"bytes={start}-{min(start + COPY_PART, size) - 1}",
                    CopySourceIfMatch=etag,
                    **target,
                )
                parts.append({"PartNumber": number, "ETag": copied["CopyPartResult"]["ETag"]})
            self.fs.call_s3("complete_multipart_upload", MultipartUpload={"Parts": parts}, **target)
        except BaseException:
            self.fs.call_s3("abort_multipart_upload", **target)
            raise
        self.fs.invalidate_cache(path)


def bucket_for(config: StorageConfig, secret: str) -> BucketBlobs | None:
    if not config.endpoint or not config.bucket or not config.access_key or not secret:
        return None
    return BucketBlobs(FILESYSTEMS[S3](config, secret), config)


def apply(store: ArtifactStore, session: Session, settings: Settings) -> None:
    config = load_config(session)
    store.use(bucket_for(config, read_secret(session, settings)), writes=config.kind == S3)


def check(config: StorageConfig, secret: str) -> None:
    require_complete(config, secret)
    blobs = bucket_for(config, secret)
    if blobs is None:
        raise StorageError("S3 storage is not fully set up")
    probe = f"{blobs.root}/.minibrain-check-{secrets.token_hex(8)}"
    payload = secrets.token_bytes(32)
    try:
        with blobs.fs.open(probe, "wb") as stream:
            stream.write(payload)
        with blobs.fs.open(probe, "rb") as stream:
            echoed = stream.read()
        blobs.fs.rm_file(probe)
    except Exception as error:
        refused = refusal_of(error)
        reason = str(refused) if refused is not None else f"{type(error).__name__}: {error}"
        raise StorageError(f"could not write to {blobs.describe()}: {reason}") from error
    if echoed != payload:
        raise StorageError(f"{blobs.describe()} returned different bytes than were written")


def target_of(config: StorageConfig) -> str:
    return f"{config.endpoint} ({config.region})" if config.region else config.endpoint


def elsewhere(saved: StorageConfig, draft: StorageConfig, action: str) -> str | None:
    if saved.kind != S3 or (draft.endpoint, draft.region) == (saved.endpoint, saved.region):
        return None
    return SAVED_ENDPOINT_ONLY.format(saved=target_of(saved), action=action, draft=target_of(draft))


def save(session: Session, settings: Settings, update: StorageConfig, secret: str | None, actor: str) -> StorageConfig:
    provision.provided("storage").refuse_all("Storage")
    config = clean(update)
    if config.kind not in (LOCAL, S3):
        raise StorageError("storage is either a local folder or S3-compatible")
    problem = None if secret or config.kind != S3 else elsewhere(clean(load_config(session)), config, "save")
    if problem is not None:
        raise StorageError(problem)
    if config.kind == S3:
        check(config, secret or read_secret(session, settings))
    if secret:
        write_secret(session, settings, secret)
    before = load_config(session)
    write(session, KEY, asdict(config))
    session.add(
        AuditEvent(
            actor=actor,
            action="storage.update",
            target=KEY,
            detail={"from": before.kind, "to": config.kind, "endpoint": config.endpoint, "bucket": config.bucket},
        )
    )
    return config

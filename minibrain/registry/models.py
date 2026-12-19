from contextvars import ContextVar
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    LargeBinary,
    Table,
    UniqueConstraint,
    event,
    false,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from minibrain.redaction import redact
from minibrain.registry.db import Base, UtcDateTime

PEER_ADDRESS: ContextVar[str | None] = ContextVar("peer_address", default=None)
SIGNED_IN: ContextVar[tuple[str, str, int] | None] = ContextVar("signed_in", default=None)
KEY_IN_USE: ContextVar[dict[str, str] | None] = ContextVar("key_in_use", default=None)
SYSTEM_ACTOR = "system"


def now() -> datetime:
    return datetime.now(UTC)


def peer_address() -> str | None:
    return PEER_ADDRESS.get()


class VersionKind(StrEnum):
    PROMPT = "prompt"
    LORA = "lora"
    FULL = "full"


TRAINED_KINDS = (VersionKind.LORA, VersionKind.FULL)


class VersionStatus(StrEnum):
    TRAINING = "training"
    EVALUATING = "evaluating"
    READY = "ready"
    FAILED = "failed"
    CANCELLED = "cancelled"
    DELETING = "deleting"


STOPPED_VERSIONS = (VersionStatus.FAILED, VersionStatus.CANCELLED)


class FeedbackStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class JobKind(StrEnum):
    TRAIN = "train"
    EVAL = "eval"
    DOWNLOAD = "download"
    IMPORT = "import"
    CATALOG_SYNC = "catalog_sync"
    VERIFY = "verify"
    REPAIR = "repair"
    JUDGE = "judge"
    EXPORT = "export"
    REFERENCE = "reference"
    SQL = "sql"
    GENERAL = "general"
    LABEL = "label"
    INDEX_SYNC = "index_sync"
    NAMES_MODEL = "names_model"


class BaseModelStatus(StrEnum):
    DOWNLOADING = "downloading"
    IMPORTING = "importing"
    AVAILABLE = "available"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TeardownKind(StrEnum):
    DELETE = "delete"
    UNDEPLOY = "undeploy"


class TeardownStatus(StrEnum):
    RUNNING = "running"
    FAILED = "failed"


class TeardownStep(StrEnum):
    STOPPING = "stopping"
    REMOVING = "removing"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    PAUSED = "paused"


class AttemptOutcome(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    LOST = "lost"
    CANCELLED = "cancelled"
    PAUSED = "paused"


QUEUED_OR_RUNNING = (JobStatus.QUEUED, JobStatus.RUNNING)
ACTIVE_JOB_STATUSES = (JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.PAUSED)
FINAL_JOB_STATUSES = (JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED)
ACTIVE_JOB = text("status IN ('queued', 'running', 'paused')")


class Artifact(Base):
    __tablename__ = "artifacts"

    id: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    packing: Mapped[str]
    name: Mapped[str]
    size: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)


dataset_sources = Table(
    "dataset_sources",
    Base.metadata,
    Column("dataset_id", ForeignKey("datasets.id", ondelete="CASCADE"), primary_key=True),
    Column("source_id", ForeignKey("sources.id"), primary_key=True),
)


class Source(Base):
    __tablename__ = "sources"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    filename: Mapped[str]
    table_name: Mapped[str] = mapped_column(unique=True)
    kind: Mapped[str] = mapped_column(default="upload")
    path: Mapped[str | None] = mapped_column(default=None)
    format: Mapped[str | None] = mapped_column(default=None)
    artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id"), default=None)
    connection_id: Mapped[int | None] = mapped_column(ForeignKey("connections.id"), default=None)
    query: Mapped[str | None] = mapped_column(default=None)
    change_column: Mapped[str | None] = mapped_column(default=None)
    size: Mapped[int] = mapped_column(BigInteger, default=0)
    description: Mapped[str | None] = mapped_column(default=None)
    tags: Mapped[list[str] | None] = mapped_column(JSON, default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    encoding: Mapped[str | None] = mapped_column(default=None)
    origin: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    json_path: Mapped[str | None] = mapped_column(default=None)
    header_name: Mapped[str | None] = mapped_column(default=None)
    secret: Mapped[str | None] = mapped_column(default=None)

    connection: Mapped["Connection | None"] = relationship(back_populates="sources")
    datasets: Mapped[list["Dataset"]] = relationship(
        secondary=dataset_sources, back_populates="sources", order_by="Dataset.name"
    )


class Connection(Base):
    __tablename__ = "connections"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    kind: Mapped[str]
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    secret: Mapped[str | None] = mapped_column(default=None)
    secret_ref: Mapped[dict[str, str] | None] = mapped_column(JSON, default=None)
    origin: Mapped[str] = mapped_column(default="ui")
    problem: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)

    sources: Mapped[list[Source]] = relationship(back_populates="connection", order_by="Source.name")


class DatasetFolder(Base):
    __tablename__ = "dataset_folders"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("dataset_folders.id"), default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)


class Dataset(Base):
    __tablename__ = "datasets"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id"), default=None)
    folder_id: Mapped[int | None] = mapped_column(
        ForeignKey("dataset_folders.id", ondelete="SET NULL", name="fk_datasets_folder"), default=None
    )
    template: Mapped[dict[str, str] | None] = mapped_column(JSON, default=None)
    sql: Mapped[str | None] = mapped_column(default=None)
    description: Mapped[str | None] = mapped_column(default=None)
    tags: Mapped[list[str] | None] = mapped_column(JSON, default=None)
    dismissed: Mapped[dict[str, str] | None] = mapped_column(JSON, default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    steps: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, default=None)
    recognisers: Mapped[list[dict[str, str]] | None] = mapped_column(JSON, default=None)

    source: Mapped[Source | None] = relationship()
    sources: Mapped[list[Source]] = relationship(
        secondary=dataset_sources, back_populates="datasets", order_by="Source.name"
    )
    models: Mapped[list["Model"]] = relationship(back_populates="dataset")
    versions: Mapped[list["DatasetVersion"]] = relationship(back_populates="dataset", order_by="DatasetVersion.id")


class Model(Base):
    __tablename__ = "models"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    preset: Mapped[str]
    base_model: Mapped[str]
    contract: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    breaking_confirmed: Mapped[bool] = mapped_column(default=False)
    instructions: Mapped[str | None] = mapped_column(default=None)
    graders: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    promotion: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    dataset_id: Mapped[int | None] = mapped_column(ForeignKey("datasets.id", ondelete="SET NULL"), default=None)
    current_version: Mapped[int | None] = mapped_column(default=None)
    last_version: Mapped[int] = mapped_column(default=-1)
    description: Mapped[str] = mapped_column(default="")
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    request_bodies: Mapped[bool] = mapped_column(default=False)
    updated_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=now)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    judge_model: Mapped[str | None] = mapped_column(default=None)
    first_live_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    labels_dismissed: Mapped[list[int] | None] = mapped_column(JSON, default=None)
    safety: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    avatar: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    database: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    live_scoring: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    live_cursor: Mapped[int] = mapped_column(default=0, server_default="0")

    dataset: Mapped["Dataset | None"] = relationship(back_populates="models")
    versions: Mapped[list["Version"]] = relationship(back_populates="model", cascade="all, delete-orphan")
    jobs: Mapped[list["Job"]] = relationship(back_populates="model", passive_deletes=True)
    key_scopes: Mapped[list["KeyScope"]] = relationship(back_populates="model", cascade="all, delete-orphan")
    teardown: Mapped["Teardown | None"] = relationship(viewonly=True)
    deployment: Mapped["Deployment | None"] = relationship(
        back_populates="model", cascade="all, delete-orphan", lazy="selectin"
    )


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (
        Index("uq_dataset_versions_number", "dataset_id", "number", unique=True),
        Index("ix_dataset_versions_hash", "dataset_id", "hash"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int | None] = mapped_column(ForeignKey("datasets.id", ondelete="SET NULL"), default=None)
    number: Mapped[int | None] = mapped_column(default=None)
    base_id: Mapped[int | None] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="SET NULL", name="fk_dataset_versions_base"), default=None
    )
    hash: Mapped[str]
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"))
    counts: Mapped[dict[str, int]] = mapped_column(JSON)
    labels: Mapped[list[str]] = mapped_column(JSON)
    rows: Mapped[int] = mapped_column(default=0)
    size: Mapped[int] = mapped_column(BigInteger, default=0)
    fingerprints: Mapped[dict[str, str] | None] = mapped_column(JSON, default=None)
    sql: Mapped[str | None] = mapped_column(default=None)
    saved: Mapped[bool] = mapped_column(default=False)
    checks: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    taken_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    feedback_rows: Mapped[int] = mapped_column(default=0)
    sample: Mapped[dict[str, int] | None] = mapped_column(JSON, default=None)
    steps: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, default=None)
    recognisers: Mapped[list[dict[str, str]] | None] = mapped_column(JSON, default=None)
    taken_by: Mapped[str | None] = mapped_column(default=None)
    passages: Mapped[int] = mapped_column(default=0, server_default="0")
    source_columns: Mapped[dict[str, list[list[str]]] | None] = mapped_column(JSON, default=None)

    dataset: Mapped["Dataset | None"] = relationship(back_populates="versions")
    model_versions: Mapped[list["Version"]] = relationship(back_populates="dataset_version")
    base: Mapped["DatasetVersion | None"] = relationship(remote_side="DatasetVersion.id", back_populates="copies")
    copies: Mapped[list["DatasetVersion"]] = relationship(back_populates="base")


class GoldenSet(Base):
    __tablename__ = "golden_sets"
    __table_args__ = (UniqueConstraint("model_id", "number"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    number: Mapped[int]
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id"))
    rows: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)


class Version(Base):
    __tablename__ = "versions"
    __table_args__ = (UniqueConstraint("model_id", "number"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    dataset_version_id: Mapped[int | None] = mapped_column(ForeignKey("dataset_versions.id"), default=None)
    number: Mapped[int]
    kind: Mapped[str]
    status: Mapped[str]
    contract: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    contract_number: Mapped[int] = mapped_column(default=1)
    instructions: Mapped[str] = mapped_column(default="")
    shots: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    graders: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    live_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    adapter_artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id"), default=None)
    base_hash: Mapped[str | None] = mapped_column(default=None)
    recipe: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    intended_use: Mapped[str | None] = mapped_column(default=None)
    known_limits: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    duplicated_from: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    base_model: Mapped[str]
    from_version: Mapped[int | None] = mapped_column(default=None)
    device_time: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    note: Mapped[str | None] = mapped_column(default=None)
    score: Mapped[float | None] = mapped_column(default=None)
    method: Mapped[str | None] = mapped_column(default=None)
    general: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    golden_set_id: Mapped[int | None] = mapped_column(
        ForeignKey("golden_sets.id", ondelete="SET NULL", name="fk_versions_golden_set"), default=None
    )

    @property
    def trained(self) -> bool:
        return self.kind in TRAINED_KINDS

    model: Mapped[Model] = relationship(back_populates="versions")
    dataset_version: Mapped[DatasetVersion | None] = relationship(back_populates="model_versions")
    golden_set: Mapped["GoldenSet | None"] = relationship()
    exports: Mapped[list["VersionExport"]] = relationship(
        back_populates="version", cascade="all, delete-orphan", passive_deletes=True
    )


class VersionExport(Base):
    __tablename__ = "version_exports"
    __table_args__ = (
        UniqueConstraint("version_id", "format", "base_hash"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"))
    format: Mapped[str]
    base_hash: Mapped[str] = mapped_column(default="")
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), default=None)
    artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id"), default=None)
    files: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    requested_by: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)

    version: Mapped[Version] = relationship(back_populates="exports")
    job: Mapped["Job | None"] = relationship()


class Worker(Base):
    __tablename__ = "workers"

    id: Mapped[str] = mapped_column(primary_key=True)
    host: Mapped[str]
    kinds: Mapped[list[str]] = mapped_column(JSON)
    gpus: Mapped[int] = mapped_column(default=0)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    seen_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    pool: Mapped[str] = mapped_column(default="local", server_default="local")
    serves: Mapped[bool] = mapped_column(default=True, server_default=true())
    zone: Mapped[str | None] = mapped_column(default=None)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_claim", "status", "priority", "id"),
        Index("ix_jobs_kind", "kind", "id"),
        Index("ix_jobs_model", "model_id", "id"),
        Index(
            "uq_jobs_active_key",
            "idempotency_key",
            unique=True,
            sqlite_where=ACTIVE_JOB,
            postgresql_where=ACTIVE_JOB,
        ),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]
    model_id: Mapped[int | None] = mapped_column(ForeignKey("models.id", ondelete="SET NULL"), default=None)
    version_id: Mapped[int | None] = mapped_column(ForeignKey("versions.id", ondelete="SET NULL"), default=None)
    base_model_id: Mapped[str | None] = mapped_column(ForeignKey("base_models.id", ondelete="SET NULL"), default=None)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    needs_gpu: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(default=JobStatus.QUEUED)
    priority: Mapped[int] = mapped_column(default=0)
    attempt: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int] = mapped_column(default=3)
    run_after: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    lease_owner: Mapped[str | None] = mapped_column(default=None)
    lease_token: Mapped[str | None] = mapped_column(default=None)
    lease_expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    idempotency_key: Mapped[str | None] = mapped_column(default=None)
    retry_of: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"), default=None)
    progress: Mapped[float] = mapped_column(default=0.0)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    outputs: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(default=None)
    error_code: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    model_slug: Mapped[str | None] = mapped_column(default=None)
    model_name: Mapped[str | None] = mapped_column(default=None)
    version_number: Mapped[int | None] = mapped_column(default=None)
    base_model_key: Mapped[str | None] = mapped_column(default=None)
    delete_requested: Mapped[bool] = mapped_column(default=False, server_default=false())
    pool: Mapped[str | None] = mapped_column(default=None)
    gpu: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    trace_id: Mapped[str | None] = mapped_column(default=None)
    pause_requested: Mapped[bool] = mapped_column(default=False, server_default=false())
    pinned_node: Mapped[str | None] = mapped_column(default=None)
    started_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_jobs_started_by_id"), default=None
    )
    pinned_until: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)

    model: Mapped[Model | None] = relationship(back_populates="jobs")
    version: Mapped[Version | None] = relationship()
    base_model: Mapped["BaseModel | None"] = relationship(viewonly=True)
    attempts: Mapped[list["JobAttempt"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", order_by="JobAttempt.number"
    )

    @property
    def owner_deleted(self) -> bool:
        if self.model_slug is not None:
            return self.model_id is None
        return self.base_model_key is not None and self.base_model_id is None

    @property
    def version_deleted(self) -> bool:
        return self.version_number is not None and self.version_id is None


class JobAttempt(Base):
    __tablename__ = "job_attempts"
    __table_args__ = (UniqueConstraint("job_id", "number"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    number: Mapped[int]
    worker: Mapped[str]
    outcome: Mapped[str] = mapped_column(default=AttemptOutcome.RUNNING)
    error: Mapped[str | None] = mapped_column(default=None)
    retryable: Mapped[bool | None] = mapped_column(default=None)
    log_artifact_id: Mapped[str | None] = mapped_column(ForeignKey("artifacts.id"), default=None)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    node_id: Mapped[str | None] = mapped_column(default=None)

    job: Mapped[Job] = relationship(back_populates="attempts")


class JobEvent(Base):
    __tablename__ = "job_events"
    __table_args__ = (
        Index("ix_job_events_job", "job_id", "id"),
        Index("ix_job_events_name", "job_id", "name", "id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    attempt: Mapped[int]
    kind: Mapped[str]
    message: Mapped[str] = mapped_column(default="")
    data: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    level: Mapped[str] = mapped_column(default="info", server_default="info")
    name: Mapped[str | None] = mapped_column(default=None)


class ApiKey(Base):
    __tablename__ = "api_keys"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    prefix: Mapped[str]
    digest: Mapped[str] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    last_used_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    created_by: Mapped[str | None] = mapped_column(default=None)
    all_models: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", name="fk_api_keys_created_by_id"), default=None
    )
    role: Mapped[str | None] = mapped_column(default=None)
    all_documents: Mapped[bool] = mapped_column(default=False, server_default=false())
    access_groups: Mapped[list[str] | None] = mapped_column(JSON, default=None)

    scopes: Mapped[list["KeyScope"]] = relationship(
        back_populates="key", cascade="all, delete-orphan", order_by="KeyScope.id"
    )


def one_scope_per(column: str) -> Index:
    present = text(f"{column} IS NOT NULL")
    return Index(
        f"uq_api_key_scopes_{column}", "key_id", column, unique=True, sqlite_where=present, postgresql_where=present
    )


class KeyScope(Base):
    __tablename__ = "api_key_scopes"
    __table_args__ = (
        UniqueConstraint("key_id", "model_id", "base_model_id"),
        one_scope_per("model_id"),
        one_scope_per("base_model_id"),
        one_scope_per("upstream_route_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    key_id: Mapped[int] = mapped_column(ForeignKey("api_keys.id", ondelete="CASCADE"))
    model_id: Mapped[int | None] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"), default=None)
    base_model_id: Mapped[str | None] = mapped_column(ForeignKey("base_models.id", ondelete="CASCADE"), default=None)
    upstream_route_id: Mapped[int | None] = mapped_column(
        ForeignKey("upstream_routes.id", ondelete="CASCADE", name="fk_api_key_scopes_upstream_route"), default=None
    )

    key: Mapped[ApiKey] = relationship(back_populates="scopes")
    model: Mapped[Model | None] = relationship(back_populates="key_scopes")
    upstream_route: Mapped["UpstreamRoute | None"] = relationship()


class RequestLog(Base):
    __tablename__ = "request_logs"
    __table_args__ = (
        Index("ix_request_logs_model", "model_id", "id"),
        Index("ix_request_logs_response", "response_id"),
        Index("ix_request_logs_at", "at"),
        Index("ix_request_logs_key", "key_id", "id"),
        Index("ix_request_logs_slug", "model_slug", "id"),
        Index("ix_request_logs_latency", "latency_ms", "id"),
        Index("ix_request_logs_status", "status", "id"),
        Index("ix_request_logs_trace", "trace_id"),
        Index("ix_request_logs_route", "upstream_route_id", "id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime)
    key_id: Mapped[int | None] = mapped_column(ForeignKey("api_keys.id", ondelete="SET NULL"), default=None)
    model_id: Mapped[int | None] = mapped_column(ForeignKey("models.id", ondelete="SET NULL"), default=None)
    model: Mapped[str]
    version: Mapped[int | None] = mapped_column(default=None)
    contract: Mapped[int | None] = mapped_column(default=None)
    status: Mapped[int]
    latency_ms: Mapped[float]
    prompt_tokens: Mapped[int] = mapped_column(default=0)
    completion_tokens: Mapped[int] = mapped_column(default=0)
    response_id: Mapped[str | None] = mapped_column(default=None)
    input: Mapped[str | None] = mapped_column(default=None)
    output: Mapped[str | None] = mapped_column(default=None)
    finish_reason: Mapped[str | None] = mapped_column(default=None)
    safety: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    model_slug: Mapped[str | None] = mapped_column(default=None)
    model_name: Mapped[str | None] = mapped_column(default=None)
    kind: Mapped[str] = mapped_column(default="chat", server_default="chat")
    trace_id: Mapped[str | None] = mapped_column(default=None)
    upstream_route_id: Mapped[int | None] = mapped_column(
        ForeignKey("upstream_routes.id", ondelete="SET NULL", name="fk_request_logs_upstream_route"), default=None
    )


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (
        Index("ix_feedback_queue", "priority", "id"),
        Index("ix_feedback_input", "model_id", "input_key"),
        Index("ix_feedback_response", "response_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    version: Mapped[int | None] = mapped_column(default=None)
    response_id: Mapped[str | None] = mapped_column(default=None)
    origin: Mapped[str]
    key_id: Mapped[int | None] = mapped_column(ForeignKey("api_keys.id", ondelete="SET NULL"), default=None)
    rating: Mapped[str]
    input: Mapped[str]
    input_key: Mapped[str]
    output: Mapped[str | None] = mapped_column(default=None)
    correction: Mapped[str | None] = mapped_column(default=None)
    comment: Mapped[str | None] = mapped_column(default=None)
    status: Mapped[str] = mapped_column(default=FeedbackStatus.PENDING)
    label: Mapped[str | None] = mapped_column(default=None)
    priority: Mapped[int] = mapped_column(default=1)
    assignee: Mapped[str | None] = mapped_column(default=None)
    reviewed_by: Mapped[str | None] = mapped_column(default=None)
    reviewed_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    messages: Mapped[list[dict[str, str]] | None] = mapped_column(JSON, default=None)
    split: Mapped[str | None] = mapped_column(default=None)
    sent_by: Mapped[str | None] = mapped_column(default=None)
    agreement: Mapped[float | None] = mapped_column(default=None)

    model: Mapped[Model] = relationship()


class JudgeScore(Base):
    __tablename__ = "judge_scores"

    key: Mapped[str] = mapped_column(primary_key=True)
    score: Mapped[float]
    judge: Mapped[str]
    judge_version: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    reason: Mapped[str | None] = mapped_column(default=None)


class FailureMode(Base):
    __tablename__ = "failure_modes"
    __table_args__ = (Index("ix_failure_modes_model", "model_id"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    name: Mapped[str]
    named_by: Mapped[str] = mapped_column(default="words")
    terms: Mapped[list[str]] = mapped_column(JSON, default=list)
    size: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)


class LiveScore(Base):
    __tablename__ = "live_scores"
    __table_args__ = (
        Index("ix_live_scores_model", "model_id", "at"),
        Index("ix_live_scores_state", "model_id", "state"),
        Index("ix_live_scores_mode", "failure_mode_id"),
    )

    request_log_id: Mapped[int] = mapped_column(ForeignKey("request_logs.id", ondelete="CASCADE"), primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    version: Mapped[int | None] = mapped_column(default=None)
    at: Mapped[datetime] = mapped_column(UtcDateTime)
    state: Mapped[str] = mapped_column(default="pending")
    metric: Mapped[str | None] = mapped_column(default=None)
    score: Mapped[float | None] = mapped_column(default=None)
    scores: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    reason: Mapped[str | None] = mapped_column(default=None)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), default=None)
    failure_mode_id: Mapped[int | None] = mapped_column(
        ForeignKey("failure_modes.id", ondelete="SET NULL"), default=None
    )
    sampled_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    scored_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)


class CatalogModel(Base):
    __tablename__ = "catalog_models"

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    description: Mapped[str]
    provider: Mapped[str]
    repo: Mapped[str]
    capabilities: Mapped[list[str]] = mapped_column(JSON, default=list)
    license: Mapped[str]
    license_name: Mapped[str]
    license_summary: Mapped[str]
    license_url: Mapped[str]
    gated: Mapped[bool] = mapped_column(default=False)
    recommended: Mapped[bool] = mapped_column(default=False)
    recommendation: Mapped[str | None] = mapped_column(default=None)
    template_kwargs: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    stop_tokens: Mapped[list[str]] = mapped_column(JSON, default=list)
    popularity: Mapped[int] = mapped_column(default=0)
    context_tokens: Mapped[int | None] = mapped_column(default=None)
    released: Mapped[str | None] = mapped_column(default=None)
    position: Mapped[int] = mapped_column(default=0)
    synced_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    family: Mapped[str] = mapped_column(default="")
    generation: Mapped[str] = mapped_column(default="")
    architecture: Mapped[str] = mapped_column(default="")
    tier: Mapped[str] = mapped_column(default="S")
    params_b: Mapped[float] = mapped_column(default=0.0)
    moe: Mapped[bool] = mapped_column(default=False)
    shape: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    superseded_by: Mapped[str | None] = mapped_column(default=None)
    origin: Mapped[str] = mapped_column(default="catalogue")

    variants: Mapped[list["CatalogVariant"]] = relationship(
        back_populates="model", cascade="all, delete-orphan", order_by="CatalogVariant.position"
    )


class CatalogVariant(Base):
    __tablename__ = "catalog_variants"

    id: Mapped[str] = mapped_column(primary_key=True)
    catalog_id: Mapped[str] = mapped_column(ForeignKey("catalog_models.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(default=0)
    label: Mapped[str]
    format: Mapped[str]
    precision: Mapped[str]
    repo: Mapped[str]
    revision: Mapped[str]
    files: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    weights_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    runtimes: Mapped[list[str]] = mapped_column(JSON, default=list)
    requires: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    latest_revision: Mapped[str | None] = mapped_column(default=None)

    model: Mapped[CatalogModel] = relationship(back_populates="variants")


class BaseModel(Base):
    __tablename__ = "base_models"

    id: Mapped[str] = mapped_column(primary_key=True)
    source: Mapped[str]
    catalog_id: Mapped[str | None] = mapped_column(ForeignKey("catalog_models.id", ondelete="SET NULL"), default=None)
    variant_id: Mapped[str | None] = mapped_column(ForeignKey("catalog_variants.id", ondelete="SET NULL"), default=None)
    name: Mapped[str]
    description: Mapped[str] = mapped_column(default="")
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    repo: Mapped[str | None] = mapped_column(default=None)
    revision: Mapped[str | None] = mapped_column(default=None)
    source_path: Mapped[str | None] = mapped_column(default=None)
    connection_id: Mapped[int | None] = mapped_column(ForeignKey("connections.id", ondelete="SET NULL"), default=None)
    files: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str]
    error: Mapped[str | None] = mapped_column(default=None)
    template_kwargs: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    stop_tokens: Mapped[list[str]] = mapped_column(JSON, default=list)
    license: Mapped[str | None] = mapped_column(default=None)
    license_ack_by: Mapped[str | None] = mapped_column(default=None)
    license_ack_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    verified: Mapped[bool] = mapped_column(default=False)
    path: Mapped[str | None] = mapped_column(default=None)
    store: Mapped[str] = mapped_column(default="folder")
    health: Mapped[str | None] = mapped_column(default=None)
    health_detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    verified_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    last_used_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=now)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)

    variant: Mapped[CatalogVariant | None] = relationship()
    teardown: Mapped["Teardown | None"] = relationship(viewonly=True)
    deployment: Mapped["Deployment | None"] = relationship(
        back_populates="base_model", cascade="all, delete-orphan", lazy="selectin"
    )


ONE_OWNER = "(model_id IS NULL) <> (base_model_id IS NULL)"


class Deployment(Base):
    __tablename__ = "deployments"
    __table_args__ = (CheckConstraint(ONE_OWNER, name="ck_deployments_one_owner"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int | None] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"), unique=True, default=None)
    base_model_id: Mapped[str | None] = mapped_column(
        ForeignKey("base_models.id", ondelete="CASCADE"), unique=True, default=None
    )
    base: Mapped[str | None] = mapped_column(default=None)
    pool: Mapped[str]
    replicas: Mapped[int] = mapped_column(default=1)
    moving_from: Mapped[str | None] = mapped_column(default=None)
    moving_since: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    move_failure: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    gpu_class: Mapped[str] = mapped_column(default="always_on", server_default="always_on")
    memory_gb: Mapped[float | None] = mapped_column(default=None)
    longest_request: Mapped[int | None] = mapped_column(default=None)
    last_request_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    unloaded_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    unload_reason: Mapped[str | None] = mapped_column(default=None)
    load_asked_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)

    model: Mapped[Model | None] = relationship(back_populates="deployment")
    base_model: Mapped[BaseModel | None] = relationship(back_populates="deployment")


class DeploymentLoad(Base):
    __tablename__ = "deployment_loads"
    __table_args__ = (Index("ix_deployment_loads_model", "model", "id"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int | None] = mapped_column(ForeignKey("models.id", ondelete="SET NULL"), default=None)
    base_model_id: Mapped[str | None] = mapped_column(ForeignKey("base_models.id", ondelete="SET NULL"), default=None)
    model: Mapped[str]
    engine_key: Mapped[str]
    pool: Mapped[str]
    asked_at: Mapped[datetime] = mapped_column(UtcDateTime)
    ready_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    seconds: Mapped[float | None] = mapped_column(default=None)
    outcome: Mapped[str]
    reason: Mapped[str | None] = mapped_column(default=None)


class ReservedName(Base):
    __tablename__ = "reserved_names"

    name: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    model_name: Mapped[str]
    deleted_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    deleted_by: Mapped[str]


class Setting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_at", "at"),
        Index("ix_audit_events_action", "action"),
        Index("ix_audit_events_actor", "actor"),
        Index("ix_audit_events_seq", "seq", unique=True),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    actor: Mapped[str]
    action: Mapped[str]
    target: Mapped[str]
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    ip: Mapped[str | None] = mapped_column(default=peer_address)
    seq: Mapped[int | None] = mapped_column(BigInteger, default=None)
    prev_hash: Mapped[str | None] = mapped_column(default=None)
    hash: Mapped[str | None] = mapped_column(default=None)
    actor_id: Mapped[int | None]


@event.listens_for(AuditEvent, "before_insert")
def stamp_and_redact(_mapper: Any, _connection: Any, target: AuditEvent) -> None:
    signed_in = SIGNED_IN.get()
    detail = redact(dict(target.detail or {}))
    if signed_in is not None and target.actor == signed_in[0]:
        detail.setdefault("sign_in", signed_in[1])
        if target.actor_id is None:
            target.actor_id = signed_in[2]
        for name, value in (KEY_IN_USE.get() or {}).items():
            detail.setdefault(name, value)
    target.detail = detail


class AuditChain(Base):
    __tablename__ = "audit_chain"

    id: Mapped[int] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger)
    hash: Mapped[str]
    forwarded_seq: Mapped[int] = mapped_column(BigInteger, default=0)
    forwarded_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    forward_error: Mapped[str | None] = mapped_column(default=None)
    verified_seq: Mapped[int | None] = mapped_column(BigInteger, default=None)
    verified_hash: Mapped[str | None] = mapped_column(default=None)
    verified_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    full_checked_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)


class AuditChainBreak(Base):
    __tablename__ = "audit_chain_breaks"
    __table_args__ = (
        UniqueConstraint("seq", "reason", "fingerprint", name="uq_audit_chain_breaks_found"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger)
    event_id: Mapped[int | None] = mapped_column(default=None)
    reason: Mapped[str]
    found_by: Mapped[str]
    found_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    acknowledged_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    acknowledged_by: Mapped[str | None] = mapped_column(default=None)
    note: Mapped[str | None] = mapped_column(default=None)
    fingerprint: Mapped[str] = mapped_column(default="", server_default=text("''"))


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("source", "subject", name="uq_users_source_subject"),
        Index("ix_users_email", "email"),
        Index("ix_users_reset_hash", "reset_hash", unique=True),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str | None] = mapped_column(default=None)
    name: Mapped[str]
    source: Mapped[str]
    subject: Mapped[str]
    role: Mapped[str | None] = mapped_column(default=None)
    groups: Mapped[list[str]] = mapped_column(JSON, default=list)
    disabled: Mapped[bool] = mapped_column(default=False)
    password_hash: Mapped[str | None] = mapped_column(default=None)
    reset_hash: Mapped[str | None] = mapped_column(default=None)
    reset_expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    last_sign_in_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    access_groups: Mapped[list[str] | None] = mapped_column(JSON, default=None)

    sessions: Mapped[list["LoginSession"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class PlaygroundPreset(Base):
    __tablename__ = "playground_presets"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_playground_presets_user_name"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str]
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_default: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)


class PlaygroundSession(Base):
    __tablename__ = "playground_sessions"
    __table_args__ = (
        Index("ix_playground_sessions_user", "user_id", "updated_at"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    model: Mapped[str]
    version: Mapped[int | None] = mapped_column(default=None)
    title: Mapped[str] = mapped_column(default="")
    content: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)


class SignInAttempt(Base):
    __tablename__ = "sign_in_attempts"
    __table_args__ = (
        Index("ix_sign_in_attempts_address", "address", "at"),
        Index("ix_sign_in_attempts_email", "email", "at"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    address: Mapped[str]
    email: Mapped[str]
    failed: Mapped[bool]
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)


class LoginSession(Base):
    __tablename__ = "sessions"
    __table_args__ = (Index("ix_sessions_user", "user_id"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    last_seen_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    ip: Mapped[str | None] = mapped_column(default=None)
    user_agent: Mapped[str | None] = mapped_column(default=None)

    user: Mapped[User] = relationship(back_populates="sessions")


class Node(Base):
    __tablename__ = "nodes"

    id: Mapped[str] = mapped_column(primary_key=True)
    pool: Mapped[str] = mapped_column(index=True)
    host: Mapped[str]
    roles: Mapped[list[str]] = mapped_column(JSON, default=list)
    hardware: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    seen_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    state: Mapped[str] = mapped_column(default="active", server_default="active")
    address: Mapped[str | None] = mapped_column(default=None)


class PoolSetting(Base):
    __tablename__ = "pool_settings"

    pool: Mapped[str] = mapped_column(primary_key=True)
    workloads: Mapped[list[str]] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_by: Mapped[str]
    description: Mapped[str | None] = mapped_column(default=None)


class EngineReplica(Base):
    __tablename__ = "engine_replicas"

    id: Mapped[str] = mapped_column(primary_key=True)
    node_id: Mapped[str]
    pool: Mapped[str]
    base_model: Mapped[str] = mapped_column(index=True)
    engine: Mapped[str]
    url: Mapped[str]
    state: Mapped[str]
    managed: Mapped[bool] = mapped_column(default=False)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    seen_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    reason: Mapped[str | None] = mapped_column(default=None)
    error: Mapped[str | None] = mapped_column(default=None)
    exit_code: Mapped[int | None] = mapped_column(default=None)
    tail: Mapped[list[str] | None] = mapped_column(JSON, default=None)
    log_artifact_id: Mapped[str | None] = mapped_column(default=None)
    failed_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    restart_requested: Mapped[bool] = mapped_column(default=False, server_default=false())
    in_flight: Mapped[int] = mapped_column(default=0, server_default="0")


class EngineGrant(Base):
    __tablename__ = "engine_grants"

    node_id: Mapped[str] = mapped_column(primary_key=True)
    slot: Mapped[str] = mapped_column(primary_key=True)
    worker: Mapped[str]
    grant: Mapped[dict[str, Any]] = mapped_column(JSON)
    reported: Mapped[bool] = mapped_column(default=False)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)


class Gateway(Base):
    __tablename__ = "gateways"

    id: Mapped[str] = mapped_column(primary_key=True)
    host: Mapped[str]
    kind: Mapped[str]
    version: Mapped[str]
    routes: Mapped[list[str]] = mapped_column(JSON, default=list)
    bases: Mapped[list[str]] = mapped_column(JSON, default=list)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    seen_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    address: Mapped[str | None] = mapped_column(default=None)
    zone: Mapped[str | None] = mapped_column(default=None)


class Teardown(Base):
    __tablename__ = "teardowns"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]
    model_id: Mapped[int | None] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"), unique=True, default=None)
    base_model_id: Mapped[str | None] = mapped_column(
        ForeignKey("base_models.id", ondelete="CASCADE"), unique=True, default=None
    )
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("teardowns.id", ondelete="SET NULL"), default=None)
    name: Mapped[str]
    status: Mapped[str] = mapped_column(default=TeardownStatus.RUNNING)
    step: Mapped[str] = mapped_column(default=TeardownStep.STOPPING)
    actor: Mapped[str]
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(default=None)
    attempt: Mapped[int] = mapped_column(default=1)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)

    model: Mapped[Model | None] = relationship(viewonly=True)
    base_model: Mapped[BaseModel | None] = relationship(viewonly=True)


LIVE_TOKEN = text("revoked_at IS NULL")


class JoinToken(Base):
    __tablename__ = "join_tokens"
    __table_args__ = (
        Index("ix_join_tokens_pool", "pool"),
        Index("uq_join_tokens_live_pool", "pool", unique=True, sqlite_where=LIVE_TOKEN, postgresql_where=LIVE_TOKEN),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    pool: Mapped[str]
    prefix: Mapped[str]
    digest: Mapped[str] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    created_by: Mapped[str]
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    last_used_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    last_host: Mapped[str | None] = mapped_column(default=None)


class JoinRequest(Base):
    __tablename__ = "join_requests"
    __table_args__ = (Index("ix_join_requests_state", "state"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str]
    digest: Mapped[str] = mapped_column(unique=True)
    host: Mapped[str]
    hardware: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    asked_pool: Mapped[str | None] = mapped_column(default=None)
    address: Mapped[str | None] = mapped_column(default=None)
    state: Mapped[str] = mapped_column(default="pending")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    pool: Mapped[str | None] = mapped_column(default=None)
    credential_digest: Mapped[str | None] = mapped_column(unique=True, default=None)
    collected_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    last_used_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)


class EngineCertificate(Base):
    __tablename__ = "engine_certificates"
    __table_args__ = (
        Index("ix_engine_certificates_name", "name"),
        Index("ix_engine_certificates_machine", "pool", "host"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    serial: Mapped[str] = mapped_column(unique=True)
    fingerprint: Mapped[str]
    pool: Mapped[str]
    host: Mapped[str]
    name: Mapped[str]
    engine_id: Mapped[str]
    source: Mapped[str]
    issued_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    revoked_reason: Mapped[str | None] = mapped_column(default=None)


class ReferenceModel(Base):
    __tablename__ = "reference_models"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    provider: Mapped[str]
    base_url: Mapped[str]
    model: Mapped[str]
    input_price: Mapped[float] = mapped_column(default=0.0)
    output_price: Mapped[float] = mapped_column(default=0.0)
    secret: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    region: Mapped[str | None] = mapped_column(default=None)
    auth: Mapped[str] = mapped_column(default="api_key", server_default="api_key")
    inside_network: Mapped[bool] = mapped_column(default=False, server_default=false())


class ReferenceRun(Base):
    __tablename__ = "reference_runs"
    __table_args__ = (Index("ix_reference_runs_model", "model_id", "id"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    reference_model_id: Mapped[int | None] = mapped_column(
        ForeignKey("reference_models.id", ondelete="SET NULL"), default=None
    )
    dataset_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="SET NULL"), default=None
    )
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), default=None)
    baseline: Mapped[int]
    name: Mapped[str]
    provider: Mapped[str]
    provider_model: Mapped[str]
    base_url: Mapped[str]
    input_price: Mapped[float]
    output_price: Mapped[float]
    currency: Mapped[str]
    contract: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    instructions: Mapped[str] = mapped_column(default="")
    graders: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    rows: Mapped[int] = mapped_column(default=0)
    status: Mapped[str]
    error: Mapped[str | None] = mapped_column(default=None)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    answers: Mapped[dict[str, list[str]] | None] = mapped_column(JSON, default=None)
    requested_by: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    inside_network: Mapped[bool] = mapped_column(default=False, server_default=false())
    golden_set_id: Mapped[int | None] = mapped_column(
        ForeignKey("golden_sets.id", ondelete="SET NULL", name="fk_reference_runs_golden_set"), default=None
    )

    model: Mapped[Model] = relationship()
    dataset_version: Mapped[DatasetVersion | None] = relationship()
    golden_set: Mapped[GoldenSet | None] = relationship()
    job: Mapped[Job | None] = relationship()


class Rebase(Base):
    __tablename__ = "rebases"
    __table_args__ = (Index("ix_rebases_base", "base_model", "id"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(primary_key=True)
    base_model: Mapped[str]
    base_name: Mapped[str]
    created_by: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)

    models: Mapped[list["RebaseModel"]] = relationship(
        back_populates="rebase", cascade="all, delete-orphan", order_by="RebaseModel.id"
    )


class RebaseModel(Base):
    __tablename__ = "rebase_models"
    __table_args__ = (
        Index("ix_rebase_models_rebase", "rebase_id"),
        Index("ix_rebase_models_model", "model_id"),
        Index("ix_rebase_models_version", "version_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rebase_id: Mapped[int] = mapped_column(ForeignKey("rebases.id", ondelete="CASCADE"))
    model_id: Mapped[int | None] = mapped_column(ForeignKey("models.id", ondelete="SET NULL"), default=None)
    model_slug: Mapped[str]
    model_name: Mapped[str]
    from_base: Mapped[str]
    source_number: Mapped[int | None] = mapped_column(default=None)
    version_id: Mapped[int | None] = mapped_column(ForeignKey("versions.id", ondelete="SET NULL"), default=None)
    version_number: Mapped[int | None] = mapped_column(default=None)
    skipped: Mapped[str | None] = mapped_column(default=None)
    promoted_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    promoted_by: Mapped[str | None] = mapped_column(default=None)

    rebase: Mapped[Rebase] = relationship(back_populates="models")
    model: Mapped[Model | None] = relationship(viewonly=True)
    version: Mapped[Version | None] = relationship(viewonly=True)


class UpstreamRoute(Base):
    __tablename__ = "upstream_routes"
    __table_args__ = ({"sqlite_autoincrement": True},)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    reference_model_id: Mapped[int | None] = mapped_column(
        ForeignKey("reference_models.id", ondelete="SET NULL"), default=None
    )
    request_bodies: Mapped[bool] = mapped_column(default=False)
    created_by: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)

    reference_model: Mapped[ReferenceModel | None] = relationship()


class LabellingRun(Base):
    __tablename__ = "labelling_runs"
    __table_args__ = (Index("ix_labelling_runs_model", "model_id", "id"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    reference_model_id: Mapped[int | None] = mapped_column(
        ForeignKey("reference_models.id", ondelete="SET NULL"), default=None
    )
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), default=None)
    name: Mapped[str]
    provider: Mapped[str]
    provider_model: Mapped[str]
    base_url: Mapped[str]
    input_price: Mapped[float]
    output_price: Mapped[float]
    currency: Mapped[str]
    dataset: Mapped[str]
    rows: Mapped[int] = mapped_column(default=0)
    samples: Mapped[int] = mapped_column(default=1)
    estimate: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str]
    error: Mapped[str | None] = mapped_column(default=None)
    usage: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    outcome: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    requested_by: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    inside_network: Mapped[bool] = mapped_column(default=False, server_default=false())

    model: Mapped[Model] = relationship()
    job: Mapped[Job | None] = relationship()


class Retrieval(StrEnum):
    OFF = "off"
    ON = "on"
    REQUIRED = "required"


class ModelIndex(Base):
    __tablename__ = "model_indexes"

    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"), primary_key=True)
    retrieval: Mapped[str] = mapped_column(default=Retrieval.ON)
    embedder: Mapped[str]
    top_k: Mapped[int] = mapped_column(default=5)
    context_tokens: Mapped[int] = mapped_column(default=2000)
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    generation: Mapped[int] = mapped_column(default=0)
    documents: Mapped[int] = mapped_column(default=0)
    chunks: Mapped[int] = mapped_column(default=0)
    synced_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    sync_error: Mapped[str | None] = mapped_column(default=None)
    problems: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    waiting: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    embedded_with: Mapped[str | None] = mapped_column(default=None)

    model: Mapped[Model] = relationship(viewonly=True)


class IndexDocument(Base):
    __tablename__ = "index_documents"
    __table_args__ = (
        UniqueConstraint("model_id", "source", "key", name="uq_index_documents_key"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    source: Mapped[str]
    key: Mapped[str]
    title: Mapped[str]
    location: Mapped[str]
    access_groups: Mapped[list[str]] = mapped_column(JSON, default=list)
    content_hash: Mapped[str]
    stamp: Mapped[str | None] = mapped_column(default=None)
    chunks: Mapped[int] = mapped_column(default=0)
    characters: Mapped[int] = mapped_column(BigInteger, default=0)
    synced_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    pages: Mapped[int | None] = mapped_column(default=None)


class IndexFormerGroups(Base):
    __tablename__ = "index_former_groups"
    __table_args__ = (Index("ix_index_former_groups_model", "model_id"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    access_groups: Mapped[list[str]] = mapped_column(JSON, default=list)
    left_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)


class IndexChunk(Base):
    __tablename__ = "index_chunks"
    __table_args__ = (
        Index("ix_index_chunks_model", "model_id"),
        Index("ix_index_chunks_document", "document_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    document_id: Mapped[int] = mapped_column(ForeignKey("index_documents.id", ondelete="CASCADE"))
    position: Mapped[int]
    start: Mapped[int] = mapped_column(default=0)
    text: Mapped[str]
    vector: Mapped[bytes] = mapped_column(LargeBinary)
    page: Mapped[int | None] = mapped_column(default=None)


ONE_RECIPIENT = "(person_id IS NULL) <> (role IS NULL)"
OPEN_NOTIFICATION = text("resolved_at IS NULL")


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(ONE_RECIPIENT, name="ck_notifications_one_recipient"),
        Index(
            "uq_notifications_open_key",
            "key",
            unique=True,
            sqlite_where=OPEN_NOTIFICATION,
            postgresql_where=OPEN_NOTIFICATION,
        ),
        Index("ix_notifications_raised", "raised_at"),
        Index("ix_notifications_person", "person_id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str]
    kind: Mapped[str]
    category: Mapped[str]
    needs_action: Mapped[bool] = mapped_column(default=False)
    tone: Mapped[str]
    text: Mapped[str]
    href: Mapped[str]
    action: Mapped[str]
    person_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE", name="fk_notifications_person_id"), default=None
    )
    role: Mapped[str | None] = mapped_column(default=None)
    raised_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    resolved_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)
    repeats: Mapped[int] = mapped_column(default=0)


class NotificationRead(Base):
    __tablename__ = "notification_reads"

    notification_id: Mapped[int] = mapped_column(
        ForeignKey("notifications.id", ondelete="CASCADE", name="fk_notification_reads_notification_id"),
        primary_key=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE", name="fk_notification_reads_user_id"), primary_key=True
    )
    read_at: Mapped[datetime] = mapped_column(UtcDateTime, default=now)
    cleared_at: Mapped[datetime | None] = mapped_column(UtcDateTime, default=None)


class NotificationMute(Base):
    __tablename__ = "notification_mutes"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE", name="fk_notification_mutes_user_id"), primary_key=True
    )
    category: Mapped[str] = mapped_column(primary_key=True)


@event.listens_for(Version, "before_insert")
@event.listens_for(Version, "before_update")
def keep_score(_mapper: Any, _connection: Any, target: Version) -> None:
    from minibrain.tasks.service import held_out_score

    target.score = held_out_score(target)

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.data.golden import scorable_rows
from minibrain.jobs.device_time import closed_seconds, with_earlier
from minibrain.jobs.queue import add_state, enqueue
from minibrain.jobs.side import LIVE, NAMING
from minibrain.jobs.specs import eval_params, judge_params
from minibrain.labelling import runs as labelling
from minibrain.models.catalog import apply_sync
from minibrain.models.copies import FOLDER
from minibrain.models.health import apply_check, apply_repair, set_health
from minibrain.models.registry import apply_catalogue
from minibrain.notifications.store import insert_for
from minibrain.references import runs as references
from minibrain.registry.files import MissingArtifactError, store_for
from minibrain.registry.models import (
    BaseModel,
    BaseModelStatus,
    CatalogModel,
    CatalogVariant,
    GoldenSet,
    Job,
    JobKind,
    JobStatus,
    JudgeScore,
    Version,
    VersionKind,
    VersionStatus,
    now,
)
from minibrain.retrieval.scoring import index_ready, score_waiting_for_index, sync_failed, syncs_after_download
from minibrain.settings import Settings
from minibrain.sql.scoring import eval_job_of, queue_sql
from minibrain.tasks.exports import exported, retried
from minibrain.tasks.general_jobs import apply_general, queue_general
from minibrain.tasks.judge import REASON_CHARACTERS, judge_of, pending_items
from minibrain.tasks.live_scoring import apply_live_judge, apply_names, live_judge_failed, naming_failed
from minibrain.tasks.rescore import GOLDEN_SET, RESCORE
from minibrain.tasks.service import graded, graders_of, judge_keys, judge_scores, scored_examples

TRANSFERS = (JobKind.DOWNLOAD, JobKind.IMPORT)
SCORES_PER_INSERT = 500


def earlier_seconds(job: Job) -> float:
    return closed_seconds(
        (attempt.started_at, attempt.finished_at) for attempt in job.attempts if attempt.number != job.attempt
    )


class DomainEffects:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def on_success(self, session: Session, job: Job) -> None:
        if job.kind == JobKind.TRAIN:
            self.trained(session, job)
        elif job.kind == JobKind.EVAL:
            self.evaluated(session, job)
        elif job.kind == JobKind.JUDGE:
            self.judge_done(session, job)
        elif job.kind == JobKind.SQL:
            self.sql_ran(session, job)
        elif job.kind == JobKind.GENERAL:
            apply_general(session, job)
        elif job.kind in TRANSFERS:
            self.transferred(session, job)
        elif job.kind == JobKind.CATALOG_SYNC:
            apply_sync(session, job.result or {})
        elif job.kind == JobKind.VERIFY:
            self.verified(session, job)
        elif job.kind == JobKind.REPAIR:
            self.repaired(session, job)
        elif job.kind == JobKind.EXPORT:
            exported(session, store_for(self.settings), job)
        elif job.kind == JobKind.REFERENCE:
            references.scored(session, self.settings, job)
        elif job.kind == JobKind.LABEL:
            labelling.labelled(session, job)
        elif job.kind == JobKind.INDEX_SYNC:
            self.synced(session, job)

    def synced(self, session: Session, job: Job) -> None:
        for version in score_waiting_for_index(session, job.model_id):
            version.status = VersionStatus.EVALUATING
            session.flush()
            params = eval_params(session, self.settings, version)
            enqueue(session, JobKind.EVAL, params, version.model_id, version.id, f"eval:{version.id}")

    def on_failure(self, session: Session, job: Job) -> None:
        if references.RUN in job.params:
            references.failed(session, job)
        if labelling.RUN in job.params:
            labelling.failed(session, job)
        if job.kind == JobKind.INDEX_SYNC:
            sync_failed(session, job)
        version = job.version if job.version is not None and job.version.status != VersionStatus.DELETING else None
        if version is not None and job.kind in (JobKind.TRAIN, JobKind.EVAL) and RESCORE not in job.params:
            cancelled = job.status == JobStatus.CANCELLED
            version.status = VersionStatus.CANCELLED if cancelled else VersionStatus.FAILED
        if version is not None and job.kind in (JobKind.JUDGE, JobKind.SQL):
            version.status = VersionStatus.READY
        if job.kind == JobKind.JUDGE and job.params.get(LIVE):
            live_judge_failed(session, job)
        if job.kind == JobKind.JUDGE and job.params.get(NAMING):
            naming_failed(session, job)
        model = session.get(BaseModel, job.base_model_id) if job.base_model_id else None
        if model is not None and job.kind in TRANSFERS:
            model.status = BaseModelStatus.CANCELLED if job.status == JobStatus.CANCELLED else BaseModelStatus.FAILED
            model.error = job.error
            model.updated_at = now()
        if model is not None and job.kind in (JobKind.REPAIR, JobKind.VERIFY):
            model.error = job.error
            model.updated_at = now()

    def on_retry(self, session: Session, job: Job) -> None:
        if references.RUN in job.params:
            references.retried(session, job)
        if labelling.RUN in job.params:
            labelling.retried(session, job)
        model = session.get(BaseModel, job.base_model_id) if job.base_model_id else None
        if model is not None and job.kind in TRANSFERS:
            model.status = BaseModelStatus.DOWNLOADING if job.kind == JobKind.DOWNLOAD else BaseModelStatus.IMPORTING
            model.error = None
            model.updated_at = now()
        if job.kind == JobKind.EXPORT:
            retried(session, job)
        if job.version is None:
            return
        if job.kind == JobKind.TRAIN:
            job.version.status = VersionStatus.TRAINING
        elif job.kind in (JobKind.EVAL, JobKind.JUDGE, JobKind.SQL) and RESCORE not in job.params:
            job.version.status = VersionStatus.EVALUATING

    def transferred(self, session: Session, job: Job) -> None:
        model = session.get(BaseModel, job.base_model_id) if job.base_model_id else None
        if model is None:
            return
        result = job.result or {}
        model.files = list(result.get("files", model.files))
        model.size_bytes = int(result.get("size_bytes", model.size_bytes))
        variant = session.get(CatalogVariant, result["variant_id"]) if result.get("variant_id") else None
        if job.kind == JobKind.IMPORT and variant is not None:
            entry = session.get(CatalogModel, variant.catalog_id)
            if entry is not None:
                apply_catalogue(model, entry, variant)
        model.verified = job.kind == JobKind.DOWNLOAD or variant is not None
        model.store = str(job.params.get("store") or FOLDER)
        model.status = BaseModelStatus.AVAILABLE
        model.error = None
        model.verified_at = now()
        model.last_used_at = now()
        set_health(model, None)
        self.score_waiting(session, model.id)
        for found in syncs_after_download(session, model.id):
            add_state(session, found, f"queued after {model.name} was downloaded")

    def score_waiting(self, session: Session, base: str) -> None:
        waiting = session.scalars(
            select(Version).where(
                Version.base_model == base,
                Version.kind == VersionKind.PROMPT,
                Version.status == VersionStatus.READY,
                Version.metrics.is_(None),
            )
        )
        for version in waiting:
            if not scorable_rows(version):
                continue
            if not index_ready(session, version):
                continue
            version.status = VersionStatus.EVALUATING
            session.flush()
            params = eval_params(session, self.settings, version)
            enqueue(session, JobKind.EVAL, params, version.model_id, version.id, f"eval:{version.id}")

    def verified(self, session: Session, job: Job) -> None:
        model = session.get(BaseModel, job.base_model_id) if job.base_model_id else None
        if model is None:
            return
        apply_check(model, list((job.result or {}).get("files", [])))
        model.error = None

    def repaired(self, session: Session, job: Job) -> None:
        model = session.get(BaseModel, job.base_model_id) if job.base_model_id else None
        if model is None:
            return
        apply_repair(model, list((job.result or {}).get("files", [])))
        model.store = str(job.params.get("store") or model.store)
        model.status = BaseModelStatus.AVAILABLE
        model.error = None
        model.updated_at = now()

    def trained(self, session: Session, job: Job) -> None:
        version = job.version
        adapter = job.outputs.get("adapter")
        if version is None or adapter is None:
            raise MissingArtifactError(f"train job {job.id} returned no adapter")
        version.adapter_artifact_id = adapter
        version.recipe = dict((job.result or {}).get("summary", version.recipe))
        version.device_time = with_earlier((job.result or {}).get("device_time"), earlier_seconds(job))
        if not index_ready(session, version):
            version.status = VersionStatus.READY
            return
        version.status = VersionStatus.EVALUATING
        session.flush()
        enqueue(
            session,
            JobKind.EVAL,
            eval_params(session, self.settings, version),
            model_id=version.model_id,
            version_id=version.id,
            idempotency_key=f"eval:{version.id}",
        )

    def evaluated(self, session: Session, job: Job) -> None:
        version = job.version
        if version is None:
            return
        result = job.result or {}
        answers = result.get("answers") or {}
        store = store_for(self.settings)
        rescored = job.params.get(RESCORE)
        if rescored is not None:
            version.graders = list(rescored)
        if GOLDEN_SET in job.params:
            chosen = job.params[GOLDEN_SET]
            version.golden_set = session.get(GoldenSet, int(chosen)) if chosen is not None else None
        sources = job.params.get("sources")
        version.metrics = dict(result.get("metrics", {})) | graded(session, store, version, answers, sources)
        if queue_sql(session, store, version, answers, job.id, rescored is not None) is not None:
            return
        self.judge_or_ready(session, version, answers, job, rescored is not None)

    def judge_or_ready(
        self, session: Session, version: Version, answers: dict[str, Any], job: Job, rescored: bool
    ) -> None:
        store = store_for(self.settings)
        examples = scored_examples(session, store, version, job.params.get("sources"))
        judge = judge_of(graders_of(version, judge_scores(session, judge_keys(version, examples, answers))))
        items = [
            item
            for name, rows in examples.items()
            for item in (pending_items(judge, rows, answers.get(name, [])) if judge is not None else [])
        ]
        if judge is None or not items:
            version.status = VersionStatus.READY
            queue_general(session, self.settings, version)
            return
        unique = list({item.key: item for item in items}.values())
        params = judge_params(session, self.settings, version, judge, unique) | {"eval_job": job.id}
        if rescored:
            params[RESCORE] = True
        enqueue(session, JobKind.JUDGE, params, version.model_id, version.id, f"judge:{version.id}:{job.id}")

    def sql_ran(self, session: Session, job: Job) -> None:
        if references.RUN in job.params:
            references.sql_ran(session, self.settings, job)
            return
        version = job.version
        source = eval_job_of(session, job)
        if version is None or source is None or version.status == VersionStatus.DELETING:
            return
        answers = (source.result or {}).get("answers") or {}
        found = graded(session, store_for(self.settings), version, answers, source.params.get("sources"))
        version.metrics = dict(version.metrics or {}) | found
        self.judge_or_ready(session, version, answers, source, RESCORE in job.params)

    def judge_done(self, session: Session, job: Job) -> None:
        if job.params.get(LIVE):
            apply_live_judge(session, job)
        elif job.params.get(NAMING):
            apply_names(session, job)
        else:
            self.judged(session, job)

    def judged(self, session: Session, job: Job) -> None:
        if references.RUN in job.params:
            self.scores_kept(session, job)
            references.judged(session, self.settings, job)
            return
        version = job.version
        self.scores_kept(session, job)
        source = session.get(Job, job.params.get("eval_job"))
        if version is None or source is None:
            return
        answers = (source.result or {}).get("answers") or {}
        found = graded(session, store_for(self.settings), version, answers, source.params.get("sources"))
        version.metrics = dict(version.metrics or {}) | found
        version.status = VersionStatus.READY
        queue_general(session, self.settings, version)

    def scores_kept(self, session: Session, job: Job) -> None:
        scores = dict((job.result or {}).get("scores") or {})
        reasons = dict((job.result or {}).get("reasons") or {})
        judge, revision = str(job.params.get("judge")), str(job.params.get("judge_version") or "")
        rows = [
            {
                "key": key,
                "score": float(value),
                "judge": judge,
                "judge_version": revision,
                "reason": str(reasons[key])[:REASON_CHARACTERS] if reasons.get(key) else None,
                "created_at": now(),
            }
            for key, value in scores.items()
        ]
        for start in range(0, len(rows), SCORES_PER_INSERT):
            batch = rows[start : start + SCORES_PER_INSERT]
            session.execute(insert_for(session)(JudgeScore).values(batch).on_conflict_do_nothing())

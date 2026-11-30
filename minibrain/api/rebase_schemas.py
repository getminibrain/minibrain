from datetime import datetime

from pydantic import BaseModel, Field

from minibrain.api.schemas import DecisionInfo, EvalCost
from minibrain.tasks.rebasing import State as RebaseState


class RebaseSide(BaseModel):
    number: int
    kind: str
    method_label: str | None = Field(description="Training method, or None for a prompt-only version.")
    base_model: str
    base_name: str
    status: str
    score: float | None = Field(description="Main held-out score.")
    metric: str | None
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    cost: EvalCost | None
    live: bool


class RebaseModelInfo(BaseModel):
    model: str = Field(description="API name of the custom model.")
    model_name: str
    model_deleted: bool
    from_base: str = Field(description="Base the rebuilt version was made on.")
    from_base_name: str
    state: RebaseState
    reason: str | None = Field(description="Why it was skipped, failed or is below the deploy rule.")
    progress: float | None = Field(description="Share done of the running job, 0 to 1.")
    job_id: int | None = Field(description="The rebuild's latest training, scoring or judging job.")
    job_kind: str | None
    source: RebaseSide | None = Field(description="The version rebuilt: the live one, else the newest ready one.")
    version: RebaseSide | None = Field(description="The version made on the new base.")
    delta: float | None = Field(description="Main score of the new version minus the rebuilt one's.")
    promotion: DecisionInfo | None = Field(description="The deploy rule's checks on the new version once it is ready.")
    promote_refusal: str | None = Field(description="Why the new version can't be made live now, if it can't.")
    promoted_at: datetime | None
    promoted_by: str | None


class RebaseCounts(BaseModel):
    models: int
    rebuilding: int
    passes: int
    live: int
    failed: int
    skipped: int


class RebaseInfo(BaseModel):
    id: int
    base_model: str = Field(description="Key of the base the models are rebuilt on.")
    base_name: str
    created_by: str
    created_at: datetime
    counts: RebaseCounts


class RebaseDetail(RebaseInfo):
    models: list[RebaseModelInfo]


class RebaseStart(BaseModel):
    base_model: str = Field(min_length=1, max_length=300, description="Key of an installed base to rebuild on.")
    models: list[str] | None = Field(
        default=None,
        max_length=1000,
        description="API names of the custom models to rebuild; every custom model when left out.",
    )


class RebaseCancel(BaseModel):
    models: list[str] | None = Field(
        default=None, max_length=1000, description="API names whose rebuilds to cancel; all of them when left out."
    )


class RebasePlanModel(BaseModel):
    model: str
    model_name: str
    from_base: str
    from_base_name: str
    source: int | None = Field(description="The version that would be rebuilt.")
    source_live: bool
    kind: str | None = Field(description="prompt, lora or full: the version the rebuild makes.")
    method_label: str | None
    skip: str | None = Field(description="Why the model would be skipped, if it would.")


class RebasePlan(BaseModel):
    base_model: str
    base_name: str
    models: list[RebasePlanModel]

from typing import Literal

from pydantic import BaseModel, Field

CARD_SCHEMA = "minibrain.model_card"
CARD_SCHEMA_VERSION = 1
CANONICAL_FORM = (
    "SHA-256 of the UTF-8 bytes of the card serialised as JSON with keys sorted, no whitespace and non-ASCII "
    "characters kept, as json.dumps(card, sort_keys=True, separators=(',', ':'), ensure_ascii=False) writes it"
)

LicenceUseGroup = Literal["commercial", "restricted", "non-commercial", "unknown"]
DeploymentKind = Literal["deployed", "replaced", "undeployed"]
VersionState = Literal[
    "live", "ready_to_deploy", "not_deployed", "training", "scoring", "failed", "cancelled", "deleting"
]


class CardVersion(BaseModel):
    id: str
    slug: str
    name: str
    number: int
    kind: str
    status: str
    state: VersionState = Field(
        description="Where the version stands: live, meets the deploy rule (ready_to_deploy), or neither."
    )
    created_at: str
    created_by: str | None
    note: str = ""


class CardPurpose(BaseModel):
    description: str
    task: str
    labels: list[str]


class CardBaseModel(BaseModel):
    key: str
    name: str
    publisher: str | None
    repo: str | None
    revision: str | None
    content_hash: str | None
    content_hash_recorded: bool
    licence: str | None
    licence_name: str | None
    licence_use: LicenceUseGroup
    licence_accepted_by: str | None
    licence_accepted_at: str | None


class CardSplits(BaseModel):
    train: int
    held_out: int
    test: int
    few_shot: int


class CardLabelRows(BaseModel):
    label: str
    rows: int
    share: float
    train: int
    held_out: int
    test: int


class CardSource(BaseModel):
    table: str
    name: str | None
    kind: str | None
    fingerprint: str


class CardCheck(BaseModel):
    check: str
    status: str
    title: str
    detail: str
    count: int


class CardData(BaseModel):
    dataset_slug: str | None
    dataset_name: str | None
    dataset_version: int | None = None
    dataset_version_feedback_rows: int = 0
    dataset_version_hash: str
    dataset_version_rows: int
    dataset_version_taken_at: str
    query: str | None
    splits: CardSplits
    label_balance: list[CardLabelRows] | None
    sources: list[CardSource]
    checks: list[CardCheck]
    personal_data: CardCheck | None


class CardRun(BaseModel):
    job_id: int
    started_at: str | None
    finished_at: str | None
    duration_seconds: float | None
    device: str | None
    machine: str | None
    pool: str | None = None


class CardRecipe(BaseModel):
    strategy: str | None = None
    max_rows: int | None
    epochs: float | None
    micro_batch: int | None
    grad_accum: int | None
    seq_len: int | None = None
    rank: int | None
    alpha: int | None
    learning_rate: float | None
    warmup: float | None = None
    scheduler: str | None = None
    dropout: float | None = None
    weight_decay: float | None = None
    general_share: float | None = None


class CardGeneralMix(BaseModel):
    name: str
    version: int
    sha256: str
    source: str | None = None
    licence: str | None = None
    share: float | None = Field(default=None, description="The share of the rows trained on the recipe asked for.")
    rows: int = Field(description="General instruction rows the run trained on, beside the dataset's.")


class CardOrigin(BaseModel):
    slug: str
    name: str
    number: int


class CardTraining(BaseModel):
    method: str = Field(description="prompt, or how the version trained: sft, full, dpo or grpo.")
    method_label: str | None = None
    weights: str | None = Field(default=None, description="adapter (LoRA or QLoRA) or full: what the run made.")
    preference_pairs: int | None = Field(default=None, description="DPO: the preference pairs it trained on.")
    preference_pairs_sha256: str | None = None
    rewards: list[str] = Field(default=[], description="GRPO: the graders that rewarded its answers.")
    continued_from: int | None = Field(default=None, description="The version whose adapter this run continued.")
    recipe: CardRecipe | None
    examples: int | None
    general_mix: CardGeneralMix | None = Field(
        default=None, description="SFT and full fine-tuning: the bundled general instruction rows mixed in."
    )
    few_shot_examples: int | None
    train_loss: float | None
    run: CardRun | None
    duplicated_from: CardOrigin | None = None
    started_from: int | None = Field(default=None, description="The version whose settings this run started from.")


class CardScore(BaseModel):
    examples: int
    accuracy: float = Field(description="The main metric's value; metric on the evaluation names it.")
    macro_f1: float | None = Field(description="Only for answers from a label set.")
    invalid_rate: float


class CardLabelScore(BaseModel):
    label: str
    support: int
    predicted: int
    correct: int
    precision: float | None
    recall: float | None
    f1: float | None


class CardConfusion(BaseModel):
    expected: str
    predicted: str | None
    count: int


class CardCost(BaseModel):
    source: str
    pool: str | None
    device: str | None
    device_name: str | None
    batch_size: int | None
    requests: int
    device_seconds_per_1m: float
    prompt_tokens: float | None
    completion_tokens: float | None
    hourly_price: float | None
    currency: str | None
    per_1m: float | None


class CardComparison(BaseModel):
    number: int
    kind: str
    same_data: bool
    held_out_accuracy: float | None
    held_out_macro_f1: float | None
    test_accuracy: float | None
    latency_p50_ms: float | None
    accuracy_change: float | None
    latency_p95_ms: float | None = None
    cost: CardCost | None = None


class CardGeneralSuite(BaseModel):
    key: str
    label: str
    source: str
    licence: str
    rows: int
    score: float | None
    base_score: float | None


class CardGeneral(BaseModel):
    score: float | None = Field(description="Share of the fixed general set it gets right.")
    base_score: float | None = Field(description="The same for its base.")
    change: float | None
    warning: bool = Field(description="True when it dropped past the threshold against its base.")
    threshold: float
    suites: list[CardGeneralSuite]


class CardGoldenSet(BaseModel):
    number: int = Field(description="The golden set's version, counted per model.")
    examples: int = Field(description="Test examples in it; they are held out and never trained on.")


class CardTarget(BaseModel):
    min_score: float = Field(description="The score the main metric should reach on the held-out rows.")
    metric: str | None
    required: bool = Field(description="Whether the deploy rule requires it.")
    met: bool | None = Field(description="Whether this version meets it; null while unscored.")
    no_training_needed: bool = Field(description="A prompt-only version meets it, so no training is needed.")
    text: str = Field(description="What the target says about this version, in one sentence.")


class CardHeadlineSide(BaseModel):
    name: str
    score: float
    per_1m: float | None
    currency: str | None
    device_seconds_per_1m: float | None
    latency_p50_ms: float | None
    latency_p95_ms: float | None


class CardHeadline(BaseModel):
    text: str = Field(
        description="The result against the target, the live version (or v0) and a reference model in one line."
    )
    version: CardHeadlineSide
    live: CardHeadlineSide | None
    baseline: CardHeadlineSide | None
    reference: CardHeadlineSide | None


class CardEvaluation(BaseModel):
    scored: bool
    metric: str | None = Field(default=None, description="The main metric that every accuracy on the card holds.")
    held_out: CardScore | None
    test_set: CardScore | None
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    per_label: list[CardLabelScore] | None
    confusion: list[CardConfusion] | None
    run: CardRun | None
    prompt_only: CardComparison | None
    previous: CardComparison | None
    cost: CardCost | None = None
    general: CardGeneral | None = Field(default=None, description="General ability against the base, once scored.")
    golden_set: CardGoldenSet | None = Field(default=None, description="The golden set the version was scored on.")
    target: CardTarget | None = Field(default=None, description="The model's target score, when one is set.")
    headline: CardHeadline | None = Field(default=None, description="Once scored.")


class CardLimit(BaseModel):
    kind: str
    text: str
    labels: list[str] = Field(default_factory=list)


class CardLimits(BaseModel):
    derived: list[CardLimit]
    known_limits: str


class CardUse(BaseModel):
    intended_use: str
    owner: str


class CardEvent(BaseModel):
    audit_id: int
    at: str
    actor: str
    action: str
    kind: DeploymentKind
    summary: str


class ModelCard(BaseModel):
    schema_name: str = CARD_SCHEMA
    schema_version: int = CARD_SCHEMA_VERSION
    version: CardVersion
    purpose: CardPurpose
    base_model: CardBaseModel
    training_data: CardData | None = Field(description="None while the version has no data yet.")
    training: CardTraining
    evaluation: CardEvaluation
    limits: CardLimits
    use: CardUse
    approvals: list[CardEvent]
    deployments: list[CardEvent]


class ModelCardExport(BaseModel):
    card: ModelCard
    sha256: str
    canonical_form: str = CANONICAL_FORM


class ModelCardEdit(BaseModel):
    intended_use: str | None = Field(default=None, max_length=2000)
    known_limits: str | None = Field(default=None, max_length=10000)

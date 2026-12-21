from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from minibrain.api.mapping_schemas import ColumnMapping
from minibrain.auth.roles import Role
from minibrain.data.checks import CHARS_PER_TOKEN, LONG_TOKENS
from minibrain.data.diff import ChangeKind
from minibrain.ml.planner import MAX_RANK
from minibrain.models.rules import LicenceUse
from minibrain.tasks.general_mix import MOST_SHARE

TrainingMethod = Literal["sft", "full", "dpo", "grpo"]

PresetKey = Literal["general", "classify", "extract", "rewrite", "sql", "answer", "custom"]
JudgeSource = Literal["model", "install", "base"]
Provider = Literal["openai", "anthropic", "google", "bedrock", "openai_compatible"]
INSIDE_NETWORK = (
    "An admin's word that the address is a private endpoint inside the company's network, such as a VPC or "
    "on-premises endpoint, so data sent there stays inside it."
)
NOTE_LENGTH = 200
MetricName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][\w.]*$", max_length=80)]


GpuClass = Literal["always_on", "fixed", "on_demand"]


class ContractInfo(BaseModel):
    kind: Literal["text", "json"]
    json_schema: dict[str, Any] | None = None
    labels: list[str] | None = None


class GraderConfig(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    rubric: str | None = Field(default=None, max_length=4000)
    model: str | None = Field(default=None, max_length=200)
    fields: list[str] | None = None


class ThresholdInfo(BaseModel):
    metric: MetricName
    op: Literal[">=", "<=", ">", "<", "=="]
    value: float


class PromotionInfo(BaseModel):
    thresholds: list[ThresholdInfo] = Field(default_factory=list)
    beats_live: bool = True
    general_drop: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="When set, a version's general ability may be at most this much below v0's (0.05 is 5 points).",
    )
    target: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="The target score on the main metric's held-out score, such as 0.85: what good looks like.",
    )
    requires_target: bool = Field(
        default=True, description="Whether a version must meet the target to be deployed, when a target is set."
    )


class RuleCheckInfo(BaseModel):
    name: str
    passed: bool
    detail: str
    actual: float | None = None
    metric: str | None = None
    op: Literal[">=", "<=", ">", "<", "=="] | None = None
    target: float | None = None
    live: int | None = None


class DecisionInfo(BaseModel):
    passed: bool = Field(description="Whether the deploy rule lets the version go live.")
    scored: bool = Field(
        description="Whether the version has held-out scores; when false its rule status is Not scored, and passed "
        "only says whether the rule lets it go live unmeasured.",
    )
    checks: list[RuleCheckInfo]


class ContractChange(BaseModel):
    path: str
    detail: str
    breaking: bool


class InstructionsText(BaseModel):
    text: str = Field(max_length=32000)


class InstructionTokens(BaseModel):
    tokens: int | None = Field(
        description="Tokens in the text by the base model's tokenizer; null when they cannot be counted"
    )
    reason: str | None = Field(description="Why tokens is null")
    context_tokens: int | None = Field(description="The base model's context window in tokens, when known")


class ContractCheck(BaseModel):
    changes: list[ContractChange]
    breaking: bool
    against: int | None


class SqlDatabaseChoice(BaseModel):
    connection_id: int | None = Field(default=None, description="A PostgreSQL or MySQL connection's id.")
    demo: str | None = Field(default=None, max_length=40, description="A demo database's key, such as shop.")


class SqlDatabaseOption(BaseModel):
    connection_id: int | None
    demo: str | None
    name: str
    dialect: str = Field(description="PostgreSQL, MySQL or SQLite.")
    description: str


class SqlDatabaseInfo(BaseModel):
    connection_id: int | None
    demo: str | None
    name: str
    dialect: str
    schema_text: str = Field(description="The tables and columns shown to the model, trimmed for large schemas.")
    tables: int = Field(description="Tables and views found.")
    shown: int = Field(description="Tables shown with their columns; the rest are listed by name.")
    read_at: datetime | None


class ContractUpdate(BaseModel):
    contract: ContractInfo
    breaking: bool = False
    database: SqlDatabaseChoice | None = Field(
        default=None, description="The database a Text-to-SQL model queries; needed when moving to Text-to-SQL."
    )
    preset: PresetKey | None = Field(
        default=None,
        description="The preset to move to; it must fit the contract. Left out, the same kind of answer keeps the "
        "model's preset and a new kind moves it to that kind's preset.",
    )


class GradersUpdate(BaseModel):
    graders: list[GraderConfig]


class RescoreResult(BaseModel):
    versions: list[int] = Field(description="Versions queued to be scored again with the model's graders and judge.")
    jobs: list[int]


class JudgeUpdate(BaseModel):
    model: str | None = Field(default=None, max_length=200)


class JudgeInfo(BaseModel):
    model: str
    name: str
    source: JudgeSource
    override: str | None
    used: bool
    rubric: str | None
    default_rubric: str | None


class RecommendedJudge(BaseModel):
    id: str = Field(description="The catalogue entry, downloaded from Discover.")
    name: str
    params_b: float
    fit: Literal["fits", "limited", "unknown"] = Field(description="How its best variant fits this install's machines.")
    downloading: bool = Field(description="A download of it is under way.")


class JudgeSetting(BaseModel):
    model: str | None
    name: str | None
    recommended: list[RecommendedJudge] = Field(
        default_factory=list,
        description="Catalogue models suited to judging that are not on this install yet and fit one of its machines.",
    )


class GuardInfo(BaseModel):
    key: str
    name: str
    kind: str


class SafetySetting(BaseModel):
    model: str | None = Field(description="The install's safety model, or null for none.")
    name: str | None
    answers: bool = Field(description="Whether it checks answers as well as requests.")
    guards: list[GuardInfo] = Field(description="The safety models on this install.")


class SafetyUpdate(BaseModel):
    model: str | None = Field(default=None, max_length=200)
    answers: bool = False


SafetyMode = Literal["inherit", "none", "model"]


class ModelSafety(BaseModel):
    mode: SafetyMode = Field(description="inherit follows Settings, none turns it off, model picks one.")
    model: str | None = Field(description="The safety model this model picks, when mode is model.")
    answers: bool
    effective: str | None = Field(description="The safety model that checks this model's calls, if any.")
    effective_name: str | None
    effective_answers: bool
    source: Literal["install", "model"]


class ModelSafetyUpdate(BaseModel):
    mode: SafetyMode
    model: str | None = Field(default=None, max_length=200)
    answers: bool = False


AvatarStyle = Literal["initials", "planets", "voxel-bot", "pixelbot"]
AvatarTone = Literal["csv", "tsv", "json", "jsonl", "parquet", "avro", "iceberg", "delta", "sql", "text"]


class ModelAvatar(BaseModel):
    style: AvatarStyle
    seed: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    tone: AvatarTone = Field(description="One of the ten file tones, drawn in the current theme.")
    letters: str | None = Field(default=None, min_length=1, max_length=2, description="Initials only.")

    @model_validator(mode="after")
    def letters_fit(self) -> "ModelAvatar":
        if self.letters is None:
            return self
        if not all(character.isalnum() for character in self.letters):
            raise ValueError("letters are letters or numbers")
        if self.style != "initials":
            raise ValueError("only the initials style takes letters")
        return self


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=50_000)


class GoldenExample(BaseModel):
    input: str | None = Field(default=None, max_length=50_000, description="A single message; or send messages.")
    messages: list[ChatTurn] | None = Field(
        default=None, max_length=200, description="User and assistant turns that end with a user message."
    )
    expected: str = Field(min_length=1, max_length=50_000)


class ModelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=280)
    tags: list[str] = Field(default_factory=list)
    base_model: str | None = None
    preset: PresetKey = "general"
    labels: list[str] = Field(default_factory=list)
    contract: ContractInfo | None = None
    instructions: str | None = Field(default=None, max_length=32000)
    graders: list[GraderConfig] | None = None
    promotion: PromotionInfo | None = None
    dataset: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description="Left out, the model starts with no data, and version 0 is not scored until a dataset or test "
        "examples are added.",
    )
    test_examples: list[GoldenExample] = Field(
        default_factory=list,
        max_length=2000,
        description="Optional: the golden set, scored on version 0 at once, with or without a dataset.",
    )
    test_examples_text: str | None = Field(
        default=None,
        max_length=5_000_000,
        description="More of the golden set as JSON Lines, a JSON list, CSV or TSV, as test examples import reads.",
    )
    avatar: ModelAvatar | None = None
    api_name: str | None = Field(default=None, max_length=48)
    sample: "SampleRequest | None" = None
    database: SqlDatabaseChoice | None = Field(
        default=None, description="The database a Text-to-SQL model queries, read-only: a connection or a demo."
    )


class ColumnInfo(BaseModel):
    name: str
    type: str


class SourceInfo(BaseModel):
    file: str
    columns: list[ColumnInfo]
    rows: int


class Cleanup(BaseModel):
    personal_data: Literal["mask", "drop"] | None = Field(
        default=None, description="Mask emails, phone numbers, card numbers and IBANs in the input, or drop those rows."
    )
    max_tokens: int | None = Field(
        default=None, ge=1, le=1_000_000, description="Drop rows whose input runs past this many tokens."
    )
    conflicts: Literal["common", "drop"] | None = Field(
        default=None,
        description="For inputs with more than one label: keep the most common label, or drop those inputs.",
    )
    rare: int | None = Field(default=None, ge=2, le=100_000, description="Drop labels with fewer rows than this.")
    per_label: int | None = Field(default=None, ge=1, le=50_000_000, description="Keep at most this many rows a label.")


CLEANUP_HELP = "Clean-up steps compiled into the query, when columns are picked."

StepName = Literal["strip_html", "chunk", "pii_scrub", "dedupe_near"]
PiiAction = Literal["keep", "mask", "fake", "drop"]


class StripHtmlStep(BaseModel):
    step: Literal["strip_html"]


class ChunkStep(BaseModel):
    step: Literal["chunk"]
    size: int = Field(default=2_000, ge=200, le=100_000, description="The most characters in one piece of an input.")
    overlap: int = Field(
        default=200,
        ge=0,
        le=50_000,
        description="Characters a piece repeats from the one before; at most half the size.",
    )


class PiiScrubStep(BaseModel):
    step: Literal["pii_scrub"]
    actions: dict[str, PiiAction] = Field(
        default_factory=dict,
        description="What to do with each kind of personal data (PERSON, LOCATION, EMAIL_ADDRESS, PHONE_NUMBER, "
        "CREDIT_CARD, IBAN_CODE, STREET_ADDRESS, POSTCODE or the name of one of the dataset's patterns): keep it, "
        "mask it, replace it with a "
        "consistent fake, or drop the row. Kinds left out are kept.",
    )


class DedupeNearStep(BaseModel):
    step: Literal["dedupe_near"]
    threshold: float = Field(
        default=0.9,
        ge=0.5,
        le=1.0,
        description="How alike two inputs are, as the share of five-character pieces they share once case and "
        "punctuation are ignored, for the later one to be dropped.",
    )


DatasetStep = Annotated[StripHtmlStep | ChunkStep | PiiScrubStep | DedupeNearStep, Field(discriminator="step")]

STEPS_HELP = (
    "Built-in steps run on the query's rows when a version is saved, in the order strip_html, chunk, pii_scrub, "
    "dedupe_near. Send an empty list to remove them; leave it out to keep the current ones."
)


class RecogniserInfo(BaseModel):
    name: str = Field(min_length=1, max_length=40, description="The kind of data it finds, such as CUSTOMER_ID.")
    pattern: str = Field(min_length=1, max_length=500, description="A regular expression for one value.")


RECOGNISERS_HELP = (
    "Patterns for internal IDs the personal-data check looks for and pii_scrub can act on. Send an empty list to "
    "remove them; leave it out to keep the current ones."
)


class AppliedStepInfo(BaseModel):
    step: StepName
    rows_in: int
    rows_out: int
    changed: int = Field(description="Rows the step changed or made.")
    detail: str


class EntityCount(BaseModel):
    entity: str
    label: str
    rows: int
    values: int


class HighlightPart(BaseModel):
    text: str
    entity: str | None = None


class MappingInfo(BaseModel):
    input_column: str | None
    label_column: str | None
    template: dict[str, str] | None = None
    skip_empty: bool = False
    cleanup: Cleanup = Field(default_factory=Cleanup)
    sql: str | None
    columns: ColumnMapping | None = Field(
        default=None, description="The picked columns, filters and held-out rows, when columns were picked."
    )


SourceKind = Literal["upload", "folder", "s3", "database", "iceberg", "delta", "route", "https"]
FileFormat = Literal[".csv", ".tsv", ".json", ".jsonl", ".parquet"]


class DemoDataInfo(BaseModel):
    file: str
    name: str
    format: str
    rows: int
    labels: int
    task: str = Field(description="The preset a model on it uses.")
    description: str
    credit: str
    large: bool
    documents: bool = Field(
        description="Documents for a model's index, one row each with file, title and text, rather than rows to "
        "train on; added as a source only."
    )


class SourceRef(BaseModel):
    id: int
    name: str
    table: str
    kind: SourceKind


class RouteCallsOrigin(BaseModel):
    route_id: int
    route: str = Field(description="The upstream route whose calls were copied.")
    reference: str | None = Field(description="The reference model that answered them.")
    since: datetime | None
    until: datetime
    rows: int
    answers_kept: bool = Field(
        default=True,
        description="False when only the inputs were copied: the output column is empty until a labelling run "
        "answers it.",
    )
    terms_warning: str | None = Field(
        default=None, description="Set when the answering provider's terms forbid training other models on its outputs."
    )


class SourceSummary(BaseModel):
    id: int
    kind: SourceKind
    name: str
    filename: str
    table: str
    description: str
    tags: list[str]
    demo: bool = Field(default=False, description="Bundled demo data, with a Demo badge in the UI.")
    size: int
    rows: int | None
    columns: list[ColumnInfo]
    datasets: list[str]
    created_at: datetime
    path: str | None = None
    format: str | None = None
    files: int | None = None
    modified_at: datetime | None = None
    error: str | None = None
    connection_id: int | None = None
    connection: str | None = None
    query: str | None = None
    change_column: str | None = None
    fingerprint: str | None = None
    fingerprint_detail: str | None = None
    encoding: str | None = Field(
        default=None,
        description=(
            "How the text files are read: utf-8, utf-16le or utf-16be when they start with a UTF-16 byte order "
            "mark, or windows-1252 when they are not valid UTF-8."
        ),
    )
    upstream: RouteCallsOrigin | None = Field(
        default=None, description="For a source copied from an upstream route's calls: which route and range."
    )
    json_path: str | None = Field(
        default=None, description="For an HTTPS JSON source: the dotted path to the list of rows, such as data.items."
    )
    header_name: str | None = Field(
        default=None, description="For an HTTPS JSON source: the header sent with each request, such as Authorization."
    )
    header_set: bool = Field(
        default=False, description="An HTTPS JSON source has a header value stored, encrypted; it is never returned."
    )


class SourceAdded(SourceSummary):
    outcome: Literal["created", "replaced", "existing"]


class NameTakenInfo(BaseModel):
    detail: str
    name: str
    suggestion: str
    taken: int | str


class S3SourceCreate(BaseModel):
    connection_id: int
    path: str = Field(min_length=6, max_length=4096)
    format: FileFormat | None = None
    name: str | None = Field(default=None, max_length=120)


class DatabaseSourceCreate(BaseModel):
    connection_id: int
    table: str | None = Field(default=None, max_length=512)
    query: str | None = Field(default=None, max_length=100_000)
    change_column: str | None = Field(default=None, max_length=128)
    name: str | None = Field(default=None, max_length=120)


class IcebergSourceCreate(BaseModel):
    connection_id: int
    path: str = Field(min_length=6, max_length=4096)
    name: str | None = Field(default=None, max_length=120)


class DeltaSourceCreate(BaseModel):
    path: str = Field(min_length=1, max_length=4096)
    name: str | None = Field(default=None, max_length=120)


class HttpsSourceCreate(BaseModel):
    url: str = Field(min_length=9, max_length=4096, description="An https:// URL that answers with JSON.")
    json_path: str | None = Field(
        default=None, max_length=1000, description="Dotted path to the list of rows, such as data.items."
    )
    header_name: str | None = Field(
        default=None, max_length=128, description="A header to send, such as Authorization."
    )
    header_value: str | None = Field(
        default=None, max_length=8192, description="The header's value; stored encrypted and never returned."
    )
    name: str | None = Field(default=None, max_length=120)


class HttpsSourceUpdate(BaseModel):
    url: str = Field(min_length=9, max_length=4096)
    json_path: str | None = Field(default=None, max_length=1000)
    header_name: str | None = Field(
        default=None, max_length=128, description="Leave it empty to send no header; the stored value is removed."
    )
    header_value: str | None = Field(
        default=None, max_length=8192, description="A new value; leave it empty to keep the stored one."
    )


class FolderCreate(BaseModel):
    path: str = Field(min_length=1, max_length=4096)
    name: str | None = Field(default=None, max_length=120)
    format: Literal[".csv", ".tsv", ".json", ".jsonl", ".parquet"] | None = None


class FolderRoots(BaseModel):
    roots: list[str]
    locked: bool


class CheckInfo(BaseModel):
    check: str
    status: Literal["ok", "warning", "blocked", "off", "skipped"]
    title: str
    detail: str
    count: int
    examples: list[str]
    signature: str
    dismissed: bool
    rows: int = Field(default=0, description="Rows the finding is about.")
    handled: bool = Field(default=False, description="Training already handles it: repeated or empty inputs.")
    columns: list[str] = Field(default_factory=list, description="Headings of the examples table.")
    table: list[list[str]] = Field(default_factory=list, description="Examples, one list of cells per row.")
    entities: list[EntityCount] = Field(
        default_factory=list, description="Personal data found, per kind: rows that hold it and values found."
    )
    highlights: list[list[HighlightPart]] = Field(
        default_factory=list,
        description="Rows with personal data, split into plain text and the values found; on the dataset routes only, "
        "which need the Builder role.",
    )


class SampleInfo(BaseModel):
    rows: int
    seed: int
    total: int


class SampleRequest(BaseModel):
    rows: int = Field(ge=1, le=50_000_000)
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)


class DatasetVersionRequest(BaseModel):
    sample: SampleRequest | None = None


class OverLimitInfo(BaseModel):
    detail: str
    total_rows: int
    row_limit: int


class DatasetVersionInfo(BaseModel):
    id: int
    hash: str
    dataset: str | None
    number: int | None = None
    base_number: int | None = None
    rows: int
    size: int
    counts: dict[str, int]
    labels: list[str]
    saved: bool
    versions: list[str]
    created_at: datetime
    taken_at: datetime | None
    taken_by: str | None = Field(default=None, description="Who saved the version, when someone was signed in.")
    checks: list[CheckInfo] = Field(default_factory=list)
    feedback_rows: int = 0
    sample: SampleInfo | None = None
    too_few_rows: str | None = Field(
        default=None,
        description="Why training and scoring refuse this version, when it holds too few rows; unset for inputs "
        "awaiting answers, which accepted labelled answers fill when a model trains.",
    )
    sql: str | None = Field(default=None, description="The query the version was saved with.")
    sources: int = Field(default=0, description="How many sources the query read.")
    steps: list[AppliedStepInfo] = Field(default_factory=list, description="The built-in steps the rows went through.")
    recognisers: list[RecogniserInfo] = Field(default_factory=list, description="The patterns the checks used.")


class DismissRequest(BaseModel):
    signature: str = Field(min_length=1, max_length=64)


class LabelShiftInfo(BaseModel):
    label: str
    before: int
    after: int


class DatasetVersionDiff(BaseModel):
    before: DatasetVersionInfo
    after: DatasetVersionInfo
    added: int
    removed: int
    relabelled: int
    unchanged: int
    labels: list[LabelShiftInfo]
    columns: list["ColumnChangeInfo"] | None = Field(
        default=None,
        description="Source columns added, removed or retyped between the two versions, for the sources both read; "
        "empty when either version did not record its sources' columns.",
    )


class ChangedRowInfo(BaseModel):
    change: ChangeKind
    input: str
    before: str | None = Field(description="The label in the earlier version; empty for an added row.")
    after: str | None = Field(description="The label in the later version; empty for a removed row.")


class ChangeCounts(BaseModel):
    added: int
    removed: int
    relabelled: int


class DatasetVersionDiffRows(BaseModel):
    rows: list[ChangedRowInfo]
    total: int = Field(description="Rows of the asked kinds that match the search.")
    offset: int
    counts: ChangeCounts = Field(description="Rows of each kind that match the search.")


class ChangeInfo(BaseModel):
    data: bool
    query: bool
    dataset: bool


ColumnChangeKind = Literal["added", "removed", "retyped"]
ColumnRole = Literal["input", "context", "answer", "label", "messages", "turns", "filter", "held_out"]


class ColumnChangeInfo(BaseModel):
    table: str = Field(description="The source's table name.")
    column: str
    change: ColumnChangeKind
    before: str | None = Field(description="The DuckDB type before; empty for an added column.")
    after: str | None = Field(description="The DuckDB type now; empty for a removed column.")
    used: bool = Field(description="Whether the dataset's query reads the column.")
    role: ColumnRole | None = Field(default=None, description="What the query reads it as, when known.")


class ColumnSwapInfo(BaseModel):
    table: str
    column: str = Field(description="The column that is gone.")
    replacement: str = Field(description="The new column that likely replaces it.")
    role: ColumnRole | None = None
    question: str = Field(description="One line offering the swap, such as 'Use text as the input?'.")
    sql: str | None = Field(default=None, description="The checked SQL with the column swapped, when SQL was sent.")


class SchemaChangeInfo(BaseModel):
    since: int | None = Field(description="The dataset version the sources are compared with.")
    tone: Literal["info", "warning", "destructive"]
    title: str = Field(description="Such as 'The source changed since v3'.")
    message: str = Field(description="What changed and what to do, in sentences.")
    blocking: bool = Field(description="True when the query reads a column that is gone: no version can be saved.")
    columns: list[ColumnChangeInfo]
    swaps: list[ColumnSwapInfo]


class SchemaCheckRequest(BaseModel):
    sql: str | None = Field(default=None, max_length=200_000, description="The query being edited.")
    source_ids: list[int] | None = Field(default=None, max_length=20, description="The sources of picked columns.")
    mapping: ColumnMapping | None = Field(default=None, description="The picked columns being edited.")


class ColumnSwapRequest(BaseModel):
    column: str = Field(min_length=1, max_length=256, description="The column that is gone.")
    replacement: str = Field(min_length=1, max_length=256, description="The source column to read instead.")


class DatasetSummary(BaseModel):
    slug: str
    name: str
    description: str
    tags: list[str]
    demo: bool = Field(default=False, description="Bundled demo data, with a Demo badge in the UI.")
    mode: Literal["columns", "sql"]
    source_id: int | None
    sources: list[SourceRef]
    rows: int | None
    columns: list[ColumnInfo]
    error: str | None
    mapping: MappingInfo
    models: list[str]
    model_names: list[str] = []
    delete_lock: str | None = Field(
        default=None,
        description="Why the dataset cannot be deleted now: a training or scoring job on it is queued or running.",
    )
    test_examples: dict[str, int] = Field(
        default_factory=dict, description="Test examples from the Playground per model slug, held out for scoring."
    )
    splits: dict[str, int] | None
    dataset_version: DatasetVersionInfo | None = None
    changed: ChangeInfo | None = None
    row_limit: int = 0
    folder_id: int | None = None
    updated_at: datetime
    steps: list[DatasetStep] = Field(default_factory=list, description="Built-in steps run when a version is saved.")
    recognisers: list[RecogniserInfo] = Field(
        default_factory=list, description="Patterns for internal IDs, found as personal data."
    )
    schema_change: SchemaChangeInfo | None = Field(
        default=None, description="How the sources' columns changed since the latest version, when they did."
    )
    terms_warning: str | None = Field(
        default=None,
        description="Set when the dataset reads upstream route calls answered by a provider whose terms forbid "
        "training other models on its outputs, or a model on it was labelled by such a provider.",
    )
    inputs_only: bool = Field(
        default=False,
        description="The dataset reads upstream route calls copied without their answers; a labelling run answers "
        "them.",
    )


class DatasetCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    source_id: int | None = None
    source_ids: list[int] | None = Field(
        default=None,
        max_length=20,
        description="Several sources whose rows are combined by column name before the columns are picked.",
    )
    mapping: ColumnMapping | None = Field(
        default=None, description="Picked columns, filters and held-out rows, compiled into the dataset's SQL."
    )
    input_column: str | None = None
    label_column: str | None = None
    template: dict[str, str] | None = None
    skip_empty: bool = Field(
        default=False, description="Leave out rows whose answer column is empty, when columns are picked."
    )
    cleanup: Cleanup | None = Field(default=None, description=CLEANUP_HELP)
    sql: str | None = None
    folder_id: int | None = None
    sample: SampleRequest | None = None
    description: str | None = Field(default=None, max_length=1000)
    tags: list[str] | None = Field(default=None, max_length=20)
    steps: list[DatasetStep] | None = Field(default=None, max_length=4, description=STEPS_HELP)
    recognisers: list[RecogniserInfo] | None = Field(default=None, max_length=20, description=RECOGNISERS_HELP)


FolderName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class DatasetFolderInfo(BaseModel):
    id: int
    name: str
    parent_id: int | None
    created_at: datetime
    demo: bool = Field(default=False, description="The folder demo datasets are added to.")


class DatasetFolderCreate(BaseModel):
    name: FolderName
    parent_id: int | None = None


class DatasetFolderRename(BaseModel):
    name: FolderName


class DatasetFolderParent(BaseModel):
    parent_id: int | None


class DatasetFolderChoice(BaseModel):
    folder_id: int | None


class CatalogueUpdate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None
    description: str | None = Field(default=None, max_length=1000)
    tags: list[str] | None = Field(default=None, max_length=20)


class ColumnStats(BaseModel):
    name: str
    type: str
    nulls: int
    distinct: int
    min: str | None
    max: str | None
    samples: list[str] = Field(default_factory=list, description="Up to three of the most common values, shortened.")
    average_length: float | None = Field(default=None, description="Average characters per value, for text columns.")


class SourceStats(BaseModel):
    rows: int
    sampled: int
    columns: list[ColumnStats]
    suggested_input: str | None = Field(default=None, description="The text column with the longest values.")
    suggested_label: str | None = Field(
        default=None, description="A short text column with a few distinct values, likely the answer."
    )


class DatasetChoice(BaseModel):
    dataset: str | None


class MappingUpdate(BaseModel):
    source_id: int | None = None
    source_ids: list[int] | None = Field(
        default=None,
        max_length=20,
        description="Several sources whose rows are combined by column name before the columns are picked.",
    )
    mapping: ColumnMapping | None = Field(
        default=None, description="Picked columns, filters and held-out rows, compiled into the dataset's SQL."
    )
    input_column: str | None = None
    label_column: str | None = None
    template: dict[str, str] | None = None
    skip_empty: bool = Field(
        default=False, description="Leave out rows whose answer column is empty, when columns are picked."
    )
    cleanup: Cleanup | None = Field(default=None, description=CLEANUP_HELP)
    sql: str | None = None
    sample: SampleRequest | None = None
    steps: list[DatasetStep] | None = Field(default=None, max_length=4, description=STEPS_HELP)
    recognisers: list[RecogniserInfo] | None = Field(default=None, max_length=20, description=RECOGNISERS_HELP)


CheckName = Literal["duplicates", "conflicts", "balance", "leakage", "length", "personal_data", "near_duplicates"]


class NamesChoiceInfo(BaseModel):
    name: str = Field(description="The spaCy pipeline, such as en_core_web_lg.")
    version: str
    size_bytes: int = Field(description="Its files on disk once downloaded.")
    recommended: bool
    downloaded: bool


class NamesJobInfo(BaseModel):
    id: int
    model: str
    status: str
    progress: float
    error: str | None


class NamesStatus(BaseModel):
    model: str | None = Field(
        description="The spaCy model Presidio finds names and places with; null when there is none, and then names "
        "and places are not found or scrubbed, while the patterns still run."
    )
    version: str | None = None
    path: str | None = Field(default=None, description="The model's folder.")
    source: Literal["download", "environment"] | None = Field(
        default=None, description="download: downloaded under Settings, Data; environment: MINIBRAIN_PII_MODEL."
    )
    off: bool = Field(description="MINIBRAIN_PII_MODEL=none turns names and places off.")
    environment: str | None = Field(
        default=None, description="What MINIBRAIN_PII_MODEL names when it picks the model; downloads are not used."
    )
    folder: str = Field(description="Where downloads go, and where a copied model goes on an air-gapped install.")
    offline: bool = Field(description="MINIBRAIN_OFFLINE=1: downloads are refused.")
    choices: list[NamesChoiceInfo]
    job: NamesJobInfo | None = Field(default=None, description="The newest download, while it runs or once it failed.")


class NamesModelDownload(BaseModel):
    model: Literal["en_core_web_lg", "en_core_web_sm"] = Field(
        description="en_core_web_lg finds the most names and is recommended; en_core_web_sm is small and misses more."
    )


class DataSettings(BaseModel):
    row_limit: int = Field(ge=100, le=50_000_000)
    keep_versions: int = Field(ge=0, le=1000)
    checks_off: list[CheckName] = Field(default_factory=list)
    majority_share: float = Field(default=0.9, ge=0.5, le=1.0)
    min_label_rows: int = Field(default=10, ge=1, le=100_000)
    upload_gib: int = Field(default=10, ge=1, le=100_000, description="The largest file one upload sends, in GiB.")
    locked: dict[str, str] = Field(default_factory=dict)
    long_tokens: int = Field(default=LONG_TOKENS, description="Inputs past this many tokens are long; not editable.")
    chars_per_token: int = Field(default=CHARS_PER_TOKEN, description="Characters a token, to estimate input length.")
    names: NamesStatus


class DataSettingsUpdate(BaseModel):
    row_limit: int | None = Field(default=None, ge=100, le=50_000_000)
    keep_versions: int | None = Field(default=None, ge=0, le=1000)
    checks_off: list[CheckName] | None = None
    majority_share: float | None = Field(default=None, ge=0.5, le=1.0)
    min_label_rows: int | None = Field(default=None, ge=1, le=100_000)
    upload_gib: int | None = Field(default=None, ge=1, le=100_000)


class DeviceTime(BaseModel):
    kind: Literal["gpu", "cpu"] = Field(description="gpu for any accelerator; cpu when training ran on the CPU.")
    devices: int = Field(description="Accelerators the training process used.")
    seconds: float = Field(description="Wall time the training process ran.")
    hours: float = Field(description="Device-hours: wall time times devices.")


class TrainedOn(BaseModel):
    base_model: str = Field(description="Key of the base model the version trained from.")
    base_model_name: str | None = None
    dataset: str | None = Field(default=None, description="Slug of the dataset the version trained on.")
    dataset_version: int | None = None


class ScoreReference(BaseModel):
    version: int
    score: float
    live: bool = Field(description="True for the live version; false for the v0 baseline.")


class JobInfo(BaseModel):
    id: int
    model: str | None
    model_name: str | None
    base_model: str | None = None
    version: int | None
    deleted: bool = False
    version_deleted: bool = False
    kind: str
    status: str
    progress: float
    error: str | None
    attempt: int
    max_attempts: int
    cancel_requested: bool
    pause_requested: bool = Field(default=False, description="Asked to pause; it stops after saving a checkpoint.")
    delete_requested: bool = Field(default=False, description="Asked to delete; it goes once it stops.")
    delete_refusal: str | None = Field(default=None, description="Why the job can't be deleted, if it can't.")
    retry_of: int | None
    created_at: datetime
    run_after: datetime
    started_at: datetime | None
    finished_at: datetime | None
    base_model_name: str | None = Field(default=None, description="The base model's display name, for base jobs.")
    publisher: str | None = Field(default=None, description="The base model's publisher, for base jobs.")
    variant: str | None = Field(default=None, description="The precision of the base variant a download fetches.")
    score: float | None = Field(default=None, description="Held-out score of the version the job made or scored.")
    method: str | None = Field(default=None, description="Training method: sft for supervised fine-tuning.")
    strategy: str | None = Field(default=None, description="lora or qlora once the run is planned.")
    rank: int | None = None
    fetched_from: Literal["hub", "storage"] | None = Field(
        default=None,
        description="Where a repair job fetches a base model's files: the hub, or the folder or bucket it came from.",
    )
    trained_on: TrainedOn | None = Field(default=None, description="Base model and dataset version, on job lists.")
    compared_with: ScoreReference | None = Field(
        default=None, description="Version the score is compared with: live, else v0; on job lists."
    )
    device_time: DeviceTime | None = Field(default=None, description="Device time of a finished run, on job lists.")
    eta_seconds: float | None = Field(default=None, description="Time left a running training run reports.")
    pool: str | None = Field(default=None, description="Pool the job ran in, or the pool a queued job waits for.")
    trace_id: str | None = Field(
        default=None, description="The trace id of the request that started the job, as in the JSON logs."
    )
    checkpoint_pool: str | None = Field(
        default=None, description="Pool of the machine that holds a paused, resumed or retrying run's checkpoint."
    )
    checkpoint_host: str | None = Field(
        default=None,
        description="Machine that holds a paused, resumed or retrying run's checkpoint; it runs only there, a retry "
        "until checkpoint_until.",
    )
    checkpoint_until: datetime | None = Field(
        default=None, description="When a retrying run stops waiting for its checkpoint's machine and may run anywhere."
    )


class JobPage(BaseModel):
    items: list[JobInfo]
    next_cursor: str | None
    total: int


class JobFacets(BaseModel):
    total: int
    statuses: dict[str, int]
    models: dict[str, int]
    kinds: dict[str, int] = {}
    methods: dict[str, int] = Field(default_factory=dict, description="Training jobs by method.")
    deleted_models: dict[str, str] = {}


class JobIds(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=1000)


class JobDeletion(JobIds):
    cancel_jobs: bool = Field(default=False, description="Cancel queued or running jobs first; they go once stopped.")


class JobActionResult(BaseModel):
    id: int
    done: bool
    status: str | None
    error: str | None = None
    reason: Literal["not_found", "in_use", "active", "state"] | None = None
    retry: JobInfo | None = None


class AttemptInfo(BaseModel):
    number: int
    worker: str
    outcome: str
    error: str | None
    retryable: bool | None
    log: str | None
    started_at: datetime
    finished_at: datetime | None


class TrainingSetup(BaseModel):
    method: str
    planned: bool = Field(description="Whether the settings are the worker's fitted plan or still the request.")
    strategy: str | None
    precision: str | None
    rank: int | None
    epochs: float | None
    learning_rate: float | None
    warmup: float | None
    scheduler: str | None
    batch: int | None
    seq_len: int | None
    max_rows: int | None
    examples: int | None
    held_out: int | None
    loss_rows: int | None = Field(
        description="Held-out rows the held-out loss is measured on; the final score uses every one."
    )
    changed: list[str]
    available_rows: int | None = Field(
        default=None, description="Training rows the run's dataset version offered, feedback rows included."
    )
    general_rows: int | None = Field(
        default=None, description="Of examples, the rows from the bundled general instruction mix."
    )


class JobSetup(BaseModel):
    dataset: str | None = None
    dataset_version: int | None = None
    dataset_rows: int | None = None
    version_kind: str | None = None
    base_model: str | None = None
    base_model_name: str | None = None
    variant: str | None = None
    revision: str | None = None
    size_bytes: int | None = None
    training: TrainingSetup | None = None


class WaitLine(BaseModel):
    before: str = Field(description="Text before the pool's name, or the whole line when it names no pool.")
    pool: str | None = Field(default=None, description="The pool the line is about.")
    after: str = Field(default="", description="Text after the pool's name.")


PoolState = Literal["next", "waits", "short", "closed", "offline"]


class PoolWait(BaseModel):
    pool: str
    machines: int = Field(description="Machines in the pool with an online worker that takes this kind of job.")
    free_bytes: int | None = Field(
        default=None, description="GPU memory free on the roomiest GPU there, beside live engines and running jobs."
    )
    needs_bytes: int | None = Field(
        default=None, description="GPU memory the job needs there: the training planner's smallest run or the base."
    )
    ahead: int = Field(description="Queued jobs the pool's workers take before this one.")
    state: PoolState = Field(
        description=(
            "next: it would start here next; waits: for a GPU or worker, or behind other jobs; short: no GPU has the "
            "memory it needs; closed: the pool is not used for this work; offline: no worker here takes it."
        )
    )
    reason: str = Field(description="Why the job waits in this pool, or that it would start here next.")


class JobWait(BaseModel):
    automatic: bool = Field(description="No pool was picked, so any pool that takes the job may run it.")
    line: WaitLine = Field(description="One line: where the job is closest to starting and why it waits.")
    pools: list[PoolWait] = Field(description="Each pool that could run the job; only the picked one when pinned.")


class JobDetail(JobInfo):
    attempts: list[AttemptInfo]
    result: dict[str, Any] | None
    outputs: dict[str, str]
    device: str | None = None
    fallback: str | None = Field(default=None, description="Why training left the Metal GPU for the CPU, if it did.")
    resumed_from: int | None = Field(
        default=None, description="The checkpoint step the current attempt resumed training from, if it resumed."
    )
    host: str | None = None
    live: bool = False
    setup: JobSetup | None = None
    rebase: int | None = Field(default=None, description="The rebase whose rebuild this job is part of.")
    wait: JobWait | None = Field(default=None, description="Where a queued job can start and why it waits.")


class MemoryPoint(BaseModel):
    at: datetime
    used_bytes: int


class RunMemory(BaseModel):
    used_bytes: int | None = Field(
        description=(
            "Measured now by the machine on the fullest GPU the run holds, less what others hold there; the plan is "
            "per GPU too."
        )
    )
    peak_bytes: int | None = Field(description="The highest measure in the history.")
    others_bytes: int = Field(description="Memory live models and other jobs hold on the same GPUs, taken off.")
    over: bool = Field(description="The run uses more memory now than the planner estimated.")
    history: list[MemoryPoint] = Field(description="The machine's measures since the attempt started, last hour.")


class JobUsage(BaseModel):
    pool: str | None
    host: str | None
    gpus: list[int] = Field(description="Indexes of the GPUs the run holds on its machine.")
    kind: Literal["gpu", "cpu"] = Field(description="gpu for any accelerator; cpu when training runs on the CPU.")
    devices: int = Field(description="Accelerators the training process uses.")
    running: bool
    elapsed_seconds: float = Field(description="Time the run has held its devices: every attempt, pauses left out.")
    eta_seconds: float | None = Field(description="Time left from the step rate, while it trains.")
    finishes_at: datetime | None = Field(description="When it should finish at the current step rate.")
    device_hours: float = Field(description="Elapsed time times devices.")
    estimated_device_hours: float | None = Field(description="Device-hours once it finishes, at the step rate.")
    hourly_price: float | None = Field(description="The pool's price per GPU-hour from Settings, if set.")
    currency: str | None
    cost: float | None = Field(description="Device-hours times the hourly price; none without a price.")
    estimated_cost: float | None = Field(description="Estimated device-hours times the hourly price.")
    planned_bytes: int | None = Field(description="The training planner's estimated peak memory for this run.")
    memory: RunMemory | None = Field(description="GPU memory against the plan, while it trains on GPUs it holds.")


class JobEventInfo(BaseModel):
    id: int
    attempt: int
    kind: str
    source: Literal["minibrain", "library", "system"]
    level: Literal["debug", "info", "warning", "error"]
    name: str | None
    message: str
    data: dict[str, Any] | None
    at: datetime


class TrainPoint(BaseModel):
    step: int
    epoch: float | None = None
    loss: float | None = None
    learning_rate: float | None = None
    grad_norm: float | None = None
    tokens_per_second: float | None = None
    memory_bytes: int | None = None
    elapsed_seconds: float | None = None


class EvalPoint(BaseModel):
    step: int
    eval_loss: float


class TrainingCurve(BaseModel):
    points: list[TrainPoint]
    evals: list[EvalPoint]


class TrainingMetrics(TrainingCurve):
    step: int | None
    steps: int | None
    epoch: float | None
    eta_seconds: float | None
    tokens_per_second: float | None
    memory_bytes: int | None
    rising_from: int | None


class PreviousTraining(TrainingCurve):
    job_id: int
    version: int
    same_data: bool


class ComparableRun(BaseModel):
    version: int
    live: bool


class TransferMetrics(BaseModel):
    bytes: int
    total: int
    bytes_per_second: float | None
    file: str | None


class CountedMetrics(BaseModel):
    done: int
    total: int


class JobMetrics(BaseModel):
    training: TrainingMetrics | None = None
    previous: PreviousTraining | None = None
    comparable: list[ComparableRun] = []
    transfer: TransferMetrics | None = None
    counted: CountedMetrics | None = None


class ScoreInfo(BaseModel):
    grader: str
    version: int
    metric: str
    value: float


class LabelScoreInfo(BaseModel):
    label: str
    support: int
    predicted: int
    correct: int
    precision: float | None
    recall: float | None
    f1: float | None


class ConfusionInfo(BaseModel):
    gold: str
    predicted: str | None
    count: int


class FieldScoreInfo(BaseModel):
    field: str
    accuracy: float


class SplitScore(BaseModel):
    examples: int
    invalid_rate: float
    scores: list[ScoreInfo]
    labels: list[LabelScoreInfo] = Field(default_factory=list)
    confusion: list[ConfusionInfo] = Field(default_factory=list)
    fields: list[FieldScoreInfo] = Field(default_factory=list)
    fields_all_right: float | None = Field(default=None, description="Share of rows with every field right.")
    judge_pending: int = 0


class EvalCost(BaseModel):
    source: Literal["device_time"]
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


class HeadlineSide(BaseModel):
    name: str = Field(description="v0, v3 or the reference model's name.")
    score: float
    per_1m: float | None = Field(description="Cost per 1M tokens, prompt and output: priced GPU time or list price.")
    currency: str | None
    device_seconds_per_1m: float | None = Field(description="GPU time per 1M tokens; local versions only.")
    device: str | None
    latency_p50_ms: float | None
    latency_p95_ms: float | None


class HeadlineInfo(BaseModel):
    number: int
    metric: str
    score: float
    target: float | None = Field(description="The model's target on the main metric, if one is set.")
    meets_target: bool | None
    no_training_needed: bool = Field(description="A prompt-only version meets the target, so training is not needed.")
    version: HeadlineSide
    live: HeadlineSide | None = Field(description="The live version, when another version is live and scored.")
    baseline: HeadlineSide | None = Field(description="Version 0, when this is another version and v0 is scored.")
    reference: HeadlineSide | None = Field(description="The best-scoring reference model on the same metric.")
    text: str = Field(
        description="The result in one line: against the target, the live version (or v0) and the reference model."
    )


class GoldenSetRef(BaseModel):
    number: int = Field(description="The golden set's version, counted per model.")
    examples: int


class Mistake(BaseModel):
    input: str
    gold: str
    output: str


class PackedFileInfo(BaseModel):
    path: str
    size: int
    sha256: str


class VersionFiles(BaseModel):
    number: int
    artifact_id: str | None = Field(description="SHA-256 of the packed adapter; none for a prompt-only version.")
    size: int | None
    files: list[PackedFileInfo]


class ExportRequest(BaseModel):
    format: Literal["safetensors"] = Field(
        default="safetensors", description="safetensors: the base with the adapter merged into its weights."
    )


class ExportInfo(BaseModel):
    format: str
    state: Literal["queued", "running", "ready", "failed", "cancelled"]
    progress: float | None = Field(description="Share done while the export job runs, from 0 to 1.")
    job_id: int | None
    error: str | None
    artifact_id: str | None = Field(description="SHA-256 of the tar archive; download it from /api/artifacts/{id}.")
    filename: str | None = Field(description="Name the archive downloads as.")
    size: int | None = Field(description="Bytes of the archive.")
    files: list[PackedFileInfo] = Field(description="Each file in the archive with its SHA-256, as in SHA256SUMS.")
    base_hash: str = Field(description="Content hash of the base model files the adapter was merged onto.")
    requested_by: str
    created_at: datetime
    finished_at: datetime | None


class VersionOrigin(BaseModel):
    slug: str
    name: str
    number: int
    job: int | None = None


GeneralState = Literal["scored", "queued", "running", "failed", "none"]


class GeneralSuiteScore(BaseModel):
    key: str
    label: str
    source: str
    licence: str
    rows: int
    score: float | None
    base_score: float | None


class GeneralAbilityInfo(BaseModel):
    state: GeneralState = Field(description="Where the version's general ability run stands.")
    score: float | None = Field(description="Share of the general set it gets right, the mean of the three suites.")
    base_score: float | None = Field(description="The same for its base, scored on v0 or another prompt-only version.")
    change: float | None = Field(description="score minus base_score.")
    warning: bool = Field(description="True when the drop from the base is past the threshold.")
    threshold: float = Field(description="The drop that warns: the deploy rule's, or 0.05 when the rule has none.")
    stale: bool = Field(description="Scored on another release's general set; score it again to compare.")
    job_id: int | None = None
    slow_here: bool = Field(
        default=False,
        description="No machine has a GPU: a run takes hours on the CPU, so it starts only when asked.",
    )
    suites: list[GeneralSuiteScore]


class VersionInfo(BaseModel):
    number: int
    kind: str
    status: str
    current: bool
    dataset_version_hash: str | None
    dataset_version_id: int | None
    dataset_slug: str | None = None
    dataset_version_number: int | None = None
    dataset_version_rows: int = 0
    dataset_version_feedback_rows: int = 0
    recipe: dict[str, Any]
    golden: SplitScore | None
    held_out: SplitScore | None
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    prompt_tokens: float | None
    cost: EvalCost | None = None
    mistakes: list[Mistake]
    job: JobInfo | None
    run: JobInfo | None = Field(
        default=None,
        description="The job that made the version: its training run, or its scoring for a prompt-only version.",
    )
    created_at: datetime
    contract: ContractInfo
    contract_number: int
    instructions: str
    shots: int = 0
    graders: list[GraderConfig]
    main_metric: str | None
    score: float | None
    promotion: DecisionInfo | None = None
    live_at: datetime | None = None
    view: str | None = None
    duplicated_from: VersionOrigin | None = None
    from_version: int | None = Field(default=None, description="The version whose settings this run started from.")
    device_time: DeviceTime | None = Field(default=None, description="Device time its training run took.")
    base_model: str = Field(default="", description="The base the version was made on and runs on.")
    base_refusal: str | None = Field(
        default=None, description="Why the version can't be deployed: it was made on a base the model has left."
    )
    note: str | None = Field(default=None, description="One line on why this version exists.")
    method: str | None = Field(
        default=None, description="How a trained version learned; null for a prompt-only version."
    )
    method_label: str | None = Field(default=None, description="The method in words, as the UI shows it.")
    general: GeneralAbilityInfo | None = Field(
        default=None, description="General ability on the fixed general set, against its base."
    )
    golden_set: GoldenSetRef | None = Field(default=None, description="The golden set this version was scored on.")
    headline: HeadlineInfo | None = Field(
        default=None, description="The result against the target, version 0 and the best reference model."
    )


TeardownKindName = Literal["delete", "undeploy"]
TeardownState = Literal["running", "failed"]


class VersionNoteEdit(BaseModel):
    note: str = Field(max_length=NOTE_LENGTH, description="One line on why this version exists; empty clears it.")


class TeardownInfo(BaseModel):
    kind: TeardownKindName
    state: TeardownState
    label: str
    detail: str
    error: str | None = None
    started_by: str
    started_at: datetime
    waiting: list[str] = Field(default_factory=list)
    models: list[str] = Field(default_factory=list)
    added: list[str] = Field(default_factory=list)
    jobs: list[int] = Field(default_factory=list)
    part_of: str | None = None
    cascade: bool = False
    undeploy: bool = False


class ModelSummary(BaseModel):
    slug: str
    name: str
    preset: str
    base_model: str
    current_version: int | None
    deployed: bool = False
    main_metric: str | None = None
    current_score: float | None
    versions: int
    active_jobs: int
    avatar: ModelAvatar | None = None


class RequestBodiesInfo(BaseModel):
    kept: bool
    locked: bool
    source: str


class RequestBodiesUpdate(BaseModel):
    kept: bool


class OutputSuggestion(BaseModel):
    contract: ContractInfo
    basis: str = Field(description="Why this output fits the dataset's answers.")
    preset: PresetKey = Field(description="The preset that gives this output.")


class LabelProposal(BaseModel):
    dataset_version_id: int
    dataset_version_number: int | None
    labels: list[str]


class LabelDismissal(BaseModel):
    dataset_version_id: int


class BaseTargetInfo(BaseModel):
    key: str = Field(description="The base's key, or the key it gets once downloaded.")
    name: str
    catalog_id: str
    variant_id: str
    size_bytes: int
    installed: bool = Field(description="On this install, or downloading or importing.")


class ServeOnlyInfo(BaseModel):
    format: str = Field(description="The quantized format, such as GGUF, AWQ or FP8.")
    reason: str = Field(description="Why Train is off and what to switch to.")
    switch_to: BaseTargetInfo | None = Field(description="The catalogue's full-precision variant of the base.")


class ModelDetail(ModelSummary):
    kind: Literal["custom"]
    source: SourceInfo | None
    mapping: MappingInfo
    dataset: str | None = None
    dataset_name: str | None = None
    dataset_demo: bool = Field(default=False, description="The dataset is bundled demo data.")
    dataset_version: DatasetVersionInfo | None
    dataset_lock: str | None = Field(
        default=None, description="Why the dataset cannot change now: a training or scoring job is queued or running."
    )
    changed: ChangeInfo | None = None
    serve_only: ServeOnlyInfo | None = None
    models: list[str]
    request_bodies: RequestBodiesInfo
    teardown: TeardownInfo | None = None
    contract: ContractInfo
    contract_number: int
    instructions: str
    default_instructions: str
    trained_instructions: str = Field(description="The preset's instructions for trained versions")
    graders: list[GraderConfig]
    graders_default: bool
    judge: JudgeInfo
    safety: ModelSafety
    promotion: PromotionInfo
    went_live: bool = False
    label_proposal: LabelProposal | None = None
    database: SqlDatabaseInfo | None = None


class DemoModelDetail(ModelDetail):
    base_name: str
    download_bytes: int | None


class DemoDataRequest(BaseModel):
    datasets: bool = Field(
        default=True,
        description="The small demo sources and datasets, in the Demo folder, and the demo documents for an index.",
    )
    large: bool = Field(default=False, description="The large demo sets built on this install, as sources only.")
    model: bool = Field(
        default=False,
        description="The demo model: a classifier on Demo travel intents, on the demo base. When the base is not on "
        "this install, only an admin's call adds it, downloading the base first, which needs accept_license.",
    )
    accept_license: bool = Field(default=False, description="Accepts the demo base's licence for this install.")


class DemoDataAdded(BaseModel):
    datasets: list[str] = Field(description="The demo datasets asked for, by name, added now or already here.")
    sources: list[str] = Field(description="The demo sources asked for, by name, added now or already here.")
    model: DemoModelDetail | None = Field(default=None, description="The demo model, when asked for.")


RUN_NAME = r"^[A-Za-z0-9_.:-]+$"


class QueryRun(BaseModel):
    sql: str = Field(min_length=1)
    run: str | None = Field(
        default=None,
        max_length=64,
        pattern=RUN_NAME,
        description="Names this run: a newer run with the same name, or DELETE /api/query/runs/{run}, stops it.",
    )


class QueryShapeRequest(QueryRun):
    recognisers: list[RecogniserInfo] = Field(
        default_factory=list, max_length=20, description="Patterns for internal IDs the personal-data check finds."
    )


class QueryRequest(QueryRun):
    rows: int = Field(default=50, ge=1, le=500, description="The most rows to return.")


class TranscriptsRequest(QueryRun):
    steps: list[DatasetStep] = Field(default_factory=list, max_length=4, description=STEPS_HELP)
    recognisers: list[RecogniserInfo] = Field(default_factory=list, max_length=20)
    preset: str | None = Field(default=None, description="Show the system prompt this preset trains with.")
    model: str | None = Field(
        default=None, description="Show the system prompt this model trains with; wins over preset."
    )


class QueryResponse(BaseModel):
    columns: list[str]
    types: list[str]
    rows: list[list[str | None]]


class QualityInfo(BaseModel):
    rows: int
    empty: int
    duplicates: int
    labels: int
    smallest_label: int
    largest_label: int
    mean_input_chars: float


class ChatMessage(BaseModel):
    role: str
    content: str


class PreviewRow(BaseModel):
    input: str | None
    label: str | None


class LabelCount(BaseModel):
    label: str
    rows: int


class TranscriptInfo(BaseModel):
    messages: list[ChatMessage]
    changed_by: list[StepName] = Field(default_factory=list, description="The built-in steps that changed it.")


class TranscriptsInfo(BaseModel):
    rows: int = Field(description="Rows read from the start of the query or version.")
    preset: str
    model: str | None = None
    system: str = Field(description="The system prompt training puts first.")
    steps: list[AppliedStepInfo] = Field(default_factory=list, description="What each step did to the rows read.")
    transcripts: list[TranscriptInfo]


class PreviewResponse(BaseModel):
    rows: list[PreviewRow]
    quality: QualityInfo
    labels: list[str]
    label_counts: list[LabelCount]
    example: list[ChatMessage]


class QueryShapeInfo(BaseModel):
    rows: int
    missing: list[Literal["input", "label"]]
    quality: QualityInfo | None
    largest_share: float | None
    checks: list[CheckInfo] | None
    example: list[ChatMessage]
    checked: int | None = Field(
        default=None, description="Rows the quick checks read: every row, or a random sample of a larger result."
    )


class DatasetVersionRows(BaseModel):
    columns: list[ColumnInfo]
    rows: list[PreviewRow]
    total: int
    offset: int
    example: list[ChatMessage]


class DatasetVersionStats(BaseModel):
    quality: QualityInfo
    label_counts: list[LabelCount]


class DatasetVersionIntegrity(BaseModel):
    artifact: str = Field(description="SHA-256 of the version's rows: the file's ID in storage.")
    intact: bool = Field(description="Whether the file in storage matches its SHA-256.")
    detail: str = Field(description="What the check found, and for a damaged file whether repair can rebuild it.")
    repaired: bool = Field(default=False, description="True when this call saved the file again from its sources.")
    repairable: bool = Field(default=False, description="True when the file is damaged and repair can rebuild it.")


class DamagedArtifactInfo(BaseModel):
    detail: str
    artifact: str = Field(description="SHA-256 of the file that failed its check.")
    repair: str | None = Field(description="The API path that repairs it, when there is one.")


class ExampleInfo(BaseModel):
    input: str
    expected: str


class TrainingSettings(BaseModel):
    method: TrainingMethod = Field(
        default="sft",
        description=(
            "How the version learns: sft trains a LoRA adapter on the examples, full updates every weight, dpo "
            "learns from preference pairs out of accepted feedback, grpo samples answers and rewards them with the "
            "model's graders."
        ),
    )
    start_version: int | None = Field(
        default=None,
        ge=1,
        description="DPO and GRPO only: a trained adapter version to continue from instead of the base.",
    )
    generations: int | None = Field(
        default=None, ge=2, le=16, description="GRPO only: answers sampled per prompt (2, 4, 8 or 16)."
    )
    strategy: Literal["lora", "qlora", "full"] | None = None
    checkpointing: bool | None = None
    micro_batch: int | None = Field(default=None, ge=1, le=64)
    seq_len: int | None = Field(default=None, ge=32, le=1_048_576)
    rank: int | None = Field(default=None, ge=1, le=MAX_RANK)
    learning_rate: float | None = Field(default=None, gt=0, le=0.01)
    warmup: float | None = Field(
        default=None, ge=0, le=0.5, description="Share of the optimiser steps that ramp the learning rate up from 0."
    )
    scheduler: Literal["cosine", "linear", "constant"] | None = Field(
        default=None, description="How the learning rate changes after warmup."
    )
    dropout: float | None = Field(default=None, ge=0, le=0.3, description="LoRA dropout on the adapter's input.")
    weight_decay: float | None = Field(
        default=None, ge=0, le=0.2, description="Pulls the adapter's weights toward zero each optimiser step."
    )
    epochs: float | None = Field(default=None, gt=0, le=10)
    max_rows: int | None = Field(default=None, ge=10)
    alpha: int | None = Field(default=None, ge=1, le=512)
    grad_accum: int | None = Field(default=None, ge=1, le=256)
    eval_every: int | None = Field(
        default=None, ge=1, le=100_000, description="Score the held-out rows every this many optimiser steps."
    )
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)
    general_share: float | None = Field(
        default=None,
        ge=0,
        le=MOST_SHARE,
        description=(
            "SFT and full fine-tuning: the share of the rows trained on that come from the bundled general "
            "instruction mix, so the model keeps its general chat; 0 turns it off. DPO and GRPO ignore it."
        ),
    )
    machine: str | None = Field(default=None, description="Plan for this training machine, by name.")
    pool: str | None = Field(default=None, description="Plan within this pool; the job runs only on its workers.")


class VersionCreate(TrainingSettings):
    kind: Literal["prompt", "lora"]
    dataset_version_id: int | None = None
    breaking: bool = False
    from_version: int | None = Field(
        default=None, ge=0, description="The version whose settings this run started from, if any."
    )
    instructions: str | None = Field(
        default=None,
        max_length=32000,
        description="New model instructions saved with this version; empty restores the preset's default.",
    )


class TrainingPlanQuery(TrainingSettings):
    dataset_version_id: int | None = None


class TrainingOptionInfo(BaseModel):
    strategy: str
    label: str
    checkpointing: bool
    micro_batch: int
    grad_accum: int
    device: str
    precision: str
    optimizer: str
    peak_bytes: int
    available_bytes: int | None
    fits: bool
    supported: bool
    reason: str | None
    parts: dict[str, int]
    devices: int = Field(
        default=1,
        description=(
            "GPUs of one machine it trains on, sharded with FSDP, in beta, when more than 1; peak_bytes is per GPU."
        ),
    )


class TrainingDefaults(BaseModel):
    strategy: str | None
    checkpointing: bool | None
    micro_batch: int | None
    seq_len: int
    rank: int
    learning_rate: float
    warmup: float
    scheduler: str
    dropout: float
    weight_decay: float
    epochs: float
    max_rows: int
    alpha: int
    grad_accum: int | None
    eval_every: int | None
    seed: int
    general_share: float


class ServedModel(BaseModel):
    model: str
    name: str
    version: int | None
    adapter_bytes: int | None


class LiveEngineInfo(BaseModel):
    engine: str = Field(description="The engine's key: the base it loads, or model@version for full weights.")
    held_bytes: int = Field(description="GPU memory the engine holds on that GPU.")
    serves: list[ServedModel] = Field(description="The live models it serves.")


class LiveModelsInfo(BaseModel):
    held_bytes: int = Field(description="GPU memory live engines hold on the GPU the run would use.")
    room_bytes: int = Field(description="GPU memory the run gets beside them.")
    beside: Literal["fits", "replans", "waits"] = Field(
        description=(
            "fits: the plan runs beside them; replans: the job plans again in room_bytes and runs slower; waits: the "
            "job waits until they stop serving."
        )
    )
    engines: list[LiveEngineInfo]


class MachinePlanInfo(BaseModel):
    name: str
    pool: str
    pool_label: str
    pool_description: str | None = Field(default=None, description="The pool's description; null when none.")
    kind: str
    memory_label: str
    available_bytes: int | None
    fits: bool
    chosen: TrainingOptionInfo | None
    smallest: TrainingOptionInfo | None
    reason: str | None
    minutes: float | None
    steps: int | None
    picked: bool
    live_models: LiveModelsInfo | None = Field(
        default=None,
        description=(
            "Live models whose engines hold memory on the NVIDIA GPU this run would use; null when none do, and on "
            "machines without NVIDIA GPUs."
        ),
    )


class QueuedJobInfo(BaseModel):
    job_id: int
    model: str | None
    model_name: str | None
    version: int | None
    status: str
    progress: float


class TrainingQueueInfo(BaseModel):
    ahead: int
    running: int
    jobs: list[QueuedJobInfo]


class ClosedPoolInfo(BaseModel):
    name: str
    label: str
    description: str | None = None
    reason: str


class TrainingPlanInfo(BaseModel):
    level: Literal["fits", "insufficient", "unknown"]
    basis: str
    note: str | None
    machine: str | None
    memory_label: str | None
    chosen: TrainingOptionInfo | None
    options: list[TrainingOptionInfo]
    rows: int
    general_rows: int = Field(
        default=0, description="Of rows, those sampled from the general instruction mix; the rest are the dataset's."
    )
    seq_len: int
    longest_tokens: int
    context: int | None
    overrides: list[str]
    defaults: TrainingDefaults
    minutes: float | None = Field(description="Estimated minutes for the chosen plan, setup and scoring included.")
    steps: int | None
    warmup_steps: int | None
    grad_accum: int | None
    held_out_rows: int
    loss_rows: int = Field(description="Held-out rows the held-out loss is measured on during training.")
    machines: list[MachinePlanInfo]
    closed_pools: list[ClosedPoolInfo] = Field(
        default=[], description="Pools with training machines that are not used for training, and why."
    )
    queue: TrainingQueueInfo
    method: str = "sft"
    method_facts: "MethodFacts | None" = Field(
        default=None, description="What the method trains on and what it costs, beyond the memory plan."
    )


class StartOption(BaseModel):
    number: int
    method: str
    label: str


class MethodFacts(BaseModel):
    pairs: int | None = Field(default=None, description="DPO: preference pairs from accepted feedback.")
    min_pairs: int | None = Field(default=None, description="DPO: the fewest pairs a run takes.")
    rewards: list[str] = Field(default=[], description="GRPO: the graders that score each sampled answer.")
    generations: int | None = Field(default=None, description="GRPO: answers sampled per prompt.")
    completion_tokens: int | None = Field(default=None, description="GRPO: the longest sampled answer, in tokens.")
    judge: str | None = Field(default=None, description="GRPO: the judge model loaded beside the model, if any.")
    starts: list[StartOption] = Field(default=[], description="DPO and GRPO: trained versions a run can continue.")
    start_version: int | None = None
    refusal: str | None = Field(default=None, description="Why this method cannot run on this model now.")


class PreferencePairs(BaseModel):
    pairs: int
    min_pairs: int
    feedback: int = Field(description="Accepted feedback rows on training inputs.")
    refusal: str | None


class ReservedNameInfo(BaseModel):
    name: str
    kind: Literal["custom", "base"]
    model_name: str
    deleted_at: datetime
    deleted_by: str
    message: str


class NameSuggestion(BaseModel):
    name: str
    api_name: str
    reserved: ReservedNameInfo | None = None


class GraderKindInfo(BaseModel):
    name: str
    label: str
    description: str
    contracts: list[str]
    metrics: list[str]
    presets: list[str] = Field(default_factory=list, description="The presets it is offered for; empty for any.")


class PresetInfo(BaseModel):
    key: PresetKey
    label: str
    noun: str
    hint: str
    contract: Literal["labels", "choose", "text", "json"]
    mapping: dict[str, str]
    prompts: dict[str, str]
    graders: dict[str, list[GraderConfig]]
    rubric: str | None
    expected: Literal["data"]
    checks: list[str]
    promotion: PromotionInfo
    view: str | None
    answer_tokens: int


class PlannedPresetInfo(BaseModel):
    key: str
    label: str
    hint: str


class PresetsResponse(BaseModel):
    presets: list[PresetInfo]
    planned: list[PlannedPresetInfo]
    graders: list[GraderKindInfo]


class TurnInfo(BaseModel):
    role: str
    content: str


class FieldAnswer(BaseModel):
    field: str
    expected: str | None = Field(description="The expected value as JSON text; null when it is missing or null.")
    answer: str | None = Field(description="The answer's value as JSON text; null when it is missing or null.")
    right: bool


class QueryRunInfo(BaseModel):
    rows: int
    columns: int
    truncated: bool = Field(description="More rows than the row limit; only the first ones were read.")
    error: str | None
    seconds: float


class SqlAnswer(BaseModel):
    matched: bool
    expected: QueryRunInfo
    answer: QueryRunInfo
    note: str | None = Field(description="Why the rows could not be matched, when it is not the answer's error.")


class AnswerSource(BaseModel):
    number: int = Field(description="The number the answer cites it by, as [1].")
    title: str
    document: str
    chunk: int
    page: int | None = Field(default=None, description="The PDF page the chunk is on; null for other documents.")
    text: str
    score: float
    cited: bool = Field(description="The answer cites it.")
    supports: bool | None = Field(description="Its words back the sentences citing it; null when it is not cited.")


class AnswerSide(BaseModel):
    answer: str
    scores: dict[str, float]
    reason: str | None
    fields: list[FieldAnswer] = Field(default_factory=list, description="Per field, for a JSON answer.")
    sql: SqlAnswer | None = Field(default=None, description="Both queries' runs, for a Text-to-SQL answer.")
    sources: list[AnswerSource] = Field(
        default_factory=list,
        description="The sources the question was answered with: the passages its message carried, or the index "
        "chunks of a model with an index.",
    )


class ExampleAnswer(BaseModel):
    messages: list[TurnInfo]
    expected: str
    version: AnswerSide
    live: AnswerSide | None
    worse: bool | None


class VersionAnswers(BaseModel):
    number: int
    live: int | None
    metric: str | None
    examples: list[ExampleAnswer]


class PassageTitle(BaseModel):
    title: str
    passages: int = Field(description="Passages with this title in the rows read.")


class PromptLayoutChange(BaseModel):
    number: int = Field(description="The earlier version compared with.")
    parts: list[Literal["message", "system", "shots", "passages"]] = Field(
        description="What differs: the user message's layout, the system prompt, the example conversations, or "
        "passages, when the earlier version's data carried none."
    )


class PromptLayout(BaseModel):
    number: int
    passages: bool = Field(description="The version's data carries passages laid out as numbered sources.")
    system: str | None = Field(
        default=None, description="The system prompt it was trained and scored with; minibrain adds it to each call."
    )
    shots: int = Field(
        default=0, description="Example conversations a prompt-only version reads between the system prompt and yours."
    )
    message: str | None = Field(
        default=None, description="The user message as it was laid out in training, with placeholders."
    )
    fewest: int | None = Field(default=None, description="Fewest passages one message carried, in the rows read.")
    most: int | None = Field(default=None, description="Most passages one message carried, in the rows read.")
    titles: list[PassageTitle] = Field(
        default_factory=list, description="The commonest passage titles, for callers who may read rows."
    )
    request: dict[str, Any] | None = Field(
        default=None, description="A POST /v1/chat/completions body that sends passages the same way."
    )
    changed: PromptLayoutChange | None = Field(
        default=None, description="How the layout differs from the version before, when it does."
    )


class AnswerChecks(BaseModel):
    dataset_version_number: int | None = Field(description="The dataset version checked, the model's latest.")
    rows: int = Field(description="Rows whose expected answers were checked.")
    checks: list[CheckInfo] = Field(description="What the preset checks in the expected answers, for its contract.")


class ModelRef(BaseModel):
    kind: Literal["custom", "base", "route"] = Field(
        description="custom or base for a model, route for an upstream route."
    )
    key: str


class KeyModel(ModelRef):
    name: str


class KeyScopeUpdate(BaseModel):
    all_models: bool = Field(
        default=False,
        description="Every model, including ones added later. Admins, or a Builder for a key expiring within 90 days.",
    )
    models: list[ModelRef] = Field(default_factory=list, description="The models the key calls, unless all_models.")

    @model_validator(mode="after")
    def one_scope(self) -> "KeyScopeUpdate":
        if self.all_models and self.models:
            raise ValueError("pick models or all models, not both")
        if not self.all_models and not self.models:
            raise ValueError("pick at least one model, or all models")
        return self


KEY_ROLE_HELP = (
    "MCP and management API access as the key's creator, with this role or the creator's own if lower. "
    "Admins, or a Builder for a key that expires within 90 days; null for a key that calls models on /v1 only."
)
KeyRole = Literal["viewer", "builder"]


AccessGroup = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ACCESS_GROUPS_HELP = (
    "The access groups the key reads in a model's index: documents with no access group, and documents in one of "
    "these. Empty reads only documents with no access group. A non-admin gives a key only groups they are in."
)
ALL_DOCUMENTS_HELP = "Every document in every index, whatever its access groups. Admins only."


class KeyDocuments(BaseModel):
    all_documents: bool = Field(default=False, description=ALL_DOCUMENTS_HELP)
    access_groups: list[AccessGroup] = Field(default_factory=list, max_length=50, description=ACCESS_GROUPS_HELP)


class KeyCreate(KeyScopeUpdate):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    expires_in_days: int | None = Field(
        default=None, ge=1, le=3650, description="Days until the key expires; the install's policy when left out."
    )
    role: KeyRole | None = Field(default=None, description=KEY_ROLE_HELP)
    all_documents: bool = Field(default=False, description=ALL_DOCUMENTS_HELP)
    access_groups: list[AccessGroup] = Field(default_factory=list, max_length=50, description=ACCESS_GROUPS_HELP)


class KeyExpiry(BaseModel):
    max_days: int | None = Field(description="New keys expire within this many days; null when they need not.")


KeyStatus = Literal["active", "expired", "no_access"]


class KeyInfo(BaseModel):
    id: int
    name: str
    prefix: str
    created_at: datetime
    created_by: str | None
    last_used_at: datetime | None
    expires_at: datetime | None
    all_models: bool
    models: list[KeyModel]
    status: KeyStatus
    role: Role | None = Field(default=None, description=KEY_ROLE_HELP)
    all_documents: bool = Field(default=False, description=ALL_DOCUMENTS_HELP)
    access_groups: list[str] = Field(default_factory=list, description=ACCESS_GROUPS_HELP)


class KeyCreated(KeyInfo):
    secret: str


class SystemInfo(BaseModel):
    jobs: dict[str, int]
    loops: Literal["single", "leader", "standby"]


class StorageSettings(BaseModel):
    kind: Literal["local", "s3"]
    endpoint: str
    bucket: str
    prefix: str
    region: str
    access_key: str
    secret_set: bool
    secret_from_environment: bool
    secret_reference: str | None = None
    locked: str | None = None
    location: str


class StorageUpdate(BaseModel):
    kind: Literal["local", "s3"]
    endpoint: str = Field(default="", max_length=2048)
    bucket: str = Field(default="", max_length=255)
    prefix: str = Field(default="minibrain", max_length=1024)
    region: str = Field(default="", max_length=64)
    access_key: str = Field(default="", max_length=256)
    secret: str | None = Field(default=None, max_length=1024)


class StorageCheck(BaseModel):
    ok: bool
    message: str


class StoreInfo(BaseModel):
    name: str
    kind: Literal["sqlite", "postgres", "folder", "s3"]
    location: str
    used_bytes: int | None
    free_bytes: int | None
    total_bytes: int | None
    disk: str | None = Field(default=None, description="Stores on the same physical disk share this id.")
    mount: str | None = Field(default=None, description="Mount point of the disk that holds the store.")


UsageKind = Literal["bases", "adapters", "datasets", "uploads", "jobs", "database"]


class UsageRef(BaseModel):
    key: str
    name: str


class UsageItem(BaseModel):
    key: str
    name: str
    size_bytes: int
    count: int | None = Field(default=None, description="Versions of an adapter or dataset; attempts of a job.")
    exports: int = Field(default=0, description="Merged exports kept for a model's versions.")
    used_by: list[UsageRef] = Field(default_factory=list, description="Models built on a base model.")
    checks: bool = Field(default=False, description="A base model that judges or checks safety.")
    deployed: bool = False
    finished_at: datetime | None = None


class UsageGroup(BaseModel):
    kind: UsageKind
    size_bytes: int
    count: int = Field(description="Items in the group; items lists the largest of them.")
    items: list[UsageItem]


FreeUpKind = Literal["base", "dataset", "source", "job_logs"]


class FreeUpItem(BaseModel):
    kind: FreeUpKind
    key: str
    name: str
    size_bytes: int
    count: int = Field(default=1, description="Dataset versions, or jobs whose logs could go.")
    days: int | None = Field(default=None, description="For job logs: finished more than this many days ago.")


class InfrastructureInfo(BaseModel):
    setup: Literal["one_machine", "remote_gpus", "distributed"]
    host: str
    home: str
    web: str
    stores: list[StoreInfo]
    usage: list[UsageGroup]
    free_up: list[FreeUpItem]
    job_log_days: int


class JobLogSettings(BaseModel):
    days: int = Field(ge=0, le=3650, description="Keep finished jobs' logs and checkpoints this long; 0 keeps them.")


class JobLogPurge(BaseModel):
    older_than_days: int = Field(ge=1, le=3650)


class JobLogPurged(BaseModel):
    jobs: int
    size_bytes: int


AvailabilityState = Literal["available", "downloading", "importing", "missing", "not_downloaded", "none"]
ActivityState = Literal["running", "queued", "paused", "failed", "ready", "needs_examples", "idle"]
DeploymentState = Literal["running", "starting", "unhealthy", "stopping", "stop_failed", "not_deployed", "unloaded"]


class Availability(BaseModel):
    state: AvailabilityState
    progress: float | None = None
    job_id: int | None = None


class Activity(BaseModel):
    state: ActivityState
    label: str
    kind: str | None = None
    version: int | None = None
    progress: float | None = None
    job_id: int | None = None


EngineFailureReason = Literal[
    "no_memory",
    "weights_missing",
    "fetch_failed",
    "disk_full",
    "port_in_use",
    "cant_run",
    "start_timeout",
    "unresponsive",
    "killed",
    "crashed",
]


class EngineLogLine(BaseModel):
    at: datetime | None = Field(description="When the engine printed it, when recorded.")
    level: Literal["debug", "info", "warning", "error"]
    message: str
    detail: str | None = Field(default=None, description="The whole traceback, for an error that printed one.")


class EngineFailureInfo(BaseModel):
    engine_id: str = Field(description="The engine that failed; /api/compute/engines/{engine_id}/log has its log.")
    reason: EngineFailureReason
    label: str = Field(description="The reason in a few words.")
    text: str = Field(description="What happened, in one line.")
    advice: str = Field(description="What to do about it.")
    exit_code: int | None = Field(
        default=None,
        description="The engine process's exit code, or minus the signal that stopped it; null while it still runs.",
    )
    base_model: str = Field(description="The weights the engine loads: a base model, or name@N for a full version.")
    pool: str
    host: str
    failed_at: datetime
    tail: list[EngineLogLine] = Field(default=[], description="The last lines the engine printed, oldest first.")
    restartable: bool = Field(description="It still runs in its failed state; restarting it retries the start.")


class DeploymentWait(BaseModel):
    reason: Literal["ports"] = Field(description="ports: every engine port the worker was given is in use.")
    host: str = Field(description="The machine it waits on.")
    label: str = Field(description="What it waits for, in a few words.")
    fix: str = Field(description="What to do about it, in one line.")


class Deployment(BaseModel):
    state: DeploymentState
    label: str
    versions: list[int] = Field(default_factory=list)
    pool: str | None = Field(default=None, description="The compute pool it runs on while deployed.")
    replicas: int = Field(default=1, description="Engine replicas the deployment keeps running in its pool.")
    waiting: bool = Field(default=False, description="No machine in its pool is online to start it on.")
    moving_to: str | None = Field(
        default=None, description="The pool it is moving to; pool keeps serving until that pool's engines are ready."
    )
    move_failure: str | None = Field(
        default=None, description="Why the last move to another pool was rolled back, until it is deployed again."
    )
    failure: EngineFailureInfo | None = Field(
        default=None, description="Why its last engine failed, while no engine of it is running."
    )
    waiting_for: DeploymentWait | None = Field(
        default=None, description="Why a machine of its pool has not started it yet, while it is starting."
    )
    unloaded_at: datetime | None = Field(
        default=None, description="When placement took its GPUs for other work; it loads on the next request."
    )
    unload_reason: str | None = Field(default=None, description="Why placement unloaded it, while it is unloaded.")
    loading: bool = Field(default=False, description="A request asked for it while unloaded and it is loading now.")
    last_request_at: datetime | None = Field(default=None, description="When a request last reached it.")
    load_seconds: float | None = Field(
        default=None, description="How long its last load on request took to be ready, in seconds."
    )
    gpu_class: GpuClass | None = Field(default=None, description="Its GPU class while deployed.")
    engine: "EngineClass | None" = Field(
        default=None, description="When it shares an engine with other models on its base: that engine's class."
    )


class Usage(BaseModel):
    days: list[str]
    daily: list[int]
    total: int
    previous: int
    failed: int
    last_at: datetime
    p50_ms: float | None
    p95_ms: float | None = None
    errors: int = Field(default=0, description="Requests in the last 7 days that ended in a 4xx or 5xx.")
    device_seconds: float = Field(default=0.0, description="Device time spent answering them, as Monitoring counts it.")
    tokens: int = Field(default=0, description="Prompt and completion tokens in them.")


class ServingReplica(BaseModel):
    host: str
    pool: str
    state: str


HealthState = Literal[
    "corrupt",
    "missing",
    "download_failed",
    "no_space",
    "needs_access",
    "source_gone",
    "cant_run",
    "no_memory",
    "base_changed",
    "base_unusable",
]
HealthActionKind = Literal[
    "repair",
    "reimport",
    "relocate",
    "remove",
    "resume",
    "storage",
    "get_access",
    "pick_variant",
    "find_smaller",
    "try_again",
    "verify",
    "open_base",
    "retrain",
]


class HealthAction(BaseModel):
    kind: HealthActionKind
    label: str


class Health(BaseModel):
    state: HealthState
    label: str
    detail: str
    actions: list[HealthAction]
    files: list[str] = Field(default_factory=list)


class VersionRow(BaseModel):
    number: int
    kind: str
    status: str
    live: bool
    score: float | None
    metric: str | None = None
    promotion: DecisionInfo | None = None
    was_live: bool = False
    progress: float | None
    job_id: int | None
    queued: bool = Field(default=False, description="Its training or scoring job waits for a worker.")
    paused: bool = Field(default=False, description="Its training run is paused; Resume continues it.")
    error: str | None
    usage: Usage | None
    created_at: datetime
    scored_at: datetime | None = Field(default=None, description="When its latest scoring finished.")
    health: Health | None = None
    latency_p50_ms: float | None = None
    latency_p95_ms: float | None = None
    cost: EvalCost | None = None
    base_model: str = ""
    base_refusal: str | None = None
    dataset_version: int | None = Field(default=None, description="The dataset version this version trained on.")
    method: str | None = Field(default=None, description="How a trained version learned: sft, full, dpo or grpo.")


class ModelDatasetRef(BaseModel):
    key: str
    name: str
    demo: bool = Field(default=False, description="Bundled demo data, with a Demo badge in the UI.")
    version: int | None = Field(description="The dataset version the current version trained on.")
    latest: int | None = Field(description="The newest saved version of the dataset.")


class DataSent(BaseModel):
    kind: Literal["reference", "labelling"] = Field(
        description="reference: a reference model answered the held-out rows. labelling: a teacher labelled rows."
    )
    job: int | None = Field(description="The job that sent the rows.")
    name: str = Field(description="The reference model the rows went to.")
    provider: Provider
    destination: str = Field(
        description="Who received the rows: the provider, or the host of an OpenAI-compatible address."
    )
    rows: int
    at: datetime


class ImportOrigin(BaseModel):
    kind: Literal["hub", "s3", "folder"]
    location: str


class ModelFacts(BaseModel):
    key: str
    name: str
    avatar: ModelAvatar | None = None
    description: str
    tags: list[str]
    base_model: str | None
    availability: Availability
    activity: Activity
    deployment: Deployment
    updated_at: datetime
    can_test: bool
    update_available: bool
    current_version: int | None
    ready_version: int | None
    needed_bytes: int | None
    next_version: int | None = Field(default=None, description="The number the next version of a custom model gets.")
    publisher: str | None = None
    size_bytes: int | None = None
    score: float | None = None
    metric: str | None = None
    usage: Usage | None = None
    revision: str | None = None
    error: str | None = None
    versions: list[VersionRow] = []
    active_jobs: int
    key_count: int = 0
    health: Health | None = None
    catalog_id: str | None = None
    last_used_at: datetime | None = None
    teardown: TeardownInfo | None = None
    serve_only: ServeOnlyInfo | None = None
    replicas: list[ServingReplica] = Field(
        default_factory=list, description="Live engines serving it: its own for a base, its base's for a custom model."
    )
    catalog_name: str | None = Field(default=None, description="The catalogue model a base variant belongs to.")
    imported_from: ImportOrigin | None = Field(
        default=None, description="Where a base that is not in the catalogue came from."
    )
    variant_label: str | None = Field(default=None, description="A base's format, such as BF16, FP8 or GGUF Q8_0.")
    embedding: bool = Field(default=False, description="An embedding model for indexes: not called through /v1.")
    data_sent: list[DataSent] = Field(
        default_factory=list,
        description="Runs that sent the model's rows to a provider outside your network, newest first, from the "
        "audit log, so deleting a run keeps it here. Runs to an address marked Inside your network, and runs whose "
        "job never started, are left out.",
    )


class ModelRow(ModelFacts):
    kind: Literal["base", "custom"]
    dataset: ModelDatasetRef | None = None


class BaseChoice(BaseModel):
    key: str
    name: str
    state: Literal["ready", "pending"]
    current: bool
    serve_only: str | None = Field(description="The quantized format when the base can't be fine-tuned.")
    warnings: list[str] = Field(description="What the model loses on this base, such as tool calls or reasoning.")
    refusal: str | None = Field(description="Why the model can't switch to this base.")


class BaseOptions(BaseModel):
    current: str
    choices: list[BaseChoice]
    switch_to: BaseTargetInfo | None = Field(description="The catalogue's full-precision variant of the current base.")


class BaseSwitch(BaseModel):
    base_model: str = Field(min_length=1)


FileState = Literal["ok", "corrupt", "missing", "wrong_size", "unchecked"]


class ModelFile(BaseModel):
    path: str
    size: int
    sha256: str | None
    state: FileState = "unchecked"


class RemovalModel(BaseModel):
    key: str
    name: str
    live: bool = Field(description="Deployed now, so it serves from this base.")


class RemovalIndex(BaseModel):
    model: str = Field(description="The custom model whose index embeds with this base.")
    name: str
    documents: int
    chunks: int


class BaseRemoval(BaseModel):
    key: str
    name: str
    size_bytes: int | None
    embedding: bool = Field(description="An embedding model, which model indexes use to search.")
    deployed: bool = Field(description="The base itself is deployed.")
    models: list[RemovalModel] = Field(description="Custom models built on it, which need it to train and serve.")
    jobs: list[JobInfo] = Field(description="Jobs running or queued that need it, index syncs included.")
    indexes: list[RemovalIndex] = Field(
        description="Model indexes that search with it. Their documents and chunks stay, but search stops until "
        "the model is downloaded again or the index picks another embedding model."
    )
    refusal: str | None = Field(description="Why it cannot be removed now, naming what needs it; null when it can.")


class BaseModelDetail(ModelFacts):
    kind: Literal["base"]
    source: str
    repo: str | None
    latest_revision: str | None
    source_path: str | None
    storage_path: str
    store: Literal["folder", "s3"] = "folder"
    store_label: str = "Coordinator disk"
    files: list[ModelFile]
    license: str | None
    license_name: str | None
    license_url: str | None
    license_ack_by: str | None
    license_ack_at: datetime | None
    variant_id: str | None
    deployed: bool
    verified: bool
    verified_at: datetime | None = None
    content_hash: str | None = None
    relocated: bool = False
    parameters: int | None = Field(default=None, description="Parameter count, from the catalogue or the weights.")
    context_tokens: int | None = None


class ModelDuplicate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    api_name: str | None = Field(default=None, max_length=48)


class ModelUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=280)
    tags: list[str] | None = None


class ImportRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    source_type: Literal["folder", "s3"] | None = None
    location: str = Field(min_length=1)
    connection_id: int | None = None
    variant_id: str | None = None
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    api_name: str | None = Field(default=None, max_length=48)


class LocationRequest(BaseModel):
    location: str = Field(min_length=1, max_length=4096)
    connection_id: int | None = None


class InspectRequest(BaseModel):
    location: str = Field(min_length=1)
    connection_id: int | None = None


class ImportCheckItem(BaseModel):
    label: str
    ok: bool
    detail: str | None = None


class ImportCheck(BaseModel):
    ok: bool
    problem: str | None = None
    checks: list[ImportCheckItem] = []
    source_type: Literal["folder", "s3"] | None = None
    resolved: str | None = None
    architecture: str | None = None
    files: int = 0
    size_bytes: int = 0
    name: str | None = None
    variant_id: str | None = None
    match: str | None = None
    connection_id: int | None = None
    connection: str | None = None
    problem_kind: Literal["not_found", "no_access", "policy", "invalid", "unreadable"] | None = None
    weights_bytes: int = 0
    quantized: str | None = Field(default=None, description="Quantization method, such as fp8 or gptq: serves only.")
    license: str | None = Field(default=None, description="The licence id in the model's README, when it names one.")
    fit: "FitInfo | None" = None
    train_fit: "TrainFitInfo | None" = None


AUTO_HELP = "A compute pool, or auto for the pool where it fits (this machine first)."
GPU_CLASS_HELP = (
    "always_on: whole GPUs, never unloaded. fixed: a reservation of memory_gb on a shared GPU, never unloaded; needs "
    "GPU sharing. on_demand: packed at its minimum size and unloaded, least recently used first, when a model or job "
    "needs room. Left out, a deployed model keeps its class and a new one takes the pool's default."
)
MEMORY_HELP = (
    "The GB each copy of a fixed deployment reserves, all its engine uses on the GPU, at least its minimum: the "
    "weights, adapter slots and engine overhead (never less than weights x 1.2 + 0.5 GB) plus the KV cache of one "
    "request at longest_request. Left out it keeps the current size; null or out on a new deployment means the "
    "minimum."
)
LONGEST_HELP = (
    "The longest request, prompt and answer, in tokens, that fixed and on-demand engines take; a longer one is "
    "refused. Left out it keeps the current value; null means the model's context."
)


class GpuAsk(BaseModel):
    gpu_class: GpuClass | None = Field(default=None, description=GPU_CLASS_HELP)
    memory_gb: float | None = Field(default=None, gt=0, le=4096, description=MEMORY_HELP)
    longest_request: int | None = Field(default=None, ge=512, le=10_485_760, description=LONGEST_HELP)


class DeployRequest(GpuAsk):
    deployed: bool
    pool: str | None = Field(
        default=None, description=f"{AUTO_HELP} Left out, a deployed model stays on its pool and a new one is auto."
    )
    replicas: int | None = Field(default=None, ge=1, le=16, description="Engine replicas to keep in the pool.")


class PromoteRequest(GpuAsk):
    pool: str | None = Field(default=None, description=f"{AUTO_HELP} Left out, it keeps the deployed pool.")
    replicas: int | None = Field(default=None, ge=1, le=16, description="Engine replicas to keep in the pool.")


class TestRequest(BaseModel):
    text: str = Field(min_length=1)
    max_tokens: int = Field(default=128, ge=1, le=1024)


class TestResponse(BaseModel):
    model: str
    output: str
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int


class FitInfo(BaseModel):
    level: Literal["fits", "limited", "insufficient", "unknown"]
    needed_bytes: int
    available_bytes: int | None = Field(
        description="Memory on one GPU when per_gpu, as a model takes whole GPUs there; else the machine's."
    )
    basis: str
    per_gpu: bool = Field(default=False, description="Whether available_bytes is the largest single GPU's memory.")
    gpus: int = Field(
        default=1, description="GPUs one copy takes: more than 1 when SGLang or vLLM splits it with tensor parallelism."
    )
    each_bytes: int | None = Field(default=None, description="Memory one copy needs on each of its GPUs.")
    experts_in_ram: int | None = Field(
        default=None,
        description="For a GGUF mixture of experts larger than the GPU: the layers whose experts llama.cpp keeps in "
        "system RAM (its --n-cpu-moe), the rest of the model staying on the GPU. Null when it is not split this way.",
    )
    expert_layers: int | None = Field(default=None, description="Layers with experts, when experts_in_ram is set.")
    ram_bytes: int | None = Field(
        default=None, description="RAM the experts and tables kept there take, when experts_in_ram is set."
    )


class GgufSuggestion(BaseModel):
    key: str = Field(description="The base model the GGUF variant is, or becomes once added from Discover.")
    name: str
    catalog_id: str = Field(description="The Discover entry that offers the variant.")
    installed: bool = Field(description="Whether the variant is already added to this install.")
    llama_cpp: bool = Field(description="Whether a machine of the pool has llama.cpp (the llamacpp extra).")
    reason: Literal["cpu", "too_large"] = Field(
        description="cpu: no online machine of the pool has a GPU, and llama.cpp runs GGUF faster there. too_large: "
        "the model does not fit the pool's GPUs, and its GGUF variant does."
    )
    experts_in_ram: bool = Field(
        default=False, description="Whether llama.cpp keeps some of the variant's experts in RAM in this pool."
    )


class PoolPlacement(BaseModel):
    name: str
    label: str
    description: str | None = Field(default=None, description="The pool's description; null when none.")
    fit: FitInfo
    machines: int
    free_bytes: int | None
    room: int = Field(default=1, description="Replicas it can keep there: one per online machine where it fits.")
    refused: str | None = Field(
        default=None,
        description="Why nothing new deploys here: the pool is not used for serving, or no worker serves pool local.",
    )
    gpu: "PoolGpu | None" = Field(
        default=None, description="Which GPU classes fit the pool and the class a new deployment takes there."
    )
    gguf_variant: GgufSuggestion | None = Field(
        default=None,
        description="When the base is not GGUF and either no online machine of the pool has a GPU or the base is too "
        "large for the pool's GPUs: the base's GGUF variant in the catalogue that runs there with llama.cpp. llama.cpp "
        "serves base models and prompt-only versions, not trained weights. Null otherwise.",
    )


class PoolGpu(BaseModel):
    default_class: GpuClass = Field(description="The class a new deployment takes here.")
    default_reason: str = Field(description="Why that class, in a sentence.")
    always_on: str | None = Field(description="Why Always on does not fit here; null when it does.")
    fixed: str | None = Field(description="Why Fixed is not offered here; null when it is.")
    largest_bytes: int | None = Field(
        description="The most one copy can reserve here: the largest usable GPU, or a machine's memory budget on Macs "
        "and CPU-only machines; null when no machine has reported."
    )


class TypicalRequest(BaseModel):
    median_tokens: int = Field(description="Half the rows are shorter, prompt and answer, in the base's tokens.")
    high_tokens: int = Field(description="95% of the rows are shorter.")
    rows: int = Field(description="Rows measured.")
    source: str = Field(description="The dataset or test examples measured, such as Demo travel intents v1.")


class EngineClass(BaseModel):
    gpu_class: GpuClass = Field(description="The class of the engine this model shares with other models on its base.")
    set_by: str = Field(description="The name of the deployed model whose class it is.")
    set_by_key: str = Field(description="That model's API name.")


class GpuSizing(BaseModel):
    gpu_class: GpuClass | None = Field(description="The deployment's class; null when not deployed.")
    memory_gb: float | None = Field(description="What a fixed deployment reserves per copy; null for the minimum.")
    longest_request: int | None = Field(description="The longest request in tokens; null for the model's context.")
    sharing: bool = Field(description="Whether the gpu_sharing policy is on, so Fixed and packing are offered.")
    context_tokens: int = Field(description="The model's context: the default and the most longest_request can be.")
    serving_bytes: int = Field(
        description="What the engine needs before its KV cache: the weights, adapter slots and engine overhead, "
        "never less than weights x 1.2 + 0.5 GB."
    )
    kv_bytes_per_token: int = Field(
        description="KV cache bytes per token from the model's config: layers x 2 x KV heads x head size x 2 bytes."
    )
    floor_bytes: int = Field(description="The least any shared engine reserves.")
    typical: TypicalRequest | None = Field(
        description="Prompt and answer lengths of the version's training or evaluation data; null without one."
    )
    engine: EngineClass | None = Field(
        default=None, description="When models on one base share an engine: its class and the model that set it."
    )


class Placement(BaseModel):
    sizing: GpuSizing | None = Field(default=None, description="What a GPU class reserves for this model.")
    pool: str | None = Field(description="The pool it is deployed on, or null when not deployed.")
    moving_from: str | None = Field(default=None, description="The pool that serves it until the move to pool ends.")
    automatic: str | None = Field(description="The pool auto picks now, or null when it fits nowhere.")
    pinned: bool = Field(
        default=False,
        description="A pool was picked for the deployment rather than auto: every version of the model tried runs "
        "only in that pool. Auto on a deployed model that is not pinned keeps its pool.",
    )
    pools: list[PoolPlacement]


class TrainFitInfo(BaseModel):
    level: Literal["fits", "insufficient", "unknown", "unsupported"]
    needed_bytes: int | None = Field(
        description=(
            "The least memory to train it, one 512-token row at a time with gradient checkpointing: the smallest "
            "plan on the machine that decides level. Null when the weights only serve."
        )
    )
    strategy: str | None = Field(
        description="How needed_bytes trains: qlora where the machine has bitsandbytes on a GPU, else lora."
    )
    reference: bool = Field(
        description=(
            "Whether needed_bytes is QLoRA on an NVIDIA GPU, a reference shown because no machine that trains in "
            "this pool has reported its memory yet."
        ),
    )
    available_bytes: int | None
    label: str | None
    basis: str
    gpus: int = Field(default=1, description="GPUs of one machine needed_bytes is spread over, each holding that much.")


class CatalogVariantInfo(BaseModel):
    id: str
    label: str
    format: str
    precision: str
    repo: str
    revision: str
    latest_revision: str | None
    size_bytes: int
    weights_bytes: int
    files: int
    runtimes: list[str]
    requires: dict[str, Any]
    fit: FitInfo
    train_fit: TrainFitInfo
    suggested: bool = Field(
        default=False,
        description="The GGUF variant Discover suggests for the pool: its machines have no GPU, or no other format "
        "fits them, and llama.cpp runs this one there.",
    )


class AddedInfo(BaseModel):
    key: str
    variant_id: str | None
    availability: Availability
    error: str | None
    removing: bool = Field(default=False, description="Its download is being removed.")


class CatalogEntry(BaseModel):
    id: str
    name: str
    description: str
    provider: str
    repo: str
    capabilities: list[str]
    license: str
    license_name: str
    license_summary: str
    license_url: str
    license_use: LicenceUse
    gated: bool
    recommended: bool
    recommendation: str | None
    popularity: int
    context_tokens: int | None
    released: date | None
    family: str
    generation: str
    architecture: str
    tier: str
    params_b: float
    moe: bool
    superseded_by: str | None
    origin: str
    variants: list[CatalogVariantInfo]
    added: list[AddedInfo]


class HardwareInfo(BaseModel):
    machine: str
    accelerator: str
    kind: str
    memory_bytes: int | None
    ram_bytes: int | None
    memory_label: str
    gpus: int
    known: bool


class PoolChoice(BaseModel):
    name: str
    label: str
    description: str | None = Field(default=None, description="The pool's description; null when none.")


class CatalogCheck(BaseModel):
    at: datetime
    outcome: Literal["updated", "unreachable", "failed"] = Field(
        description="updated: entries were read; unreachable: the address could not be reached, so the bundled "
        "catalogue stays in use; failed: the file was read but refused."
    )
    text: str = Field(description="One sentence on the outcome, to show as it is.")


class CatalogResponse(BaseModel):
    entries: list[CatalogEntry]
    hardware: HardwareInfo
    pools: list[PoolChoice]
    pool: str
    online: bool | None
    offline_forced: bool
    hub_add_allowed: bool
    downloads_allowed: bool
    store_free_bytes: int | None
    store_total_bytes: int | None = None
    store_kind: Literal["folder", "s3"] = "folder"
    store_label: str = "Coordinator disk"
    staging_free_bytes: int | None = None
    endpoint: str
    token_configured: bool
    synced_at: datetime | None
    sync_job: JobInfo | None
    catalog_url: str = Field(description="Where Check for updates reads a newer catalogue.")
    catalog_refusal: str | None = Field(
        default=None, description="Why this install cannot reach the catalogue address now; null when it can."
    )
    catalog_check: CatalogCheck | None = Field(default=None, description="The last finished check for updates.")
    demo_base: str = Field(description="The catalogue entry the demo model from Add demo data is built on.")


ACCEPT_LICENSE_HELP = "True once the person has read and accepted the model's licence for this install."


class DownloadRequest(BaseModel):
    variant: str
    accept_license: bool = Field(default=False, description=ACCEPT_LICENSE_HELP)


class LicenceAcceptance(BaseModel):
    accept_license: bool = Field(
        default=False, description=f"{ACCEPT_LICENSE_HELP} Needed only when a model must be downloaded first."
    )


ConnectionKind = Literal["s3", "postgres", "mysql"]


class ConnectionBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: ConnectionKind
    endpoint: str = Field(default="", max_length=2048)
    region: str = Field(default="", max_length=64)
    bucket: str = Field(default="", max_length=255)
    access_key: str = Field(default="", max_length=256)
    path_style: bool = True
    host: str = Field(default="", max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    database: str = Field(default="", max_length=255)
    user: str = Field(default="", max_length=255)
    ssl_mode: str = Field(default="", max_length=32)
    secret: str | None = Field(default=None, max_length=4096)


class ConnectionTestBody(ConnectionBody):
    id: int | None = None


class ConnectionSourceRef(BaseModel):
    id: int
    name: str


class ConnectionInfo(BaseModel):
    id: int
    name: str
    kind: ConnectionKind
    endpoint: str
    region: str
    bucket: str
    access_key: str
    path_style: bool
    host: str
    port: int | None
    database: str
    user: str
    ssl_mode: str
    summary: str
    secret_set: bool
    secret_source: str | None
    locked: bool
    problem: str | None
    sources: list[ConnectionSourceRef]
    created_at: datetime
    updated_at: datetime


class ConnectionCheck(BaseModel):
    ok: bool
    message: str


class ConnectionTables(BaseModel):
    tables: list[str]


class ExtensionInfo(BaseModel):
    name: str
    purpose: str
    installed: bool


class ExtensionsInfo(BaseModel):
    version: str
    platform: str
    directory: str
    repository: str | None
    command: str
    extensions: list[ExtensionInfo]

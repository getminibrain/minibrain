# Decisions

Settled decisions, one line each: `date · decision · because`. Grouped by area, oldest first within an area. A
decision without a recorded date says `(undated)`. To change one, edit its line, give it the new date and say what it
replaced. Record a new decision here in the same commit as the change it shapes. How each part works is in `docs/`;
what exists is in `product.md`; what is not built yet is in `ROADMAP.md`.

## Product and scope

- (undated) · Standards: Hugging Face transformers, PEFT and TRL to train, the OpenAI API to serve; no Axolotl or LLaMA-Factory · because apps and tools already speak them, and wrappers add a layer to keep up with.
- (undated) · A model learns behaviour (task, format, house style, labels) and stable domain knowledge; exact, changing or citable facts come from its index · because training on raw pages teaches tone, not reliable recall, and goes stale on every edit.
- (undated) · Documents become training examples three ways only: teacher-written Q&A, teacher labels for a task, or raw text as a house-style source · because every example needs the correct output, its label.
- (undated) · Train only when it pays off: every model starts prompt-only on a local base, and the eval shows whether a trained version beats it on score, latency or cost · because many tasks are solved by instructions alone.
- (undated) · One install offers two things: a private frontier endpoint and models built on the customer's data · because both replace a hosted API on the same hardware.
- (undated) · The customer owns weights, data, evals and the decision when anything changes; every model carries forward to new bases (rebase) · because owning the result is the product.
- (undated) · An API teacher is opt-in per install and off by default, and the UI marks every model whose data went to one · because data leaves the install only when someone chooses it.
- (undated) · A paid penetration test is not a v1 gate; commission one when a customer asks for the report · because our own abuse tests and the free checks come first.
- 2026-11-04 · minibrain is for models of any size, task-specific or general purpose; never "small models" only · because size follows the job: small where latency and cost matter, large where breadth matters.
- 2026-11-05 · No users yet: build from scratch, with no compatibility layers, legacy paths or data-preserving migrations · because keeping old behaviour working costs time for nobody.
- 2026-11-05 · Production is Linux with NVIDIA GPUs, sometimes AMD ROCm; Macs (MPS, MLX) are for development only, with no Mac-only features · because enterprises do not train on Macs.
- 2026-11-06 · The goal is adapting strong open models in place of the ChatGPT, Claude or Gemini APIs, not training frontier models from scratch · because the premise is owning your intelligence.
- 2026-11-06 · Priorities, in order: a private endpoint that is a drop-in for the OpenAI API; retrieval over company documents with per-user access; adapting the chat assistant; Extract; specialist presets and ML-engineer tooling · because that is the order in which a team replaces a hosted API.
- 2026-11-06 · A staff Chat app (history, retrieval, sharing, retention) is its own product, apart from the Playground · because the Playground is a tool for trying models with the API's settings.
- 2026-11-17 · The local teacher pool moved to v2; v1 trains on data that already has answers, or answers logged from or written by a reference model · because a permanent teacher needs GPUs of its own.
- 2026-11-17 · GGUF export moved to v2; the Export dialog lists it as Coming soon · because v1 already exports merged safetensors.
- 2026-11-19 · The name stays minibrain (getminibrain.com, GitHub org getminibrain); models are "models", never "minibrains" · because no other name tested better.
- 2026-11-20 · Air-gapped installs are an option, not the main audience; `MINIBRAIN_OFFLINE=1` keeps working, and the offline bundle and signed update bundles moved to v2 · because most installs are connected, and designing every feature around no network costs too much for a minority.
- 2026-11-20 · The logo is the Volt badge with an ink brain split by a bolt, in both modes; Volt is for brand surfaces only, never buttons or status · because Volt is the one hue the theme does not use and the bolt survives 16px.
- 2026-11-24 · The headline stays "Own your intelligence." with "Train, evaluate and run your own AI models. Open source." · because everyone understands it.
- 2026-11-24 · Real runs are a release gate, not only fakes: a GPU box, Postgres, two machines over a network, and the browser test · because every bug the 2026-11-24 review found surfaced on first contact with the real thing.
- 2026-11-26 · Models larger than one GPU (tensor-parallel serving, multi-GPU training on one machine) are v1; multi-node stays v2 · because one GPU per engine and job caps the 30B to 120B sizes the private endpoint needs.
- 2026-11-26 · Easy first: one product, one command, on the customer's own servers or cloud, nothing to assemble; what is not easy yet is made easy on the way · because hosted services are easy but not yours, and self-hosted toolkits are yours but hard.
- 2026-11-26 · minibrain is a platform, never "the app"; "app" means the customer's own software, and the web interface is "the UI" · because a platform is what a buyer purchases.
- 2026-11-26 · Added to v1: full fine-tuning, DPO and GRPO, reference models, live scoring, general ability and an MCP server · because they were the gaps against comparable platforms.
- 2026-11-27 · v1 names a scope, not a version number; releases stay 0.x until the scope is built and real users have run it · because 1.0.0 promises that the API and the data survive upgrades.
- 2026-11-27 · Upstream routes, distillation data and labelling by a reference model moved back to v1 · because most new users have data without answers, and they can start from the model they already call.
- 2026-12-03 · A labelling run sends the 10 most recently reviewed corrections as few-shot examples after the version's own: accepted answers that differ from the suggestion or answer they were given, never thumbs-up or as-is accepts, and never a test example's input or a held-out row; the dialog counts them and the audit event records the number · because the reference model should answer the way the reviewers do, the golden set must stay unseen, and people must know what else leaves the install.
- 2026-11-27 · Extract, then Rewrite, are built before Rebase and the rest of v1 · because they are the presets buyers ask for first.
- 2026-11-27 · Free GitHub checks are on: CodeQL, Dependabot alerts, secret scanning with push protection, private vulnerability reporting · because they cost nothing.
- 2026-12-01 · Demo data is plain data: every fresh install, production included, adds the small demo datasets in a Demo folder with a Demo badge, and "Remove demo data" takes them out · because releasing end to end and improving after beats a cleaner first install.
- 2026-12-02 · Fine-tuning for the customer's own RAG pipeline is v1 · because teams that already run retrieval only want minibrain to train and serve the model that answers from it.
- 2026-12-02 · Notifications, feature requests and What's new moved to v1 · because they show what changed and let us hear from users while looking for product-market fit.

## Concepts and core journey

- 2026-12-03 · Version 0, the base with the model's instructions, is created with the model, deployable at once and scored as soon as there are rows to score it on; it replaced "scored on the held-out rows at once" (undated) · because it is the baseline every trained version has to beat, and a model may start with no data.
- 2026-11-12 · The platform is six things (model, version, dataset, deployment, job, pool) and three rules (everything you do is a job, everything that runs is a deployment, everything is recorded); a new capability adds a job kind or a pool type, not a concept · because a small fixed model keeps the product easy to learn.
- 2026-11-13 · Every UI change serves a step of the core journey, or questions itself · because the product has to stay intuitive for a first-time admin on an empty server.
- 2026-11-13 · A custom model keeps the dataset it was created with for life; Duplicate covers a switch · because its versions stay comparable on one dataset's held-out rows.
- 2026-11-23 · Home leads with the strip "From data to an app" that never hides, each step a live count; it replaced the 2026-11-14 Get started checklist · because the journey stays visible after setup.
- 2026-11-24 · A model's next step offers training only with a reason: never trained, newer data, or accepted feedback no version has trained on · because a finished model serves and is not trained again for its own sake.
- 2026-11-24 · Health on Home always lists its checks, one line per area, with problems replacing their area's line · because "nothing wrong" should be visible, not a blank panel.
- 2026-11-24 · Home shows no usage bars; they belong where memory or disk is the subject, one gauge at one size · because Home answers what needs attention.
- 2026-12-02 · Home's layout never changes; updates arrive as a notification and a What's new dialog · because people find Home as they left it.
- 2026-12-03 · Home has no Add model button; the journey strip's Models step and Models › Add model add one · because the basic experience should be simple, and Home answers what needs attention.

## Data

- (undated) · Sources and datasets are shared across models; a dataset is one saved query over its sources · because several models can then compare fairly on the same data.
- (undated) · A source's table name is fixed when it is added, and renaming the source keeps it · because saved SQL keeps working.
- (undated) · One content is one upload source: uploading the same file again returns the existing source · because a second source would be a second table name for the same rows.
- (undated) · A dataset version is a full Parquet copy of the rows, never a reference; training, scoring and serving read only versions, never the live query · because what the preview shows and what trains must be the same rows.
- (undated) · Nothing updates on its own: changed sources or a changed query say "changed since vN" and offer Update · because a run must be reproducible.
- (undated) · One version holds at most 200,000 rows by default · because saving a version must stay quick enough to run in the request.
- (undated) · Splits are derived deterministically from the version alone · because training, evaluation and the prompt-only context then read only the version.
- (undated) · Saving a query and saving its version are one step; a query that cannot become a version is refused and nothing changes · because a dataset never drifts from its latest version.
- (undated) · Data checks: two hard stops (no usable rows; a single label) refuse a version; every other check warns, can be switched off and never blocks · because only those two make training impossible.
- (undated) · Personal-data checks use local patterns and say they can miss names and addresses; a fix calls the same detector · because a fix must act on exactly the rows the check flags.
- (undated) · PII masking uses consistent fakes, not `<PERSON>` tags; detection is risk reduction, and access control stays the real control · because a model trained on tags learns to emit them.
- (undated) · Training uses only rows every user of the model may see; rows with narrower access go to the index only · because weights cannot enforce per-user access.
- (undated) · Sources are defined once and feed both training and the index · because that is one connector, one PII policy, one set of access rules and one lineage.
- (undated) · User SQL is parsed first and runs sandboxed: one SELECT, sources by table name only, no qualified names or scanner functions, a 30-second stop · because dataset SQL must not reach past its sources into the rest of an attached database.
- (undated) · Previews run as you type only under 1,000,000 rows, two at a time, sharing at most a quarter of the machine's memory · because a preview must never starve the server.
- (undated) · DuckDB stages and transforms data; the staging file is a cache, and the only durable data artifact is the dataset version · because SQLite is a slow row store that cannot read Parquet, S3 or Postgres, and streaming without staging hits the source on every preview and is not reproducible.
- (undated) · DuckDB scanners cover v1 sources; dlt arrives with the first API source · because dlt's incremental state is what "retrain on new data" will run on.
- (undated) · Delta Lake tables are read from server folders only, never S3 or HTTPS · because the delta extension's TLS (rustls and ring) is outside OpenSSL, so it is not FIPS-ready.
- (undated) · Storage (minibrain's own files) and connections (other people's buckets and databases) are configured apart · because they have different endpoints and keys.
- (undated) · A source, dataset or connection still in use cannot be deleted · because deleting it would break what reads it.
- (undated) · Dataset folders only organise; nothing a model trains on depends on them · because a folder move must never change a run.
- (undated) · Arbitrary Python transforms wait for v2, admin-only and sandboxed without network · because user code is the riskiest input there is.
- (undated) · The SQL editor's completions come from a static list shipped with the UI · because it works offline.
- (undated) · The embedding model and the index run on the install's own GPU or CPU, and the index is LanceDB embedded on disk with hybrid search · because nothing may leave the network, and DuckDB's `vss` persistence is still experimental.
- (undated) · Dataset versions never hold feedback; accepted feedback merges into a copy of the version when a model version starts · because models that share a dataset must not see each other's feedback.
- 2026-11-17 · Fewer than 10 usable rows block training and scoring, not saving; under 100 a warning says scores will be rough · because small data is allowed, as with hosted fine-tuning.
- 2026-12-01 · The dataset editor's tabs follow the order a dataset is built: Query, Steps, Details · because the page reads in the order of the work.
- 2026-12-02 · A version records its sources' columns; a read column that is gone refuses the next version with a likely replacement, and a type change warns · because a silent schema change would train on the wrong columns.
- 2026-12-02 · The HTTPS JSON source reads one response, with no paging or incremental sync; SaaS APIs wait for dlt and scripts push files instead · because dlt brings paging and incremental state when the first API connector lands.
- 2026-12-02 · An HTTPS JSON source never reads loopback or link-local addresses (main's own machine, cloud metadata services); private networks are allowed · because those addresses expose main and cloud credentials, while customer APIs often sit on private networks.
- 2026-12-02 · An API key with the Builder role covering all models may upload files; there is no separate upload permission · because a script then pushes data with the key it already has, and there is one permission less to manage.
- 2026-12-03 · Demo data is added once, on the first start of an install with no sources, datasets or models; the record of that start stays, so a restart, a removal or an emptied install never brings it back, and `MINIBRAIN_DEMO_DATA=0` on that start leaves it out · because a locked-down install must be able to start empty, and data someone removed must stay removed.
- 2026-12-03 · Demo sources and datasets carry the system tag `minibrain:demo`, which people cannot set or remove, and seeding skips a set over the row limit · because the badge and Remove demo data must find exactly what minibrain added, and a limit from `minibrain.yaml` must not stop the first start.
- 2026-12-03 · The Answer preset's demo data is five hand-written Markdown HR policies of an invented bicycle maker, bundled as files and added on a fresh install as one demo source, `demo_hr_policies.jsonl` (`file`, `title`, `text` a row), with no dataset; an index reads it as a table source through Index › Add source › Demo documents, which the dialog opens on while the index has no source · because documents are what an Answer model needs to try, a table source reuses the demo badge, seeding, `MINIBRAIN_DEMO_DATA` and Remove demo data unchanged, and the files stay readable in the repo.
- 2026-12-03 · A data source an index reads as a table cannot be deleted, and Remove demo data keeps such a demo source, naming the model · because deleting it left the index failing at its next sync.
- 2026-12-03 · Remove demo data deletes only what nothing uses: a demo dataset a model uses stays, named with its models, until they are deleted, unlike Delete on a dataset, which releases its models · because clearing sample data must never change a model.
- 2026-12-03 · Add model lists demo datasets with the rest, with a Demo badge, and its separate Demo data group is gone; Data › Add › Demo data still adds a set on request · because demo data is plain data once the install has it.
- 2026-12-03 · A bare run of digits is a phone number only when phone-shaped (a national 0 and a non-zero digit, a US area code and exchange that exist, or 00 and a country code), and a US-shaped or 00 run after `#` or a reference word such as order, invoice or ID is that reference; national numbers keep groups of up to 8 digits, and IBANs in either case need a known country, its length and the checksum · because a real test on 1 Dec missed `0151 12345678`, `4155550123` and `0049 …` numbers, while order and invoice numbers must stay unflagged and upper-case IBANs passed on the checksum alone.

## Models and task types

- (undated) · Every model has an output contract and graders, and training data is always chat messages; a preset picks the defaults · because a team without ML specialists still gets a scored, promotable model.
- (undated) · Two contracts only: free text and a JSON schema; a label set is a schema with one enum field, served as the bare label · because every preset fits one of the two.
- (undated) · A contract evolves additively; once a model has gone live, a breaking change needs an explicit confirmation · because apps depend on it.
- (undated) · Constrained decoding holds every engine to the contract, and the gateway checks each JSON answer against the schema · because apps and scores must get valid answers.
- (undated) · Presets are definition files in `minibrain/presets/` · because adding a preset is one file plus its view.
- (undated) · Distillation is a data source, not a preset · because logged answers can train any preset.
- (undated) · Base models: a short allowlist with the licence recorded, model and tokenizer pinned to a commit, and every adapter recording its base's content hash · because an adapter on changed weights gives wrong answers.
- (undated) · The catalogue is built at release from rules and bundled, with no Hugging Face calls at runtime and an optional sync from our catalogue address · because installs must work offline and stay reproducible.
- (undated) · A base stays until someone deletes it, and health handling never deletes files: a repair writes `.part` files and replaces a file only once it matches · because a failed repair must not make things worse.
- (undated) · Repair and re-import accept only files that match the saved list; a different copy is imported as a new model · because adapters must keep their base.
- (undated) · Serve-only bases (GGUF, AWQ, FP8) serve, take instructions and are scored, but cannot train · because their formats have no training path.
- (undated) · Switch base keeps live traffic on the old base until a version on the new base is deployed; chosen over refusing the switch while a LoRA version is live · because refusing would block the common case: a serve-only model in production moving to its trainable variant.
- (undated) · Base model recommendations rank by fit for a chat assistant; being downloaded is not a ranking factor · because the best base should not lose to the one already on disk.
- (undated) · A base under 7B gets a hint for chat assistants, never a block · because small bases are right for many tasks.
- 2026-11-06 · Every model starts as a Chat assistant and narrows later: labels proposed from the data, or set by hand · because Add model asks for less up front.
- 2026-11-07 · Duplicate makes the copy's v1 point at the same adapter artifact · because the store is content-addressed and write-once, so no bytes need copying.
- 2026-11-12 · API names are never reused; deleting a model reserves its name · because an app still calling it must never reach another model.
- 2026-11-12 · Custom and base models share one namespace and one `/api` resource keyed by the API name · because `/v1` already addresses them that way.
- 2026-11-12 · An avatar stores its tone by name, never as hex · because it redraws in the current theme.
- 2026-11-14 · Add model suggests the output (labels, JSON or free text) from the dataset's answers; the API's default stays `general` · because version 0 is then scored the right way from the start.
- 2026-12-01 · A preset's prompts are defaults only; instructions written for a model are used by every later version, in training and in serving · because a version must answer the way it was trained.
- 2026-12-03 · Catalogue picks: Nemotron 3 left out (PEFT refuses LoRA on its Mamba layers), Ministral 3 and Mistral Small 4 (no causal-LM class), DeepSeek V3.2 and V4 (no chat template), Devstral 2 (revenue cap) and GLM-5.3 (its own licence); Gemma 4 (E2B, E4B, 26B A4B, 31B; not the 12B, whose `gemma4_unified` class the engines are not known to serve) joins as a text model now that LoRA trains only its language model; it replaced the 2026-12-01 picks, which left Gemma 4 out because LoRA on all linear layers would train its vision and audio towers · because each left out fails training, serving or the licence rules, and Gemma 4 is Apache 2.0.
- 2026-12-03 · Catalogue capabilities come from the build rules on every build, never kept from the previous snapshot: Tools only for families whose call format minibrain reads, Reasoning for models that always reason or switch thinking with `enable_thinking`; Gemma 4 claims neither until its own formats are read · because a claim the API cannot honour misleads the picker and the site.
- 2026-12-01 · Labels at scale: reviewers confirm suggested labels rather than choose, and a label guide sits beside the contract, not in it · because choosing among many labels is slow, and editing the guide must never change the contract.
- 2026-12-02 · No download starts until an admin accepts the model's licence: Add model, Try with demo data, an index's embedding model and the API all ask (`accept_license`), MCP tools and `minibrain run` never download, and a synced catalogue entry without a licence fails the sync · because each base records who accepted its licence, and the model card and AI-BOM repeat it; the demo and index paths had recorded an acceptance nobody gave.
- 2026-12-03 · A model file names a Text-to-SQL model's database as `database: {connection: <name>}` or `{demo: shop}`, never by id, address or secret, and reads the schema again only when the file names another database · because a file must work on any install that has a connection of that name and report `no changes` on a rerun, while the address and secret stay in the install's settings.
- 2026-12-03 · A model file still refuses the Answer task, an index and retrieval settings, now saying to add the model in the UI instead of "not built yet", and a model with no data does not export, saying to pick a dataset · because an Answer model's sources and index cannot be written in a file yet, and a file needs its source.

## Training

- (undated) · Training runs as a child process of the worker (`accelerate launch`), never inside the API server · because a crash or out-of-memory must not take main down.
- (undated) · SFT with LoRA is the default method; full fine-tuning, DPO from feedback pairs and GRPO with the graders as rewards are the others · because LoRA is fast, small and many adapters share one loaded base.
- (undated) · GPUs are divided per machine, not locked per pool; dedicated training GPUs are a pool used for training only · because the same machine often trains and serves.
- (undated) · LoRA rank goes up to 64, with alpha twice the rank · because 64 is the SGLang pools' limit.
- 2026-12-03 · On a base that loads with image or audio encoders (Gemma 3 from 4B, Gemma 3n, Gemma 4), LoRA targets the linear layers inside its language model only and excludes the rest by pattern, and the memory planner counts every parameter of the checkpoint rather than the text shape; other bases keep LoRA on all linear layers · because minibrain trains and serves text, the encoders still load and take memory, and the adapter's module names must match the model the engines load.
- (undated) · Evaluation scores an adapter on the full-precision base, whatever trained it · because that is how serving runs it.
- (undated) · Small, curated fine-tunes stay the default; large datasets scale in order: streaming and multi-GPU, then checkpoints to the store and an estimate, then multi-node and full fine-tuning · because most tasks need little data.
- 2026-11-05 · The training planner picks, per run, the fastest LoRA or QLoRA plan whose peak stays under 85% of the machine's memory, and the version stores the plan and the overrides · because a run must fit its machine and be reproducible.
- 2026-11-05 · QLoRA runs only where bitsandbytes ships kernels (CUDA, ROCm, Intel XPU), never on Apple silicon or the CPU; MLX training stays parked · because there is nothing to run it with there, and Macs are for development.
- 2026-11-05 · On an Apple GPU, training takes one example per micro-batch and starts again on the CPU when the GPU fails or stalls · because the Metal GPU hangs in LoRA backward with larger batches.
- 2026-11-13 · There is no per-model default recipe; the Train page starts from the model's last run · because the last run is the best starting point.
- 2026-11-13 · Runs start from code too: a stable training API callable with a Builder key, `minibrain train` and `minibrain deploy` with exit codes for CI, and per-model rules instead of scripts · because schedules, CI gates and pipelines start runs without the UI.
- 2026-11-24 · A training job waits only for its smallest workable plan, and is held to its GPU grant · because waiting for the fastest plan meant it never started beside a live model.
- 2026-12-02 · A run's time and GPU-hours count every attempt and leave pauses out, and its cost is GPU-hours at the price of the pool it ran in · because a resumed or retried run used the GPU in each attempt, and paused time used none.
- 2026-12-02 · A run's GPU memory is the machine's measure on the GPUs it holds, less what live models and other jobs hold there, set against the planner's peak · because nvidia-smi counts a whole GPU, and the plan is for the run alone.
- 2026-12-02 · An automatic retry of a training run with a checkpoint waits up to 5 minutes for the machine holding it, when that machine has a training worker online in a pool still used for training, then runs on any machine from step 1 · because a worker restart or a freed GPU comes back within minutes, while a run that went elsewhere at once lost every step since the start, and waiting longer for a busy or lost machine costs more than the steps it saves.

## Evaluation

- (undated) · Eval first: a golden set of 20 to 50 verified examples defines the task, and few-shot examples never come from it · because it must stay unseen.
- (undated) · Promotion uses the held-out split, not the golden set alone · because 50 rows are noisy: one row moves the score 2 points.
- (undated) · Evaluation calls the gateway's own prompt and constraint code and decodes the way serving does · because scores must be what apps get.
- (undated) · The promotion rule is a plain list of thresholds plus "at least as good as the live version on the main metric", with no rule language · because a rule must read at a glance.
- (undated) · A version goes live only when it passes the rule; a version that was live before can always be rolled back to; training or scoring never changes what is live · because going live is a person's decision.
- (undated) · Graders share one interface and record their name and version · because scores stay comparable across versions.
- (undated) · Changing the graders or the judge re-scores every version; changing the rule does not · because versions are only comparable on the same graders.
- (undated) · The judge is a model on this install, and a judge with no model set uses the model's own base · because scoring runs air-gapped.
- (undated) · Cost is per 1M tokens: GPU time times the pool's price per hour, never looked up online · because that is the unit API providers price in, so the saving reads directly.
- 2026-11-26 · Reference models (GPT, Claude, Gemini, any OpenAI-compatible URL) answer the same held-out rows, opt-in and off with `MINIBRAIN_OFFLINE=1`; never deployable and never the live baseline; the page says plainly that the rows go to that provider, and every run is audited · because the first question every buyer asks is whether it beats them and how much cheaper it is.
- 2026-11-26 · A general ability suite ships with each release, runs offline on every version and can gate the rule · because training on one task can cost general skills an app relies on.
- 2026-11-26 · Live scoring is off by default and scores a share of live answers as jobs on the judge's pool, never in the `/v1` path · because model-risk rules ask for ongoing monitoring, and scoring must not slow requests.
- 2026-12-02 · Claude on Amazon Bedrock is reached through the Messages API, with upstream routes translating to and from OpenAI's format; an "Inside your network" mark never changes a policy · because Bedrock has no OpenAI-compatible endpoint for Claude.
- 2026-12-02 · The mark on a model whose rows went to an outside provider ("Data sent to OpenAI", on Models and the model's page) is read from the audit log's `model.reference_score` and `model.label` events, leaving out runs marked Inside your network and runs whose job never started · because the audit log is append-only, so removing a run cannot remove the evidence that its rows left.
- 2026-12-02 · The golden set is the model's accepted test examples: each version start snapshots them into a numbered golden set, every version is scored on it on top of the dataset's held-out rows, and no version trained after an example joins trains on its input · because versions compare only on the same rows, and the set must stay unseen.
- 2026-12-02 · A changed golden set re-scores versions only when a Builder clicks Score them again, one job each · because every re-score costs GPU time and the older score stays readable until then.
- 2026-12-03 · Add model asks for the base, a dataset or No data yet, what the task needs (labels, schema, database, instructions) and the name, never for test examples; they are added on the model's Evaluation tab, and `POST /api/models` still takes them; it replaced "Add model leads with test examples, and Output is suggested from their answers" (2026-12-02) · because the basic experience must be simple and predictable, and a model needs no data to start.
- 2026-12-03 · A model can start with no data: its v0 shows Not scored, queues no scoring job and deploys with "Nothing measures this version yet"; only a threshold, a required target or a general ability check in the deploy rule refuses a version for having no score, and the refusal says to add test examples or pick a dataset · because a team should be able to try and ship the base with its instructions before it has data, and be told plainly that nothing measures it.
- 2026-12-03 · A v0 with no score is scored at once when test examples are added to a model with no data, or when such a model gets its first dataset; a later change of dataset or a new dataset version does not score it · because v1 needs a baseline to beat, and models that started with data keep their scoring as it was.
- 2026-12-02 · The target score is part of the deploy rule (`target`, `requires_target` on by default) and never re-scores; the status, next step, outcome notifications and model card name it · because a target that does not gate a deploy or show where people look is only a number.
- 2026-12-02 · The headline compares a version with the target, the live version (v0 when nothing else is live) and the best-scoring reference model, with cost per 1M tokens and p50 latency against that reference · because the buyer asks whether it is good enough, better than what runs now and cheaper than the API it replaces.

## Serving and API

- (undated) · The serving plane keeps serving without main: gateways serve from a saved configuration snapshot and buffer logs · because a main outage or upgrade must pause only the UI and new jobs.
- (undated) · Gateways read no database per request, so configuration may be up to a second stale · because inference must not wait on the database; a revoked key works for up to a second.
- (undated) · One base model per engine process with many adapters, loaded and unloaded at runtime · because the lifecycle stays simple and a new version needs no restart.
- (undated) · Each engine picks its backend at start: SGLang on Linux with NVIDIA or ROCm, MLX on Apple silicon, llama.cpp for GGUF, `transformers` otherwise · because the node and the weights decide what runs.
- (undated) · A Python gateway with main's code · because it shares main's code and models; it needs more replicas than a native proxy would.
- (undated) · Gateways route per model: fewest requests in flight, sticky by adapter or prompt prefix, overflow when busy · because adapters stay warm and load spreads.
- (undated) · A request's `response_format` only narrows a free-text model; a label or schema contract refuses one, and a custom model drops the app's system messages · because the contract and the instructions define the model.
- (undated) · Request metadata is logged for every `/v1` call and cannot be turned off; content never · because Monitoring, cost and the Requests tab depend on it.
- (undated) · Request inputs and answers are kept per model, off by default, and an admin can lock the choice for every model · because content is the customer's to keep or not.
- (undated) · An API key covers named models or all models; only admins create or widen a key to all, and a key whose models were all deleted never widens · because a key's reach never grows without an admin.
- (undated) · Upstream routes go to a reference model in v1, opt-in, and to the local teacher in v2 · because the teacher pool is v2.
- (undated) · Two API documents: `/v1`, stable, for apps, and `/api`, which may change, for the UI and automation; the reference page makes no outside call and FastAPI's own docs pages are off · because only `/v1` is a promise.
- (undated) · On Windows, SGLang runs in WSL2 only; on Macs minibrain drives `mlx-lm` directly rather than SGLang's MLX backend · because those are the paths that run.
- 2026-11-06 · Reasoning comes back as `reasoning_content` and never reaches answers, logs or graders · because apps and scores see only the answer.
- 2026-11-12 · `/v1/completions` takes one prompt per call and refuses `logprobs`, `echo` and `suffix` · because it is for code completion and base models, which need none of them.
- 2026-11-14 · The safety model is hidden from the UI in v1; the API and settings stay · because running a guard means deploying and keeping a second model, too much to manage at first.
- 2026-11-16 · While a model stops, its versions do not answer either · because an open client would otherwise reload an adapter and stall the stop.
- 2026-11-24 · Every engine endpoint, health included, needs a call token for the engine's pool · because anyone on the GPU network could otherwise skip API keys, safety models and request logs.
- 2026-11-24 · Every engine and GPU job on an NVIDIA machine gets an explicit GPU or share; an engine alone on a GPU takes it whole, except a training reserve on the machine's last idle GPU · because a second engine or a run beside a live model ran out of memory and restarted in a loop.
- 2026-11-24 · Engines keep running only for live models; others start on the first call and stop after 15 minutes idle · because every ready version has a route, so nothing ever stopped.
- 2026-11-24 · `/v1` calls run on their own bounded threads (64 per gateway) and get a 503 at once past that; keys are not rate-limited · because model traffic stalled the UI, worker check-ins and lease renewals.
- 2026-12-02 · The Playground and the model Test buttons run on main's third pool of 8 threads, apart from `/v1` and the UI: a Playground chat past 8 gets a 503 at once, a Test waits for a thread, and both wait for a starting engine · because a person trying models must slow neither the apps nor the UI, and a person would rather wait for an engine than retry by hand.
- 2026-11-26 · The MCP server calls the same `/api` routes with the key's role · because a key must not do through MCP what it cannot do through the API.
- 2026-12-03 · MCP's `add_model` takes no dataset, as Add model does, and a ready version with no score reads `"score": "Not scored"` in the MCP tools rather than leaving the field out · because an agent follows the same journey as a person, and a missing field does not say that nothing measures the version yet.
- 2026-12-02 · Why a queued job waits is worked out when asked, never stored · because nothing has to keep it current.
- 2026-12-03 · Tool calls are read in the format the chat template teaches, the XML of Qwen3.5 and later, Qwen3 Coder, Granite 4.2 and Nemotron 3.5 (`<function=…>` with `<parameter=…>`) and GLM's `<arg_key>` included, each argument typed by the request's tool schema; the catalogue claims Tools only for families whose format minibrain reads, and a test holds it to the rules · because the newer templates write calls as XML text, apps must get the same `tool_calls` whatever the base, and Qwen3 Coder claimed Tools that came back as text.
- 2026-12-03 · Reasoning stays one switch, `reasoning_effort` onto the template's `enable_thinking`: a template that opens the thinking block in its prompt (Qwen3.5 and later, Granite 4.2, GLM-4.7 and later) reads the answer as reasoning until `</think>`, `low` and `medium` pass on as the template's own `reasoning_effort` and `high` keeps its top level, and a forced tool call closes the opened block first; an answer the decoder holds to labels is never read as reasoning · because those templates start thinking before the model writes, their effort words differ (Qwen3.8 refuses `high`), and a forced call or a held label written inside an opened thought would be read as reasoning.
- 2026-12-03 · Gemma 4 serves without reasoning until its `<|channel>` thought tags are read · because an effort would turn thinking on and the thought would reach the answer.
- 2026-12-03 · SGLang reads Hermes calls with its `qwen` parser · because SGLang 1.0 refuses `qwen25`, and 0.5.23 takes both.

## Improve

- (undated) · Feedback goes to a review queue built for domain experts: plain language, assignment, no model terms on screen · because the people who know the right answer are not ML engineers.
- (undated) · Base models take no feedback · because there is nothing of the customer's to train.
- 2026-11-06 · A test example saved from the Playground is accepted feedback held out for scoring, never trained on · because a known failure must keep testing every version.
- 2026-11-13 · Every run from the Train page merges the accepted feedback; the "Train with feedback" button went with the Training tab · because a run that left feedback out would train on stale answers.
- 2026-12-03 · New feedback replaces only pending feedback from the same sender: the same API key, or the same person through the same path (Playground, failure modes); a person's rating never overwrites what an app sent with its key · because the app's report must reach review as it was sent, and two opinions on one answer are a disagreement to review, not an edit.

## Infrastructure and architecture

- (undated) · One package and one command for every role · because every machine gets one install and one version, at the cost of a large install.
- (undated) · main is the only database writer; workers and engines talk to it over HTTP and hold no database credentials · because a remote worker is then the same program with a URL and a token.
- (undated) · Our own jobs table with leases, not a queue product · because leases and fencing sit in one table with no broker and work on SQLite: Procrastinate is Postgres-only, Huey keeps a second record without leases, Celery, RQ and Dramatiq need a broker, Temporal, Hatchet and Prefect are separate servers, and DBOS needs database access on workers (with Redis, Celery also redelivers a job longer than its visibility timeout while it still runs, so two trainings land on one GPU); revisit DBOS for multi-step pipelines.
- (undated) · The stack: FastAPI, SQLAlchemy and Alembic, DuckDB, Presidio, LanceDB, torch with transformers, PEFT and TRL, SGLang or vLLM in production, MLX and llama.cpp as extras, fsspec over a folder or S3 with no MinIO dependency, and a Vite SPA · because each is the standard tool for its layer and runs on the install.
- (undated) · Workers find jobs by polling · because there is no broker; a job may wait up to one poll interval, and Postgres LISTEN/NOTIFY can come later.
- (undated) · At-least-once execution with idempotent jobs; side effects that must happen once, such as promoting a version, happen in main in one transaction · because it is simpler than exactly-once and correct while every job is idempotent.
- (undated) · Deleting and undeploying are teardown rows the leader advances, not jobs · because workers never touch the database or the artifact store.
- (undated) · One database code path (SQLAlchemy 2 and Alembic, no raw SQL or dialect branches) on SQLite or Postgres only, tested on both · because other dialects would be untested.
- (undated) · SQLite means one main; Postgres buys a main that fails over · because SQLite has one writer and the serving plane does not need main to stay up.
- (undated) · No faster or embedded metadata database · because metadata is small and written slowly, and the bottleneck is GPUs.
- (undated) · No coordination service of our own: the database coordinates jobs, and a Postgres advisory lock picks the leader · because high availability can then lean on Postgres HA or Kubernetes.
- (undated) · HTTP, not gRPC · because the job channel carries a few requests a second and inference is GPU-bound.
- (undated) · No Compose or Kubernetes requirement · because Docker on macOS has no GPU and `uvx minibrain serve` must work on a laptop and air-gapped.
- (undated) · In v1 people or their tooling start workers and engines; a Kubernetes launcher is v2 · because the customer's tooling already does it.
- (undated) · Module boundaries (registry, data, train, serve, gateway) are the future service boundaries, and no in-memory state crosses them · because the split into services comes later.
- (undated) · Files are addressed by the SHA-256 of their plaintext, written once and never changed, in a folder or a bucket behind one contract; nothing depends on a listing, an append or a lock · because the folder then behaves like a bucket and switching is configuration.
- (undated) · Machines fetch base weights straight from the bucket on links main signs, and never hold bucket keys · because the weights are large and the keys stay on main.
- (undated) · Working copies of base weights have no budget and nothing removes them to free space · because the bucket's copy is the one that counts.
- (undated) · The Storage page answers what uses the space and what could go, and never deletes models, adapters or datasets in bulk or on its own · because deleting must be deliberate.
- (undated) · Jobs and request logs outlive their model, with a snapshot of its names · because history must stay readable after a delete.
- (undated) · AMD Instinct is the second production target once LoRA is verified on MI300X; Intel Gaudi, Google TPU and AWS Trainium are skipped · because each needs a separate stack.
- (undated) · The minimum production server is one 80 GB GPU; two are recommended · because a live 8B engine and training then share one, and the teacher and serving get one each.
- 2026-11-06 · Job output is parsed as the worker reads it into structured events and library lines, kept with their level and name · because charts read events by name and never parse logs again.
- 2026-11-14 · Deploy and Promote take a pool; a pool where the model does not fit is refused · because a model must never be routed to machines that cannot run it.
- 2026-11-14 · Moving a deployment between pools keeps the old pool serving until the new one is ready, and rolls back after a failure or 5 minutes with no machine · because a move must never drop traffic.
- 2026-11-16 · Machines join with one token per pool, or by asking and being approved; never without either · because a GPU machine gets credentials to models and data.
- 2026-11-18 · Pools stay one concept, used for Any work, Serving or Training, stored as a list of workloads · because the same machine is often both, a pool set to Serving can never be starved by training, and new kinds need no schema change.
- 2026-11-27 · Several mains share their tokens through the database, encrypted under the master key · because a second main needed its tokens set by hand.
- 2026-12-02 · One worker per machine: when two pools report the same machine (same name, system, CPU count, RAM and accelerator) with GPUs that overlap, Health warns for each, admins get a notification and the worker that joined second prints a warning · because each worker reports the whole machine, so both pools count its GPU and memory and placement can overcommit it; limits per worker stay v2.
- 2026-12-02 · `minibrain worker --gpus device=IDS` picks a worker's NVIDIA GPUs by setting `CUDA_VISIBLE_DEVICES` for it, its jobs and its engines, and is refused when `CUDA_VISIBLE_DEVICES` already picks others; `--gpus N` keeps meaning GPU jobs at once · because Docker users know the syntax, and splitting a machine's GPUs between pools needs nothing more in v1.
- 2026-12-02 · A worker started by hand prints one line per step on stderr (connecting, joined, GPUs, engines, ready, each job and engine), whatever the log format; main's own worker prints none · because they are for the person who started it, and logs keep their format.
- 2026-12-02 · A second worker with the same name joining the same pool at the same moment is refused with 403 and a message instead of failing with a 500 · because the 500 said nothing, and two workers under one name in one pool are a mistake: one worker started twice, or two machines named alike.

## Security

- (undated) · FIPS-ready from the start: SHA-256 for every content hash and signature, `usedforsecurity=False` on other hashes, all crypto through OpenSSL or `cryptography`, base images that can run in FIPS mode, enforced by ruff `S324` and `scripts/check_crypto.py` · because FIPS mode in v2 is then a build setting, not a rewrite.
- (undated) · Passwords use PBKDF2-HMAC-SHA256 through `cryptography`, not argon2 or scrypt · because PBKDF2 is FIPS-approved.
- (undated) · Accounts are always on, loopback included, with no single-user mode; audit actors are always people · because every change must name who made it.
- (undated) · Roles (Viewer, Builder, Admin) are install-wide in v1, enforced in the backend by one guard per route, with a test listing every route and its role · because a new route must not ship unguarded; per-team rights come with Teams in v2.
- (undated) · A person with no mapped group gets no role by default · because access is granted, not assumed.
- (undated) · Identity headers and forwarded addresses are trusted only from configured proxy addresses · because anyone else could forge them.
- (undated) · Sign-in in v1 is local accounts, OIDC and proxy headers; SAML and CAC or PIV come through the identity provider or the proxy, and native SAML waits for customers whose proxies are not enough · because the proxies already do it.
- (undated) · Every stored file is sealed client-side with its own AES-256-GCM data key under a master key, and content hashes stay over the plaintext; a bucket's own encryption is an optional second layer · because the bucket then holds only ciphertext.
- (undated) · S3 uses explicit keys only, never instance metadata, and signs with SigV4, never SigV2 · because SigV2 is HMAC-SHA1 and metadata lookups reach outside the configured endpoint.
- (undated) · Secrets are write-only: the API says only whether one is set · because a secret read back is a secret leaked.
- (undated) · A worker gets a connection's credentials with its job claim and hands them to the child process in its environment, never on disk · because credentials must not outlive the job.
- (undated) · The audit log is append-only and hash-chained, and a prune is itself an audited event carrying the hash it cuts at · because tampering must show and the chain must survive retention.
- 2026-12-03 · A minor version ships first as a pre-release (`0.2.0rc1`) that is tested by hand on its published files, and the stable version follows once the checks pass; the stable release's notes count from the previous stable tag and its changelog entry covers everything since it · because the GPU and cluster checks pull the published images, and users read the stable notes, not the pre-releases'.
- (undated) · Releases are signed keyless through Sigstore, and `trusted_root.json` is not attached to a release · because no signing key exists to leak, and a root from the same place as the files proves nothing.
- (undated) · A model card and validation report per version · because it is the model-risk documentation US banks owe under SR 11-7.
- (undated) · No route lets anyone, admins included, read another person's Playground chats, which are sealed at rest · because chats are request content.
- (undated) · The diagnostics zip never carries secrets · because it is made to be sent to someone else.
- 2026-12-02 · CI fails on a known high or critical vulnerability with a fix: `uv audit` (OSV, GitHub's rating) for Python and `pnpm audit --prod` for the UI on every push, grype on each image at release, an unrated finding counted as high; exceptions in `scripts/audit_exceptions.toml` carry a reason and an expiry and fail once expired · because a release must not ship a fixable hole, and an exception must be looked at again.
- 2026-12-02 · The image scanner is grype downloaded by version and pinned SHA-256, like syft and cosign, not a scanner action; chosen over trivy-action · because syft already runs in the release, and a scanner action fetches its own binaries where no pin covers them.
- 2026-12-02 · The image's base stages run `apt-get upgrade` at build · because the CUDA base image is rebuilt rarely, and its fixed OpenSSL and apt failed the scan.
- 2026-12-03 · The CUDA image carries flash-linear-attention and causal-conv1d, pinned by hash in `deploy/image/cuda-kernels.txt` outside `uv.lock`, with causal-conv1d compiled against the image's torch in a CUDA devel stage that the final image does not keep · because Qwen3.5's linear-attention layers otherwise run on slow PyTorch code, causal-conv1d publishes no wheel for torch 2.15 on CUDA 13 and builds only with nvcc, and as an extra in the lock it would make every install resolve a CUDA build.
- 2026-12-02 · `THIRD_PARTY_NOTICES.md` is generated from the lockfiles by `scripts/third_party_notices.py`, with each licence text as the package ships it, read from the locked wheel on PyPI by range requests; it covers every extra, ships in the wheel next to the changelog, and CI fails when it is stale · because an Apache-2.0 product redistributes MIT and BSD code whose notices must travel with it, and hand-kept notices go stale with every lockfile change.
- 2026-12-02 · A generated test calls every `/api` route as each role below its minimum, with no session and with keys that have no access to it, and a key for one model on every route of another · because the route list already names each route's role, and a hand-written list would miss new routes.
- 2026-12-03 · `auth.oidc.trust_email` takes the provider's `email` claim without `email_verified`; off by default, so an unverified email is still left out · because Microsoft Entra ID may not send `email_verified`, and only an admin who knows the provider sets emails itself should trust them.
- 2026-12-03 · A change to `auth.oidc.trust_email` is audited as `auth.trust_email` by the system at the first start that reads it, with the value before and after; main keeps the last value it saw · because minibrain.yaml changes outside minibrain, and who may become an admin by email must leave a trace.
- 2026-12-03 · With Microsoft Entra ID, roles map from app roles in the `roles` claim (`groups_claim: roles`), not from groups · because Entra's groups claim holds object IDs and is left out for someone in more than 200 groups, while app roles come by name and only for this app.
- 2026-12-03 · A role change from the identity provider, when a single sign-on or proxy person's groups or email change at sign-in, is audited as `account.provider_role` with the person as actor and the role before and after · because moving a group in the provider changes access in minibrain, and admins must see when it happened.
- 2026-12-03 · A failed single sign-on is audited as `auth.sign_in_failed` with a fixed reason and code, never a token, a sign-in code or the provider's own text, and counts toward the password limit per address, past which it is not audited · because the callback is public and must not fill the audit log, and the provider's text can carry anything.
- 2026-12-03 · A single sign-on with an unverified email or no mapped role still signs the person in, as before; its `auth.sign_in` event says so (`email_unverified`, `no_role`) and the audit log shows No role as a refusal · because the person must exist for an admin to give them a role, and the admin needs to see why they cannot get in.
- 2026-12-03 · An install whose `minibrain.yaml` names its admins through single sign-on prints, at each start with no accounts, how the first admin gets in: the admin groups and `auth.admins` it names, or `minibrain admin create`; `minibrain admin setup-link` prints the same, since it issues no link there · because the start was silent, and the person installing could not tell how to get in.
- 2026-12-03 · With `auth.oidc` set and no account that has a password, the sign-in page shows only the single sign-on button; a proxy alone does not hide the form, and recovery is `minibrain admin create` on the server, which brings the form back · because a password form nobody can use only invites guessing and confuses people sent to the provider.

## Operations and observability

- (undated) · Observability is off by default and goes only to systems the customer runs: OTLP over HTTP (no gRPC), Prometheus `/metrics` only with a scrape token or addresses, spans that never carry a prompt or an answer; the collector is reached whatever the network policy, and nothing else · because nothing leaves the install unless the customer points it somewhere.
- (undated) · With `MINIBRAIN_OFFLINE=1` nothing in the data, labelling, training, serving or gateway path calls out, and DuckDB extensions are installed from a local folder, never downloaded at run time · because air-gapped installs must keep working.
- (undated) · Unknown model names count as `_unknown` in metrics · because callers must not grow the series.
- (undated) · Job logs are kept 30 days by default; the audit log is kept forever by default · because the audit log is evidence.
- (undated) · CI uses no secrets and tests make no outbound calls; both artifact stores are tested on a moto S3 server; `mise run check` runs the same checks and changes with it; third-party actions are pinned to commit SHAs · because CI must be reproducible and safe to run on any push.
- 2026-11-05 · One `minibrain.yaml` per install can provision everything an admin sets; a value set there or in the environment is locked in the UI, and secrets are named, never written · because a locked-down or GitOps install starts configured with no clicks.
- 2026-11-05 · Pools and machines stay out of `minibrain.yaml`; machines join at run time with `--pool` · because machines come and go.
- 2026-11-27 · Usage statistics are on by default, and one setting turns them off: anonymous counts only, never prompts, data or names; said at every start and shown in full under This install · because we learn which features people use; never write "no telemetry".
- 2026-11-27 · Only main sends usage statistics, at most once a day; a send that fails is dropped, never retried in a loop · because it must never delay a start or a request.
- 2026-12-02 · The usage statistics line sits in the foot row of the setup page only, with no first-run prompt and no banner; it replaced the 2026-12-01 line on the sign-in, setup and password pages · because only an admin can turn the counts off, and everyone else saw it at every sign-in.
- 2026-12-03 · The foot row of the sign-in, password and no-access pages holds only a Docs link: no maker name, copyright line or version; it replaced "© year Offbeat Port · Docs" (2026-12-02) · because the install belongs to the customer, and the server gives the version to signed-in people only.
- 2026-12-01 · Backups leave base models out unless `--with-base-models` · because base weights dwarf the rest of the data.
- 2026-12-02 · Usage statistics go to `getminibrain.com/usage`, whose Worker checks them, limits each install's rate and passes them to our self-hosted OpenPanel; it replaced Workers Analytics Engine and sending straight to OpenPanel, both decided earlier that day · because OpenPanel charts the counts, installs talk only to getminibrain.com, and no secret may ship in the open-source code.
- 2026-12-02 · Resource alerts come only from main's own machine · because main serves the UI and the API, while busy training and serving pools are normal.
- 2026-12-02 · Notifications in v1: needs-action ones are raised from Health problems and resolve with them; outcomes go only to the person who started the run; nothing new is audited · because the bell should carry only what someone acts on.
- 2026-12-02 · Opening the bell marks notifications seen; only finished ones can be cleared · because a notification that needs action stays until its problem is resolved.
- 2026-12-03 · Infrastructure › Setup draws main, the gateway and the pools as columns in plain markup, one card per pool, never one per machine, and not on the obp-ui canvas · because a fleet of hundreds of machines is still a handful of pools, the Machines tab lists machines, and the canvas's layouts are built for another product's board.
- 2026-12-03 · Where each kind of file is kept is the Locations table on Infrastructure › Storage, without sizes; Setup holds only the diagram · because the Storage tab already shows every store's size.
- 2026-12-03 · The notifications panel has no All and Needs action tabs and no icon boxes · because the Needs action group already comes first, and the owner found the panel too busy.
- 2026-12-02 · Feature requests and problem reports go from the user menu to getminibrain.com, which emails them and stores nothing; offline, the dialog gives an email address instead · because we want to hear from users while looking for product-market fit.
- 2026-12-02 · What's new reads the changelog the wheel carries, offline; the star ask is one muted line and never a pop-up · because it must work air-gapped and not nag.

## UI

- (undated) · A model's page is one route for both kinds, with no ⋯ menu and no state-driven primary button · because actions stay in the same place on every model.
- (undated) · A model's status line is computed on the server: broken first, then ship, then improve, then start · because the page shows the one thing that matters most.
- (undated) · Monitoring uses line charts only, from one query per range, so the Overview, Monitoring and the Models list show the same numbers · because numbers that disagree lose trust.
- (undated) · The Playground is for trying models with the API's settings, not chat for end users · because the staff Chat app is that.
- (undated) · Every answer in the Playground and the review screens has thumbs-down and Correct it · because every bad answer should become data.
- (undated) · A component missing from obp-ui is added there, never copied into the app · because every app shares the kit.
- 2026-10-30 · Sidebar section titles are 12px uppercase · because the owner chose it, an exception to sentence-case labels and the 13px floor.
- 2026-11-02 · The theme is obp-ui's Cobalt preset, applied in `web/src/lib/theme.ts`; its tokens are never copied or overridden in `web/src/styles.css` · because the kit owns the tokens.
- 2026-11-04 · Cobalt's type pairing, Mona Sans and JetBrains Mono, through `obp-ui/fonts-alt.css` · because it is the preset's pairing.
- 2026-11-11 · The sidebar is Home, Explore, Create, Operate and Settings, follows the role, and its links are plain paths: no page carries a model into another · because each page means the same thing from anywhere.
- 2026-11-11 · Training, Evaluations, Feedback and Jobs cover every model, and a job has one canonical URL · because the same job must never have two pages.
- 2026-11-13 · One training run makes exactly one version, so the Training tab merged into Versions · because two tabs showed the same runs.
- 2026-11-13 · Create pages put the form in one card beside a sticky summary of consequences and cost · because the cost is visible before the click.
- 2026-11-13 · Forms take their row and group spacing from `FormRows`, never set per page · because spacing stays consistent and roomy.
- 2026-11-13 · Places are named by pool with `PoolLink`, never by hostname or "This machine" · because hostnames and "This machine" confused.
- 2026-11-13 · UX is built in the real product, with no prototype pages · because prototyping doubled the work.
- 2026-11-14 · Train vN stays enabled; a click with a problem marks the fields in red and focuses the first · because a disabled button does not say what is wrong.
- 2026-11-17 · The UI is desktop only: 1280px minimum, designed at 1440, checked at 1920 · because minibrain never runs on a phone.
- 2026-11-17 · Short lists, gauges and fact blocks go in 2-column grids; only wide tables span the full width · because wide panels are hard to read.
- 2026-11-18 · Every page or item header button carries a Tabler icon, Cancel included · because the owner asked for it on every header.
- 2026-12-01 · Discover opens a model in a side sheet, not a page of its own · because the list and its filters stay in view.
- 2026-12-01 · The sign-in card holds only the task, and the column's top is fixed · because nothing should move under the pointer when a hint opens.
- 2026-12-02 · Forgot password? opens a note beside the sign-in card: "Locked out?" and "Your admin can send you a link to set a new password." · because the owner picked it from three, and it says what the person gets: a link, not a password someone else chose.
- 2026-12-01 · The sign-in and setup pages draw a faint, static copy of getminibrain.com's contour lines; never inside the platform · because the owner approved this one exception to "no decoration".
- 2026-12-02 · The notifications bell sits beside the sidebar's collapse button, under the logo when the rail is collapsed; the version moved into the user menu · because it must be visible on every page without crowding the logo.
- 2026-12-02 · Status is the flexible column in the Models list · because its line carries the most text: what is deployed, a failure or the next step.
- 2026-12-02 · Data on its way is a skeleton shaped like it, from `web/src/components/Skeletons.tsx` on obp-ui's `Skeleton` and `Busy`: as tall as the content, shown only after 300 ms, static under reduced motion, in a region that says "Loading <what>" to screen readers; never a "Loading…" line, a spinner alone or a panel that shows zeros or "No … yet" before its data · because a fast load should show nothing and a slow one should not move the page when the data arrives.
- 2026-12-03 · Chart series and percentile lines clear 3:1 on the card and the page in both modes, and `text-primary` links on a selected row's `--accent` fill take `--accent-foreground` · because a light-mode pass found the third and fourth series, the p50 line and links in selected rows under WCAG AA.
- 2026-12-03 · A list that can outgrow one response pages on the server with search: jobs, requests, feedback, audit, accounts, index documents and Playground chats (whose encrypted names filter in the browser), 50 at a time (chats 100) by `cursor` with a `total`; lists bounded by what an install holds (models, versions, datasets, sources, keys, pools) load whole and filter in the browser; a capped list says "Showing N of M"; a picker over 50 choices searches · because a big install must stay quick and no list may stop at a limit without saying so.
- 2026-12-03 · Model Activity shows the latest 200 events and then says "Showing the latest 200 of N events"; older ones stay in the audit log, for admins only · because Activity is a model's recent story, and paging through every event is what the audit log is for.

## Code and process

- (undated) · ROADMAP.md is the technical plan; business content (customers, pricing, partners, investors, licence strategy) lives in a private repo · because this repo is public.
- (undated) · A user-facing change updates `handbook/product.md` and the user docs in the same commit, checked in CI · because the docs and the inventory never lag the product.
- (undated) · Python backend with a Vite SPA served by FastAPI, not TanStack Start, and no better-auth · because the backend is Python and better-auth is TypeScript-only.
- (undated) · The TypeScript API client is generated from FastAPI's OpenAPI schema, and `web/src/api/schema.d.ts` is never edited by hand · because one schema then defines both sides.
- (undated) · Backend tests run with a fake serving backend and download no models · because tests must stay fast and offline.
- (undated) · Schema changes are a new Alembic migration after `0001_baseline.py`; a migration the dev server may have applied is never edited, and only a squash into a new baseline rewrites them, resetting the dev data once · because the dev server migrates from the working tree.
- 2026-11-24 · A migration that shipped in a release is never edited again · because releases are public.
- 2026-12-02 · `docs/` is exactly the website; internal files live in `handbook/`, and `scripts/check_product.py` fails on any other page in `docs/` · because every fact lives in one place and the site publishes `docs/` as it is.
- 2026-12-02 · Outside contributions need the CLA in `CLA.md`, signed once by a comment on the first pull request through CLA assistant lite (pinned by SHA, signatures on the `cla-signatures` branch, the owner and bots allowlisted); the licensor is "the minibrain maintainers" until a company is formed, and the agreement passes to it · because every outside contribution then comes with clear rights from someone who said they are theirs to give, and nobody signs up to an outside service.
- 2026-12-02 · ROADMAP.md holds only what is not built yet and the principles; settled decisions live here · because agents read far less and git keeps the history.
- 2026-12-02 · Tests never bet on wall-clock time: one that crosses a freshness window (engines and workers seen in the last 30 seconds, nodes in the last 2 minutes) runs on the frozen `clock` fixture, the gateway's engine wait takes an injected clock and sleep, and a test derives its time windows from the moment it seeded · because the full suite runs for hours on a loaded machine, where a 30-second window or a 5-second bound fails at random.
- 2026-12-03 · A test that supervises a real engine process gives the silence watch an injected clock it advances only once the engine has printed, and stops the supervisor from the failure report so no restart reaches its checks · because a 1-second silence counted from the process start, and a restart 2 seconds after the first failure, both raced the test on a loaded machine.
- 2026-12-03 · The Index tab leads with its state and a sources → documents → chunks → each request line, with sources as cards and unreadable files counted on their source · because the questions people bring to it are "is it current" and "what does a request get", and a table of settings answered neither. PDF, Word and HTML file icons live in obp-ui's FileTypeIcon.
- 2026-12-03 · One-time hand-test checklists live outside the repo, and a bug found by hand gets a regression test in the commit that fixes it · because a checklist is dead once run, and the test suite should grow from real failures, not from porting every manual step.
- 2026-12-03 · The searchable picker (`PickSelect`: a Select that opens a search past 50 choices) lives in obp-ui, and Cobalt's light selected-row highlight is `#cce3f6` · because a missing component goes into the kit, and status colours on a selected row must clear AA even though tabs and the sidebar get paler.
- 2026-12-03 · First-run setup stays open until an admin exists, not until any account exists; single sign-on sign-ins with an unverified email or no mapped role keep being allowed with limited access · because a no-role sign-in before setup must not lock the install out of its setup link, and the owner chose limited access over refusal.

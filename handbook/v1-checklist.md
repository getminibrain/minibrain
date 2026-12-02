# v1 test checklist

Hands-on checks for the v1 features, one section per feature, in the order they were merged. Each step says what to
do and what you should see. **[GPU]** needs an NVIDIA machine (the GPU day), **[cluster]** a Kubernetes cluster,
**[paid]** an account with an outside provider. Tick a step when it behaves as described; note anything that does not.

## Deployment: Docker Compose, Helm and alert rules

Docs: `docs/install/compose.md`, `docs/install/kubernetes.md`, `docs/observability/alerts.md`.

- [ ] **[GPU]** On a GPU VM, follow `compose.md` › "Start the services" (`deploy/compose/`). `main` and `gateway` turn
  healthy, the worker prints an approval code, and after you approve it `gpu-01` appears in pool `gpu` under
  Infrastructure › Machines.
- [ ] **[GPU]** Deploy a model to pool `gpu` and call `http://127.0.0.1:8100/v1`. You get an answer, and the call is
  listed under Monitoring › Requests.
- [ ] **[GPU]** Restart `main` while calls run. The gateway keeps answering.
- [ ] In a fresh folder with `COMPOSE_PROFILES=postgres`, start the stack. Infrastructure › Setup shows Postgres.
- [ ] **[cluster]** `helm install` the chart in `deploy/helm/minibrain` with the default values, print the setup link
  and approve `minibrain-worker-gpu-0`. The worker pod holds one GPU.
- [ ] **[cluster]** Install with a copy of `values-postgres.yaml`. Both mains become ready, and Infrastructure ›
  Setup › Background loops shows one leader.
- [ ] **[cluster]** With the Prometheus Operator, turn on the chart's `metrics` values. Prometheus targets list
  `minibrain` and `minibrain-gateways`; deleting a gateway pod fires `MinibrainGatewayDown`.
- [ ] Run `promtool test rules deploy/prometheus/minibrain-alerts.test.yaml`. It prints SUCCESS.
- [ ] Open `/metrics` with metrics turned on and a problem showing on Home › Health. `minibrain_problems` counts it
  under its kind.

## MCP server

Docs: `docs/api/mcp.md`.

- [ ] Restart the dev server after pulling. Migration 0040 applies.
- [ ] API keys › Create key, All models, MCP access Builder. The secret dialog shows "Connect an agent" with a Claude
  Code command.
- [ ] Run that command, then `/mcp` in Claude Code. minibrain shows as connected with 15 tools.
- [ ] Ask Claude to list your datasets and models. They match the UI.
- [ ] Ask it to create a classify model on a dataset. It appears in the UI and version 0 is scored.
- [ ] Ask it to train v1 and follow the job. The job shows on the Jobs page and Claude reports its progress.
- [ ] Ask it to compare v1 with v0. You get the score change and how many rows got better or worse.
- [ ] Ask it to deploy v1. Claude asks permission first, then the model goes live.
- [ ] Ask the deployed model a question through Claude. You get its answer.
- [ ] Ask it to roll back. The previous live version comes back.
- [ ] Settings › Audit log, open one of those events. It shows you as the actor, the API key and its name, and
  Through: MCP.
- [ ] Create a Viewer MCP key and connect with it. 7 tools; asking to deploy answers "403: This needs the Builder
  role".
- [ ] Claude Desktop: use the config in `docs/api/mcp.md` and restart it. The tools appear.

## Backup, restore and shared tokens

Docs: `docs/install/upgrades.md`, `docs/install/data-folder.md`, `docs/reference/cli.md`.

- [ ] Start main once on your existing install. `secrets/gateway_token` is unchanged and joined workers keep
  running.
- [ ] `minibrain backup` while main runs prints "Backed up … files … It holds the master key with the data".
  Inside the extracted archive, `shasum -a 256 -c SHA256SUMS` shows every line OK.
- [ ] `minibrain restore <file>` into the same home without `--force` is refused with "… already holds data".
- [ ] Stop main, point `MINIBRAIN_HOME` at an empty folder and run `minibrain restore <file>`. It prints "Audit chain
  verified …" and "Secrets: N stored, N open".
- [ ] Start main there. Models, versions, API keys and connections are all present, and the old gateway token is
  still accepted.
- [ ] Two mains on one Postgres with the same `MINIBRAIN_MASTER_KEY_FILE`: `secrets/gateway_token` matches on both.

## Training methods: full fine-tuning, DPO and GRPO

Docs: `docs/guides/training.md`, `docs/guides/training-recipes.md`.

- [ ] (Mac) Train page: the Method menu lists five choices, each with a one-line purpose.
- [ ] (Mac) Pick DPO with no feedback. It shows "0 pairs … at least 20 needed", and Train gives the reason.
- [ ] (Mac) Accept 20 thumbs-down corrections on the Feedback page and pick DPO again. It shows 20 pairs. Train it:
  the version page shows Method: Preference tuning (DPO).
- [ ] (Mac) Pick GRPO. Rewards lists the model's graders, and Answers per prompt shows the cost.
- [ ] (Mac) Pick Full fine-tuning on a 16 GB Mac with Qwen3 0.6B. It refuses and names LoRA.
- [ ] **[GPU]** Full fine-tune an 8B model on an 80 GB GPU and compare the planned peak memory with the measured one.
  The version shows its weights' SHA-256, and the Playground answers it as `slug@N`.
- [ ] **[GPU]** DPO continuing an SFT version, then GRPO with the judge. Both are scored and deploy through the deploy
  rule.
- [ ] Export a full version. The archive is named `…-full-safetensors` and the model card says Full weights.
- [ ] **[GPU]** Train a LoRA beside a live model on one GPU. The job page's **Compute** panel names the pool, machine and
  GPU index, and **GPU memory** charts the run's memory, the live model's left out, against the planned peak; compare it
  with `nvidia-smi`. Set a price for the pool: Cost shows so far and in all; once finished, total time, GPU-hours and
  cost match the Training list.
- [ ] **[GPU]** Deploy a full fine-tuned version on an SGLang pool. Infrastructure shows an engine named `slug@N` on its
  own GPU, and `/v1` answers both `slug@N` and `slug`.
- [ ] **[GPU]** Promote a LoRA version of the same model, then roll back to the full one. Traffic moves to the base's
  engine and back, and the `slug@N` engine stops while the LoRA version is live.
- [ ] (Mac) Call `slug@N` for a full version in the Playground without deploying it. main starts a `slug@N` engine on
  MLX or transformers and it answers.

## Extract and Rewrite presets

Docs: `docs/guides/extract.md`, `docs/guides/rewrite.md`.

- [ ] Data › Add › Demo data › Demo invoice fields. A 300-row dataset appears.
- [ ] Models › Add model with Qwen3 0.6B and that dataset. Output shows "JSON fields · Extract · suggested" with a
  six-field schema. Create the model.
- [ ] Evaluation tab after version 0 is scored. The main score is JSON field match; Where it fails shows Wrong and
  By field; opening a row shows a Fields table; Expected answers shows two passed checks.
- [ ] Evaluations › v0. A Fields table, then Wrong fields.
- [ ] How it's scored › Answers › Edit: change `total` to `"string"` and save. Expected answers warns about 300
  rows.
- [ ] **[GPU]** Train v1 and compare it By field with the deployed v0.
- [ ] **[GPU]** Deploy, create a key and call `/v1/chat/completions` with an invoice text. The answer is JSON that
  matches the schema.
- [ ] Add Demo reply drafts, then Add model. Output shows "Rewritten text · Rewrite · suggested". After version 0 is
  scored, Evaluations › v0 › Rewrites shows the differences marked.
- [ ] **[GPU]** Settings › General › Judge model, pick a base, then Save and re-score. The judge comes first and its
  reasons appear in Rewrites.
- [ ] Answers › Edit: switch Rewrite to Free text and back. The preset follows each time.

## Reference models

Docs: `docs/guides/reference-models.md`.

- [ ] Settings › Security shows the Reference models policy, off. Settings › Reference models shows Add reference
  model disabled, with the reason.
- [ ] Turn the policy on. Add reference model becomes active.
- [ ] **[paid]** Add an OpenAI model (for example GPT-5 mini) with its key and list prices, then press Test. It says
  the model answered. Reopen Edit: the key shows only as "Set".
- [ ] **[paid]** Repeat for an Anthropic and a Google model.
- [ ] Settings › This install › Network lists each reference model's address as Allowed.
- [ ] On a model with data, Evaluation › Score reference models. The amber note names the provider and the number of
  rows that will be sent.
- [ ] **[paid]** Tick one and send. It moves from Scoring to Scored, a dashed line appears on Scores, and the headline
  compares it with your latest version.
- [ ] Versions still lists only your own versions, and Deploy offers no reference model.
- [ ] Settings › Audit log shows "Reference model scored" and "Rows sent to a reference model".
- [ ] Add a reference model with a wrong key and score it. The run fails with "refused the key (401)".
- [ ] Change the graders and re-score. Reference scores update with no new calls to the provider.
- [ ] Restart with `MINIBRAIN_OFFLINE=1`. The policy shows as locked off and the Evaluation panel says the install is
  offline.

## Rebase

Docs: `docs/guides/models.md` › Rebase.

- [ ] Have three models: one trained and live, one trained but not deployed, one prompt-only.
- [ ] Download a second base (for example Qwen3 1.7B) and open its page. "Rebase models" sits next to "Create custom
  model".
- [ ] **[GPU]** Click it. The dialog lists each model with what happens to it, such as "Rebuilds v1 (live) from Qwen3
  0.6B · Supervised fine-tuning (SFT)". Click "Rebase 3 models": you land on the rebase page with each model Queued,
  Training or Scoring.
- [ ] Cancel a row: it shows Cancelled. Retry requeues it.
- [ ] **[GPU]** When it finishes, each row shows score, p50 latency and cost against the old version, with "Passes" or
  "Below rule".
- [ ] **[GPU]** On a passing row, "Make vN live". The dialog says the model moves onto the new base; afterwards its
  earlier versions cannot be deployed. A row below the deploy rule has the button disabled, with the reason.
- [ ] Settings › Audit log shows Rebase started, Rebuilt version deployed and Model base switched, each linking to the
  rebase.
- [ ] Rebase onto a base no machine can train. Trained models show as Skipped with "does not fit for training…".

## Text-to-SQL

Docs: `docs/guides/text-to-sql.md`.

- [ ] Data › Add › Demo data › Demo shop questions, then Add model with that dataset. Output suggests "SQL query" and
  the database picker fills in "Demo shop".
- [ ] Create the model. Version 0 shows Scoring until the "Run SQL" job finishes, then an Execution match score.
- [ ] Evaluations › v0 › Queries: mismatches first, each with both queries, row counts and any error.
- [ ] Evaluation › What it's tested on: "Expected queries run and return rows", with 233 checked.
- [ ] How it's scored › Answers › Edit: the database, its schema and "Read the schema again".
- [ ] With a PostgreSQL connection (needs a server): create a model on it and score it, then try to delete the
  connection. It is refused, naming the model.
- [ ] With a MySQL connection: confirm queries run with a read-only database user. The MySQL path has no read-only
  transaction, so the statement check and a read-only user are the safeguards.

## Live scoring and general ability

Docs: `docs/guides/evaluation.md`, `docs/guides/monitoring.md`.

- [ ] On a model with Keep request inputs and answers off, Monitoring › Live score › "Score 100%" is refused. Turn
  the switch on and it saves.
- [ ] **[GPU]** Send about 20 `/v1` calls and wait a minute. The live score chart appears; on a free-text model with a
  judge, a judge job runs first.
- [ ] Low-scoring answers form groups under Failure modes. Open one and Send to review: the answers appear on the
  Feedback page, from "Live scoring".
- [ ] As a Viewer, groups show as numbered only, with no names or examples.
- [ ] **[GPU]** Train a version. Two "General ability" jobs run (the base and the version); the version page shows the
  change against the base, with a "Dropped over 2 pts" badge on a big drop.
- [ ] Evaluation › Deploy rule: turn on "General ability at most 2 points below v0", then deploy a version that dropped
  more. It is refused.
- [ ] Compare two versions: a General ability section appears, and in the model card too.
- [ ] On an older version, "Score general ability" queues a job.

## Data steps, personal-data report and transcripts

Docs: `docs/guides/data.md`.

- [ ] `uv sync --extra pii`, then `python -m spacy download en_core_web_sm`, then restart. Settings › Data › Personal
  data says "Presidio with en_core_web_sm".
- [ ] Upload a CSV with HTML, names, emails and phone numbers, then New dataset. The Transcripts tab shows a system
  prompt, the user turn and the answer.
- [ ] Steps: turn on Strip HTML and Scrub (Names: Replace with a fake, Emails: Replace with a fake, Phones: Mask).
  Transcripts show fake names, `@example.` addresses and `[phone number]`, each marked "Changed by …".
- [ ] Add the pattern `CUSTOMER_ID` = `CUST-\d{6}`. Quality lists "Customer_id" with a row count and highlighted values.
- [ ] Turn on Remove near duplicates, then Create. The dataset's Steps panel lists the steps, and Data quality shows
  counts per kind and highlighted rows.
- [ ] Open v1: the rows are scrubbed, and Steps shows rows before and after each step.
- [ ] Change a step and save: v2 is created.

## Config as code and trace IDs

Docs: `docs/guides/config-as-code.md`, `docs/observability/logs.md`.

- [ ] Create an API key with MCP access Builder.
- [ ] Upload `tickets.csv` and write a `minibrain.yaml` with `task: classify`, the SQL over `tickets` and `target:
  min_score: 0.85`.
- [ ] `MINIBRAIN_URL=… MINIBRAIN_API_KEY=… minibrain run minibrain.yaml; echo $?`. It prints a trace line, "created
  …", "scoring v0", perhaps "training v1", a verdict, and exits 0 or 1.
- [ ] Run it again: "no changes", the same verdict, and no new jobs.
- [ ] Add `teacher: x` to the file: exit code 2 with the reason.
- [ ] Model › Settings › Download minibrain.yaml, then run that file: "no changes".
- [ ] Each job's page shows the trace ID the run printed.
- [ ] Start main with `MINIBRAIN_LOG_FORMAT=json` and call `/v1` with a `traceparent` header. `X-Trace-ID` in the
  response matches it, the trace appears in main's and the engine's log lines, and searching for it in Monitoring ›
  Requests finds the call.

## TLS between gateways and engines

Docs: `docs/security/network.md`.

- [ ] Settings › This install › Network: Engine TLS reads On, with no Engine CA row yet.
- [ ] On a second machine, `minibrain worker --main https://<main> --pool gpu` with a join token, then deploy a model
  to pool `gpu`. The Engine CA row shows "1 live engine certificate", and the Audit log shows "Engine CA created"
  and "Engine certificate issued" for that machine.
- [ ] Infrastructure lists the engine at an `https://` address. A `/v1` call answers, and `curl -k
  https://<gpu-host>:<port>/health` gets 401.
- [ ] Drain and remove the machine: "Engine certificates revoked" is audited and the live count drops.
- [ ] Rejoin, then rotate the pool's join token: its certificates are revoked and the worker stops.
- [ ] Switch Engine TLS off: a warning shows, "Policy changed" is audited, and the engine restarts at an `http://`
  address. Switch it on again: `https://`.
- [ ] Start a worker in another pool advertising the same address: its model shows "an address serves one pool at a
  time".

## Upstream routes, distillation data and labelling

Docs: `docs/guides/reference-models.md`, `docs/guides/distillation.md`, `docs/guides/labelling.md`.

- [ ] Settings › Security: turn Reference models on. The Reference models page shows an Upstream routes section.
- [ ] **[paid]** Add a reference model and press Test: it answers.
- [ ] Add a route called `support-gpt` with Keep request inputs and answers on. This install › Network lists
  "Upstream route support-gpt to …".
- [ ] API keys › Create key: `support-gpt` can be picked.
- [ ] **[paid]** Call `/v1/chat/completions` with `model: support-gpt`, plain and with `stream: true`. You get the
  provider's answer, and Monitoring › Requests shows both calls with their content and trace IDs.
- [ ] Turn the policy off and call again: 403 with code `upstream_not_allowed`.
- [ ] Data › Add › Upstream route calls: the dialog counts the calls; Add calls, then Create dataset. Input and output
  are mapped.
- [ ] **[paid]** Add a Classify model on that dataset, then Evaluation › Score reference models.
- [ ] **[paid]** Upload a CSV with some empty labels and add a model on it. Feedback › Label rows: ask 3 times, check
  the cost estimate and the provider warning, then Start labelling. Rows marked "Answers disagree" come first.
- [ ] Audit log shows "Rows labelled by a reference model" and "Rows sent to a reference model".
- [ ] Restart with `MINIBRAIN_OFFLINE=1`: Label rows is disabled and route calls get 403.

## Your own RAG

Docs: `docs/guides/your-own-rag.md`.

- [ ] Upload a JSON Lines file with `question`, `passages` (a list of `{"title", "text"}`) and `answer` citing `[1]`.
  New dataset proposes `passages` as Context, and the preview's input ends with `Sources:` and `[1] title`.
- [ ] Add an Answer model on it. Version 0 is scored without syncing an index, and Evaluations shows Citation support
  and Cited.
- [ ] Evaluations › version › Answers and their sources lists each question's passages, with Cited, supports or Cited,
  unsupported.
- [ ] Train v1. Its version page shows Prompt layout: the system prompt, the user message with placeholders, a request
  body to copy and "The system prompt changed since v0".
- [ ] Copy the request body, fill in a question and two passages and send it to `/v1/chat/completions`: `citations`
  lists your two passages, the cited one marked.

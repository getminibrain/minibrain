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

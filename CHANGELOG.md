# Changelog

What changed in each minibrain release, newest first. Each version links to its
[GitHub release](https://github.com/getminibrain/minibrain/releases), with its files and signatures. To move to a
new version, see [Upgrades](https://getminibrain.com/docs/install/upgrades).

## Unreleased

### Fixed

- **Downloads wait out Hugging Face's rate limit.** When Hugging Face answered 429 (too many requests), a download
  tried once more within 30 seconds and then failed, although the limit lasts up to 5 minutes. It now waits as long as
  Hugging Face asks, then continues, and the message says that a free `HF_TOKEN` raises the limit. Adding a model from
  Hugging Face says when to try again.
- **Chat templates that use too much memory.** The rebase check stopped such a template but gave an empty reason; it
  now says it could not be rendered within 120 seconds and 2 GiB.

## [0.2.3](https://github.com/getminibrain/minibrain/releases/tag/v0.2.3) - 2026-12-30

### Highlights

- **Training on a Mac stays on the GPU.** Long training rows could hang Apple's GPU, and the run then started again on
  the CPU: on an M1 Pro, 4 of 5 runs of 512-token rows did, and now none do.
- **Larger models train on a Mac.** LoRA drops to 16-bit where 32-bit does not fit, so a 16 GB Mac trains Qwen3.5 2B on
  rows of 2,048 tokens.
- **A demo where training pays.** The demo model now sorts card payment questions into 10 intents, and training lifts
  Qwen3 0.6B from 55.3% to 94.0% on held-out rows in about 6 minutes on an M1 Pro.
- **Text in prompts stays text.** A model's control tokens written in a message, a passage or a training row are read as
  plain text, so they can no longer end a turn or open one.

### Added

- **16-bit LoRA on Apple GPUs.** SFT with LoRA holds the base in 16-bit when 32-bit does not fit; the adapter still
  trains in 32-bit. On an M1 Pro it reached the same held-out loss at the same speed. DPO, GRPO, full fine-tuning and
  bases with image or audio encoders stay in 32-bit.

### Changed

- **Memory plans on a Mac.** The plan for SFT with LoRA counts what a run really takes, the peak while the base loads
  included. Runs it refused although they fit now start, and runs that fit only by swapping to disk now train in 16-bit.
- **A demo where training pays.** The demo model and its dataset are now **Demo card payments**: 1,000 customer
  questions in 10 intents, from Banking77. On an Apple M1 Pro, training lifts Qwen3 0.6B from 55.3% to 94.0% on held-out
  rows in about 6 minutes. It replaces the travel intents, which the untrained base already got right; travel data and
  models you added stay. The docs' screenshots now show scores measured on real runs.
- **The installer names the usage counts.** It says that minibrain sends anonymous usage counts once a day and that
  `MINIBRAIN_TELEMETRY=0` turns them off, before it asks to start minibrain.
- **Less text on screen.** Page headers show data, dialogs describe themselves in one short sentence, and
  explanations moved to info tips. Warnings about deleting and live traffic stay in full.
- **Clearer screenshots in the docs.** Each one shows the whole window at one size with the page's address, and in a step
  a green outline and a large cursor mark what to click.

### Fixed

- **Training on a Mac hung the GPU.** Apple's matrix library hangs on one size of multiplication that the training
  loss used. The run then lost its checkpoints and started again on the CPU. minibrain now uses a smaller size, with the
  same results at the same speed.
- **Model loading on a Mac could lock up** while two threads read the weights. They now load one at a time.
- **Diverged training runs fail.** A run whose weights overflowed ended as a success and saved a version that could not
  answer. It now fails, says to lower the learning rate and saves no version. Runs split over several GPUs are not
  checked yet.
- **Deploy ends cleanly.** Right after a deploy started, the Deploy dialog showed a React error for a moment as it closed.
  The deploy itself was not affected.
- **Deletes at the same moment.** Deleting or undeploying a model, or deleting or promoting a version, just as another
  request deleted it failed with a server error. Two deletes at once are now one delete, what is already gone answers
  404, and any other change that loses such a race answers 409
  `Another request changed or deleted this at the same moment; reload and retry.`
- **GPU class across pools.** Models on one base deployed to different pools shared a GPU class: an Always on model
  in one pool kept the other pool's engine whole and never unloaded, and the model page named it as the setter. Each
  pool now runs its own engine, of the strongest class among that pool's models.
- **Qwen 4 as GGUF.** Qwen4 35B A3B's two GGUF variants, UD-Q4_K_XL (36 GB) and Q8_0 (60 GB), could not load: the
  llama-cpp-python minibrain installs cannot read Qwen 4's tokenizer, so a 36 GB download ended in "Could not load".
  They leave the catalogue until a llama-cpp-python release reads it; Qwen4 35B A3B and its FP8 copy stay. Installs
  from 0.2.2 drop them at their next catalogue check, except one already downloaded.

### Security

- **Text in prompts stays text.** A control token of the model written in a message, a tool result, a retrieved
  passage, an evaluation example or a training row, such as `<|im_end|>`, is read as text on every engine, in serving
  and in training: only the chat template ends a turn or opens one. A raw `/v1/completions` prompt is still sent as
  written.
- **pyarrow 26.0.1.** It fixes a critical flaw in unpacking Brotli-compressed files (CVE-2026-111497). minibrain reads
  uploaded Parquet files with DuckDB, whose copy of that code was already fixed in 0.2.2.

## [0.2.2](https://github.com/getminibrain/minibrain/releases/tag/v0.2.2) - 2026-12-21

### Highlights

- **GPU classes and On demand loading.** Each deployment is Always on, Fixed or On demand, so more models share a
  machine's GPUs: On demand models make room when other work needs it and load again on their next request, which
  waits for them.

  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/deploy-dark.webp">
    <img src="docs/assets/screenshots/deploy-light.webp" alt="The Deploy dialog for Banking support: version v1 on the automatic pool, which needs 2.2 of 48 GB on local, one replica of the 2 local has room for, and GPU class Always on, whole GPUs that are never unloaded" width="720">
  </picture>

- **Models larger than one GPU.** A model too large for one NVIDIA GPU splits across 2 to 16 GPUs of one machine,
  a machine runs one copy of a busy model on each of its GPUs, and training on several GPUs is in beta.

  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/machines-dark.webp">
    <img src="docs/assets/screenshots/machines-light.webp" alt="Infrastructure › Machines grouped by pool: local, with gpu-01 and its two L40S GPUs, and a100, with two machines of two A100 GPUs each, a bar for the memory in use on each GPU" width="720">
  </picture>

- **Tuned models keep their everyday answers.** SFT and full fine-tuning mix in a general instruction set bundled with
  minibrain, 10% of the rows by default, so a model trained on your task still answers everyday questions.

  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/train-parameters-dark.webp">
    <img src="docs/assets/screenshots/train-parameters-light.webp" alt="The Training panel on Balanced with its parameters open, General mix at 10%, about 1,390 general rows" width="720">
  </picture>

- **Re-answer logged inputs.** Keep only the inputs of your app's calls to OpenAI, Anthropic or Google, and have an
  open-weight model answer them for review, so you train on answers you are free to use.

  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/feedback-review-dark.webp">
    <img src="docs/assets/screenshots/feedback-review-light.webp" alt="Review feedback on Card support: an input, the model's answer, a suggested answer, and Accept, Edit answer, Reject and Skip, each with its key" width="720">
  </picture>

### Added

- **Re-answer logged inputs.** **Add upstream route calls** can keep only the inputs of an app's calls, so OpenAI's,
  Anthropic's or Google's answers are never stored, and the dataset's first version saves without answers. **Label
  rows** then has a reference model answer every row for review on **Feedback**, open-weight models listed first as
  recommended; accepted answers join the training data. `POST /api/sources/upstream-route` takes `keep_answers`.
- **Verify and repair a dataset version.** A read of a damaged file answers 409 naming it, and **Integrity** on the
  version's page shows the file's SHA-256 and marks it Damaged. **Verify file** reads the whole file now; **Repair**
  saves it again from the sources, query, sample and steps the version recorded, keeping it only when the rows hash
  the same, or says why it cannot. Repairs are in the audit log.
- **Qwen4 35B A3B as GGUF.** Two GGUF variants from Unsloth, UD-Q4_K_XL (36 GB) and Q8_0 (60 GB), run with llama.cpp
  on a 16 to 24 GB GPU or on a CPU with enough RAM.
- **13 more GGUF mixtures of experts.** GGUF variants from Unsloth for Qwen3.6 35B A3B, Qwen3.5 122B A10B and 397B
  A17B, Qwen3 Coder Next and 30B A3B, Qwen3 235B A22B, Gemma 4 26B A4B, GLM 4.5 Air, 4.7 Flash, 4.7 and 5.2, and
  gpt-oss 20b and 120b.
- **Experts in RAM.** A GGUF mixture of experts larger than its GPU runs there: llama.cpp keeps the shared layers and
  as many experts as fit on the GPU, and the rest in RAM. Deploy reads "Runs · experts partly in RAM", says how many
  layers keep their experts in RAM, and refuses when RAM cannot hold them.
- **GGUF for small GPUs.** When a pool's GPUs are too small for a base and its GGUF variant fits them, Deploy and
  Discover suggest the variant, as they already did on a pool with no GPU.
- **Memory in the catalogue.** The bundled catalogue gives each format's memory to run, on an NVIDIA GPU and on a Mac,
  and to train with LoRA and QLoRA, from the same estimates Discover shows; getminibrain.com/models lists them.
- **General mix.** SFT and full fine-tuning runs mix in `general-chat` v1, 2,798 English chats from OpenAssistant
  (Apache-2.0) bundled with minibrain and pinned by SHA-256, so it works air-gapped: 10% of the rows by default.
  **General mix** under the Train page's parameters and `general_share` in the training API set the share; 0 turns it
  off. The general rows are never scored, and the version's recipe, the job page, the model card and the AI bill of
  materials name the set and how many of its rows the run trained on.
- **Training on several GPUs, in beta.** A run that fits no single GPU trains on the fewest of 2, 4 or 8 GPUs of one
  machine, sharded with FSDP, with LoRA or full fine-tuning. The Train page plans memory per GPU, counting the 32-bit
  copies FSDP keeps of the trained weights, so a 14B full fine-tune on 80 GB GPUs plans 4 of them, and marks the plan
  Beta, since a sharded run can still need more than planned. The job page shows the memory of the run's fullest GPU
  against that plan.
- **GPU classes.** Each deployment picks one under **GPU class** in the **Deploy** dialog: **Always on** takes whole
  GPUs, **Fixed** reserves the GB you set on a shared GPU, and **On demand** packs onto any GPU with room for its
  minimum, the weights, adapter slots, engine overhead and one request at the deployment's **Longest request**. A
  reservation is all SGLang or vLLM uses on its GPU, a Fixed size below the minimum is refused with the minimum, a
  deploy that does not fit beside the pool's Always on and Fixed reservations is refused instead of overbooked, and
  engines that share a GPU start one at a time. A new deployment is Always on when its pool has a free GPU for it,
  otherwise On demand; the deploy API takes `gpu_class`, `memory_gb` and `longest_request`.
- **On demand loading.** Jobs and other models make room by unloading On demand models, least recently used first,
  and never take memory from Always on or Fixed; a training run looks for room for its whole plan before it starts
  smaller. An unloaded model reads **Unloaded · loads on the next request**, never down, and its next call, streamed
  or not, waits while it loads, up to the **Wait for a model to load** policy (5 minutes), then gets a 503 with
  `Retry-After` that says what the load waits for. The model's Activity has a line for each unload and load, and its
  **Monitoring** tab lists each load with its time to ready under **Loads on request**.
- **Models larger than one GPU.** A model that does not fit one NVIDIA GPU splits across 2, 4, 8 or 16 GPUs of one
  machine with tensor parallelism, on SGLang or vLLM. Discover, Add model and Deploy say how many GPUs it takes.
- **Several copies on one machine.** On NVIDIA machines a deployment's replicas take one GPU each, so a machine with
  2 GPUs runs 2 copies and one with 8 up to 8; replicas spread over the pool's machines first, and copies of one
  deployment never share a GPU.
- **What holds each GPU.** The machine sheet draws each GPU as a bar of what holds it, each model with its class and
  GB and each job with its GB, and lists what waits and why. Deploy, Discover and the machine sheet say how many GPUs
  a model takes and which GPUs each copy holds.

### Changed

- **Faster rows pages.** Paging through a dataset version's rows reads only the rows shown, since the version's row
  count, column types, example and stats are worked out once per file; each page of a 1.1 GB version took 3 s.
- **Add data in place of Train.** A model with no data shows **Add data**, which opens its data page, where **Train**
  was disabled; the **Add data** link under About opens it too.
- **Catalogue checks.** A catalogue check skips each model or format it cannot read, or that needs a newer minibrain
  (`min_version` on the model or, now, on one variant), and updates the rest, instead of failing on one entry. The
  job log names each one it skipped.
- **Catalogue address.** **Check for updates** and **Check every day** read the model catalogue from
  `https://getminibrain.com/catalog/v2.json`, where new models are published between releases. A Network allowlist
  that names getminibrain.com needs no change.
- **DeepSeek V3.** It is marked a mixture of experts, so its memory to train counts all 685B parameters.
- **GGUF under Approved publishers.** The default **Approved publishers** model source downloads a catalogue model's
  GGUF variants packaged by Unsloth, judging a variant by its catalogue model's publisher.
- **Coordinators on one database.** Coordinators sharing one Postgres database keep the GPUs they give out in the
  database, so no two give the same GPU to two engines, or to an engine and a job.
- **Live models.** A live model's status shows a dot with signal arcs in place of the slow comet.
- **Sign-in errors.** Sign-in, setup and set-password errors show their details full width, each label above its
  value.

### Fixed

- **Builds from a checkout.** An install from git, a wheel built from a checkout and `docker build .` from a fresh
  checkout stopped on a missing `THIRD_PARTY_NOTICES.md`; each now writes it.
- **Restarts no longer fail jobs.** Restarting minibrain while a download or a run was going counted as a failed
  attempt, and a second restart failed the job; a clean stop now hands the job back, queued again at once.
- **Two sign-ins at once.** Two sign-ins of one person at the same moment could fail one of them with a server error;
  both now get in.
- **Large dataset saves.** Saving a large dataset version held SQLite's write lock for minutes, so machines lost
  contact with the coordinator and `/v1` answered 503. A save now reads, checks and stores the rows before it writes
  to the database.
- **Blank SQL.** Blank or comment-only SQL is checked like any other query instead of failing with a server error.
- **Server folder paths.** A server folder path holding a NUL byte is refused with 422 instead of a server error.
- **Unknown catalogue variants.** An import naming a catalogue variant that does not exist answers 404 instead of a
  server error.
- **Jobs on NVIDIA GPUs.** Every scoring and training job on an NVIDIA GPU failed with "is not available in the local
  cache and Hugging Face Hub is in offline mode", because transformers fetched a kernel from the Hub. Jobs and engines
  now run with the Hub's kernels off.
- **Refusals on several GPUs.** A training plan refused on a machine with several GPUs read as if the machine had one
  GPU's memory in all; it now says the memory is on each GPU and, when the smallest plan is on one GPU, what the plan
  split over them needs on each.
- **SGLang 1.0.** SGLang 1.0 refused the engine's key file ("Config file must be YAML format"), so every SGLang engine
  restarted in a loop; minibrain now writes it as YAML.
- **GPU sharing leaves room.** With GPU sharing on, an engine took 82 to 89% of its GPU, so no other engine or
  training run fit beside it; it now takes the size of its GPU class.
- **Stopped engines free their GPU.** An SGLang engine stopped while it was still starting left its server running
  with the whole GPU, so the next engine there failed out of memory. Stopping an engine now ends its server and every
  process under it in any state, and a worker ends what a stopped engine left behind before it starts another.
- **Quiet stop while starting.** An SGLang or vLLM engine stopped while it started, such as an On demand model
  unloaded for a job, logged "could not load; falling back to transformers" with a traceback; the stop now ends the
  start quietly.
- **Crashes at start.** An SGLang or vLLM server that exited while it started was restarted quietly for up to 15
  minutes while its model read as loading. One that exits twice before it is ready now fails its engine with the
  cause, such as Out of memory, on the model's status and under **Home › Health**, and out of memory at start no
  longer falls back to `transformers`.
- **Slow first call.** The first call after an SGLang engine started could take over a minute while the model already
  read as ready; the engine now makes that first call itself before it reports ready, and logs how long it took.
- **Disk full.** A full disk while an engine copied its weights read "Could not fetch weights" with a traceback, and
  nothing tried again once there was space. The engine now reads **Disk full** with how much more the copy needs and
  where, does not start a copy that cannot fit, and goes on by itself once there is room.
- **One request ID.** A response through the front door carried two request IDs in `X-Request-ID`, the coordinator's
  and the gateway's, joined by a comma; it now carries the gateway's, which the coordinator logs too.
- **Escaped paths.** A path with escaped control characters got a 500 from the front door; it now goes on as the
  client escaped it and gets the coordinator's answer.
- **Playground labels.** The Playground showed a label with underscores, such as `get_virtual_card`, in italics;
  labels show as plain text.
- **Restore progress.** A restore's progress stopped up to 10 KB short of the archive's size; it now reaches it.

### Security

- **Host names.** `server.hosts` (or `MINIBRAIN_SERVER_HOSTS`) lists the host names the coordinator and gateways
  answer to; a request for any other name gets 421, so a web page that points a name of its own at minibrain (DNS
  rebinding) reaches nothing. `minibrain check` and `minibrain config check` warn when `auth.proxy` trusts an address
  on the machine and the list is empty.
- **Checked upgrades.** `minibrain upgrade` runs the `install.sh` of the release it installs, and only once it matches
  that release's `SHA256SUMS`; with cosign installed, `SHA256SUMS` must also carry the release workflow's signature.
- **Stored files checked on every read.** Every read of a stored file checks its SHA-256 against its ID, encrypted or
  not, so a file swapped in storage or stripped of its encryption fails with the file named. A file already checked
  is not hashed again while it is unchanged.
- **Locked-down Helm chart.** Every container runs with a read-only root file system, writing only to `/data` and a
  `/tmp` scratch volume, and `networkPolicy.enabled` adds NetworkPolicies that allow only minibrain's own traffic.
- **Connections.** A database or bucket connection never reaches a cloud metadata service or an unspecified,
  multicast or reserved address, however it is written; `::1` counts as this machine.
- **Diagnostics.** **Download diagnostics** also removes the HSM PIN, Vault credentials, and the single sign-on client
  secret and `/metrics` scrape token read from files; every download is in the audit log as `diagnostics.download`,
  with who took it.
- **Key provider outages.** Saving a connection while Vault, the HSM or AWS KMS cannot be reached answers 503 with the
  reason and stores nothing, instead of a server error.
- **Engine ports on loopback.** SGLang's rendezvous store, NCCL and Gloo listen only on `127.0.0.1`, also when a
  model splits across GPUs, where every SGLang engine held one port on all interfaces. vLLM's NCCL and Gloo sockets
  and, with vLLM 0.35.0, its rendezvous store are on loopback too.
- **Response headers.** Answers from `/api`, `/v1` and `/mcp` carry `Cache-Control: no-store`, and every response
  sets `Cross-Origin-Opener-Policy: same-origin` and a `Permissions-Policy` that turns off the camera, microphone,
  location, payments and USB devices; `/v1` answers carry them through the front door and standalone gateways too.
- **API reference page.** The HTML parser behind **API reference** moves to parse5 8.1.1, past an advisory
  (GHSA-wp8c-jm64-5g84, high) where crafted text could hang the page.

## [0.2.1](https://github.com/getminibrain/minibrain/releases/tag/v0.2.1) - 2026-12-16

### Highlights

- **Runs within the machine's memory.** Engines and jobs count their memory before they start: on a machine with no
  GPU or on a Mac, a job that does not fit waits for room or is refused with what it needs, instead of being killed.
  CPUs with bf16 load models at half the memory, and `minibrain check` names a GPU it cannot use and says why.
- **Upgrade, check and remove from the command line.** `minibrain upgrade` installs a newer release the way this one
  was installed, `--check` shows what is new first, and `--from` upgrades an air-gapped machine from a folder of
  wheels. `minibrain version`, `minibrain uninstall` and `minibrain config check` join them.
- **Safer by default.** Fixes across sign-in and roles, the SQL sandbox, key rotation, outbound connections, the
  gateway and the Helm chart, an outbound proxy setting for networks that need one, and a warning wherever a hosted
  provider's answers would become training data.

### Added

- `minibrain config check [FILE]` checks a `minibrain.yaml` the way the coordinator does at start, so a mistake
  shows before you deploy it; `admin`, `audit`, `config` and `keys` without an action list their actions.
- `MINIBRAIN_OUTBOUND_PROXY` sends reference model calls, upstream routes and downloads through a proxy, after the
  Network policy has allowed each destination; `MINIBRAIN_OUTBOUND_NO_PROXY` lists hosts reached directly.
- `minibrain upgrade` installs the latest release, or `--version`, the way minibrain was installed: it runs the
  installer for an installer or `uv tool` install, and prints the commands for Docker, pip and a checkout. `--check`
  lists each newer release with its highlights and installs nothing, and `--from ./wheels` upgrades an air-gapped
  install from a folder of wheels.
- `minibrain uninstall` removes an installer or `uv tool` install once minibrain is stopped, and deletes the data
  folder only with `--delete-data` or a typed `yes`; for Docker, pip and a checkout it prints the commands.
- `minibrain version` prints the installed version and says when a newer release is out; `minibrain --version` (or
  `-V`) prints the version alone.
- The installer takes `--extras postgres,qlora` (or `MINIBRAIN_EXTRAS`) to install optional extras.
- On a pool with no GPU, **Deploy** suggests the base's GGUF variant for a base model or a prompt-only version:
  llama.cpp runs it faster on a CPU.
- **Label rows**, **Add upstream route calls**, a source of route calls and any dataset built on one warn when the
  answers come from OpenAI, Anthropic, Google or Claude on Amazon Bedrock, whose terms forbid training other models on
  them, and suggest an open-weight teacher such as gpt-oss, DeepSeek, GLM or Qwen. The warning blocks nothing; scoring
  a reference model never shows it.

### Changed

- The installer's last lines name `minibrain upgrade` as the way to upgrade.
- The installer, and so `minibrain upgrade`, keeps the optional extras of the minibrain it replaces, such as
  `postgres` or `qlora`, instead of reinstalling without them.

- On a CPU with bf16 support (AVX512-BF16, AMX or Arm BF16), models load in bf16 for scoring and serving, half the
  RAM of 32-bit; `minibrain check` says which the machine does.
- On Linux, `minibrain check` names a GPU PyTorch cannot use, such as an integrated AMD Radeon, and says why or what
  to install, instead of `No GPU found`.
- On a machine with no GPU, engines and scoring, judging, general ability, export and training jobs count their RAM
  against 85% of the machine's: a job that does not fit beside what runs waits in the queue and says what holds the
  RAM, and one too large for every machine in its pool is refused with what it needs, instead of being killed by the
  system for running out of memory.
- When no machine has a GPU, general ability is no longer scored on its own, since it takes hours on a CPU; the
  version page offers **Score general ability (hours on CPU)** instead.
- On a Mac with Apple silicon, engines and scoring, judging, general ability, export and training jobs count their
  memory against the unified memory macOS lets the GPU use: a job that does not fit beside what runs waits and says
  what holds the memory, and one too large for every machine in its pool is refused with what it needs.

### Fixed

- A settings or redirect link with a malformed `#` anchor opens the page instead of failing; marking notifications
  read or clearing them says when it fails; a job's log that is cut off because the session ended takes you to sign
  in; **Jump to the last line** keeps following new lines until you scroll up; and a chart whose range is a single
  value draws one tick instead of hanging.
- The Prometheus alert rules group by `namespace`, so one install that stops answering alerts even when another
  install in the same Prometheus is up, and the chart's gateway rule looks only at its own namespace.
- Importing a model folder whose `config.json` or shard index is not valid JSON fails once with the file named, and
  the folder check says so; a model scored only on its test set gets a cost from that run; an AI bill of materials
  lists a full fine-tune's weights as weights, not a LoRA adapter, and a model that does not pick labels outputs
  text, with no labels on its card; a judge score another job stored meanwhile no longer fails the job.
- A backup copies the master key, secret files and `minibrain.yaml` as they are at the database snapshot, and a
  crashed `/v1` request's span records the exception class and stack trace without its message.
- The database holds each model, base model and upstream route at most once per API key, and one metrics scrape
  reads the coordinator's CPU, memory, disk and API time once.
- The coordinator remembers at most 4,096 file sizes and 256 file lists of stored files, forgets a file's size
  when the file is deleted, and forgets which engines a job made way for once the job ends.
- Searching dataset rows to add as test examples reads `%` and `_` as plain text, and a SQL answer ending in `;`
  followed by a comment runs as written.
- An answer ended by the **Longest call** policy is logged with status 504 instead of 499. A streamed answer closes
  its engine stream as soon as it ends, an engine stops generating as soon as its reader leaves, and a worker's
  engine socket, an engine server's client and an engine port that failed to start are released when they stop.
- A machine that collects its approval twice at once gets one machine credential and a 410 for the other request;
  an upstream route's call range without a time zone is read as UTC instead of failing.
- `minibrain keys rotate` and `minibrain keys encrypt-existing` refuse while a pass from Settings is queued or
  running, and hold the pass slot while they run, so the coordinator never starts a second pass beside them.
- A worker ends a job's bucket uploads when it loses the job, reaps a job that exits before reading its secrets
  and reports its exit, and finishes stopping its jobs and engines when a second stop signal arrives.
- Single sign-on refuses an ID token for several audiences that does not name minibrain's client in `azp`, and any
  token whose `azp` names another client; behind a listed proxy, the scheme comes from the last `X-Forwarded-Proto`
  value, the one the nearest proxy added.
- Every response carries a Content Security Policy that loads scripts, styles, fonts and requests from minibrain only,
  and HTTPS responses set Strict-Transport-Security; a standalone gateway on another release is refused by name when
  it reports demand, as on its other calls.
- An artifact that fails to unpack into the local cache leaves no temporary folder behind, and a half-written cache
  folder is replaced instead of being returned as if it were complete.
- `minibrain restore` refuses a SQLite database a running minibrain has open, moves the database into place when it
  is on another disk than the home folder, and ends in one line when SQLite or the final check fails; `minibrain
  backup` does too. Two backups taken before an upgrade in the same second are both kept.
- A notification that still needs action stays in the inbox until it is resolved, also after 30 days.
- A stopping coordinator lets its background work finish, for up to 10 seconds, before it gives up leadership and
  closes the database, and a stopping gateway sends the request logs it still holds.
- The document reader stops a file it cannot hand over within the time limit and closes its pipes when it stops;
  an embedding model's local copy is built beside the cached one and swapped in whole, so two syncs never read a
  half-written copy; a query to a PostgreSQL or MySQL connection that is stopped for time opens a fresh connection
  for the next one; and a data query that fails to open frees its DuckDB connection at once.
- **Label rows** reads a dataset whose SQL ends in `;` or a `--` comment, and labels a nested column as the same
  JSON text the model trains on, so accepted labels match their rows.
- An Iceberg table's metadata file is read up to 64 MiB, also once unzipped; a document in a folder or bucket is
  read only up to its size limit, even when it grew after it was listed; and an index file uploaded again under the
  same name deletes the copy it replaces.
- A folder or Delta source is checked against the allowed folders after following links each time it is read, a
  symbolic link in a Delta log is ignored, and a file in a folder replaced by a link is not opened.
- Each release image is built once, and its SBOM and vulnerability scan are made from the exact digest pushed to
  GHCR.
- The Helm chart refuses more than one coordinator without a shared master key (`masterKey.existingSecret`, or
  Vault, an HSM or KMS), refuses pool names Kubernetes cannot use or that give two pools the same name, scrapes
  coordinator and gateway pods that are not Ready, and alerts when no gateway is scraped at all.
- A confirm dialog whose action fails frees its button and stays open, instead of leaving the button spinning; a
  failed delete of a Playground preset, a breaking contract change or a breaking version shows its error there.
- The idle sign-out warning also appears when the idle limit is longer than an hour.
- **Add machine** waits for the pool's join tokens to load before **Continue**, so it never issues a new token
  for a pool that already has one.
- **Cancel** while replacing a secret header setting, such as the OpenTelemetry headers, no longer saves the
  half-typed value or clears the saved one.
- A training example whose prompt fills the whole sequence length is left out, since it has no answer left to
  learn, and a run of only such examples stops with that reason; a loss or score that is not a number is stored as
  empty, so it no longer breaks Postgres, the API or model cards.
- A version rebuilt by a rebase is scored on the test examples of the version it rebuilds, as the docs say, so
  examples added since, which may be in its training data, do not inflate its score.
- Deleting a base model waits for, or with **Cancel jobs** cancels, every job that uses it, including jobs that use
  it as a judge or to score another model, instead of only its own downloads and checks.
- Reading a GGUF file's chat template refuses a string over 16 MiB or arrays nested more than 8 deep, instead of
  trying to read it whole or failing the request.
- Deleting a version deletes its adapter or trained weights, unless another version, a source, a log or a queued
  job still uses them, and stored files are deleted only once the database change that frees them is committed.
- Coordinators sharing a Postgres database that start at the same moment take turns migrating and preparing it,
  instead of one of them failing to start.
- The requests chart over any range, however long or early, has about 60 points: past a year, each point covers
  several weeks.
- Gateway request metrics count every request that reaches no route under one `http_route` label, `_unmatched`,
  instead of one label per path asked for.
- `minibrain restore --force` on Postgres copies the database before dropping its tables and puts it back if the
  restore fails, instead of leaving it empty.
- Stopping an engine stops every process it started, a frozen engine is stopped with the vLLM or SGLang server it
  ran, and a vLLM or SGLang server that never becomes healthy is stopped before minibrain falls back to
  transformers, so none is left holding GPU memory.
- When the engine certificate authority or revocation list changes twice at once, gateways use the newest, instead
  of possibly keeping the older one.
- A database error while reading the encryption settings is reported, instead of being read for a second as no
  encryption policy.
- A worker's check-in, while it waits for a job, an open job log and an artifact upload no longer hold a database
  connection, so many idle workers cannot use up the coordinator's connections.
- `minibrain restore` shows any secret in the trusted settings it prints, such as a client secret, as `[redacted]`.
- A query with a long run of unclosed comments is refused at once, instead of holding the check for seconds.
- Artifact storage uses virtual-hosted bucket addresses only for an AWS endpoint (`amazonaws.com` or a host under it);
  any other endpoint whose name merely ends in those letters gets path-style addresses.
- An engine's failure in the Health panel shows its whole error, wrapped, instead of cutting it at two lines.
- A version's page says Versions once: the trail above its name links back to the list, and the second trail under
  the tabs is gone.
- Dataset SQL checks every function inside the arguments of `range`, `generate_series`, `unnest`, `json_each` and
  `json_tree` against the allowed list, refuses a file name or path in `FROM`, and counts nesting outside strings and
  comments only.
- Key rotation reseals reference models' API keys and cloud credentials too, so retiring the old key no longer leaves
  them unreadable.
- Changing an HTTPS JSON source's URL to another host, port or scheme asks for its header value again, and changing
  a connection's port or endpoint scheme, or lowering its SSL mode, asks for its secret again.
- An engine certificate always names its engine, and gateways refuse one that names none. An approved machine's
  engines announce themselves and ask for certificates only for that machine, and no machine re-registers another
  machine's engine in its pool.
- A call to `/internal` or `/mcp` with a revoked or expired credential, or a pending join request's key outside the
  join routes, reads at most 64 KiB of its body and never one of the four large-body slots.
- When an Admin stops being one, their API keys lose **All documents** and every access group they are not in, and a
  key never reads more documents than its creator may.
- Setting a single sign-on or proxy person to **No role** keeps them without a role, instead of giving them the role
  for new people.
- Text-to-SQL and database source queries refuse `UESCAPE` and side-effect functions called by a bracketed name
  (`[name](…)`).
- Reference model and upstream route calls connect directly to the address they checked, ignoring proxy variables,
  and refuse cloud metadata, link-local, multicast and reserved addresses. HTTPS JSON sources and engine addresses
  also refuse such addresses when IPv6 carries them (mapped, 6to4, Teredo) and AWS's IPv6 metadata address.
- Saving S3 storage at a new endpoint or region asks for the secret again.
- Upstream routes take `reasoning_effort` `minimal` and `xhigh` and pass them on, never send minibrain's `retrieval`
  field to the provider, and a streamed Bedrock tool call without arguments ends with `{}` as its arguments; a JSON
  schema answer is checked against `pattern` and `maxProperties` too.
- An upstream route's stream that the provider breaks off ends with an error event and `[DONE]`, one that carries a
  provider error (such as Bedrock's) is logged as failed instead of answered or closed, and a standalone gateway waits
  for route calls as long as the coordinator does.
- A streamed answer that an engine breaks off, cuts short or ends with an error now ends with an error instead of
  looking finished, the engine is set aside for a while as for a stall, and a stream that ends before its first
  token answers 503.
- A revoked key or a removed route can no longer reappear for a moment when two gateway configuration rebuilds
  overlap on the coordinator.
- An engine whose machine has no engine for its weights starts and reports that it cannot run, instead of
  restarting over and over, and the Playground's 503 when no engine answers no longer names internal addresses.
- A model whose source cannot be read (a file gone, a database that does not answer, a host the Network policy
  refuses) still opens, without the source's columns.
- Upload size limits, free-space checks, artifact uploads, job event streams and the longest-answer limit read the
  database and disks outside the server's event loop, so a slow database no longer stalls every other request.
- A list filter, such as `model` on requests and jobs or `target` on the audit log, takes up to 200 values and
  answers 422 beyond that, instead of a server error.
- Job and request filters read only plain digits as numbers, a list cursor carrying a number no column holds is
  refused, and a number too large for the database answers 422 instead of a server error.
- A bulk account change refused for one account leaves that account exactly as it was, and an API key and a change
  of its models are stored in one step with their audit event.
- A Vault address on plain `http://` is refused unless Vault runs on the same machine, and data keys wrapped under an
  earlier Transit mount or key are opened with that key, so changing `vault_mount` or `vault_key` no longer strands
  them.
- Two key providers on the same HSM token take turns on its session.
- S3 storage connects only to the address it resolved and checked, and refuses an endpoint that is or resolves to
  a link-local address such as a cloud metadata service.
- A safety model reads the tool calls in earlier assistant turns and, with `answers: true`, the answer's reasoning and
  tool calls too; a guarded call ending with a blank user message answers 400.
- An index's documents list shows only the documents the caller reads, a source in access groups they are not in
  shows without its path, files or columns, and only someone who reads all of a source's documents removes it.
- A model file leaves out the test examples, a suggested label leaves out the reference model's answer, and sending a
  failure mode to review is refused, for someone who does not read every document in the model's index.
- A model's kept inputs and answers, feedback, scored answers and job results stay with the people in the access groups
  of documents that left its index, when a source is removed, a sync drops a document or a document's groups change.
- Scrub personal data runs before Chunk long inputs, so a value split across pieces is still found; a kind set to
  keep no longer shields an overlapping one, dropping wins over masking, a cell too slow to check is masked or its
  row dropped, and an IBAN written with dashes gets a fake instead of failing the step.
- Model cards and AI bills of materials list rows per label only for models that pick labels, never another model's
  expected answers.
- A model's page shows a Viewer, or anyone who does not read every document in its index, the data checks without
  their example rows and tables.
- OpenTelemetry export that fails to start, for example on a bad CA bundle, is tried again on the next refresh
  instead of staying off until the settings change.
- With several coordinators on Postgres, jobs claimed on the same GPU machine take turns, so two coordinators
  cannot hand out the same GPU memory to two jobs at once.
- Two requests that store the same file at once, or mark, clear or mute the same notifications at once, both
  succeed instead of one failing with a server error.
- Undeploying or deleting a model no longer holds the SQLite database's write lock while it asks engines to drain,
  and the notifier checks storage and machines before it writes, so other writes do not wait on those calls.
- Full fine-tuning on a GPU without bf16, such as a T4 or V100, keeps the weights in 32-bit and trains in 16-bit
  mixed precision, instead of stopping on its first step.
- Scoring and the transformers engine run an imported model whose tokenizer has no padding token, stop at every
  end token its generation config lists, and refuse a prompt longer than the model's context with that reason.
- A version whose base model is being deleted can no longer be made live, and making a version live and deleting it
  at the same moment take turns on the version's row.
- A rebase of a Text-to-SQL model shows and cancels the job that runs its queries, not only its training and
  scoring jobs.
- A paused training run cancelled while someone resumes it stays cancelled, and a job stopped for running past its
  time limit no longer lists its attempt as one that will be retried.
- The Markdown model card of a cancelled version downloads instead of failing.
- **Duplicate** copies a Text-to-SQL model's database, so duplicating one works.
- **Settings › Storage** no longer suggests freeing an embedding model an index uses, counts a file shared by
  duplicated models or datasets once, and leaves out of a dataset's spare versions the rows a deleted dataset's
  version still serves to a model.
- A link in a model's answer in the Playground opens only http, https, mailto and relative targets; any other
  link shows as text.
- The page remembered for returning after sign-in never keeps a setup or password reset token, a password reset
  leaves its link out of the browser's back history, the platform shows a retry page instead of opening when it
  cannot check whether you are signed in, and single sign-on returns to the page you were on with all its filters
  after a failed attempt.
- The Jobs list stops checking every 2 seconds once the jobs it showed running have finished.
- A failed retry of a model's delete, undeploy or download on the Models list shows why in a toast, and a resize
  drag the browser cancels puts the width back and stops listening for the pointer.
- The Playground reads streamed answers whose server sends comments or Windows line endings and keeps the last
  piece when the stream ends without a blank line, stops a running answer when you leave the page, and opens a
  conversation when its address changes, as after Back.
- A dialog opened again no longer shows the error from its last attempt, across model, key, people, HTTPS source,
  deploy, health, preset and download dialogs.
- After a setting, an account, a key, a job action, a version delete or a dataset edit changes, every page that
  shows it updates, also when only part of a multi-step change went through.
- `install.sh --docker` removes an image whose signature does not verify and prints the run command with the
  verified image digest instead of a tag, and the installer checks the SHA-256 of the uv installer it runs, now pinned
  to one uv version.
- `scripts/verify_release.sh` and the release verification page check each image by the digest its signature
  names and its provenance only from the release workflow, and match file names in `SHA256SUMS` exactly.
- The Helm chart refuses a coordinator Ingress with TLS and no `coordinator.ingress.trustedProxies`, which
  `values-postgres.yaml` now sets.
- A release cleans its image build cache once per run, under the repository's own owner, and CI installs the
  profiler it runs as root by hash.

## [0.2.0](https://github.com/getminibrain/minibrain/releases/tag/v0.2.0) - 2026-12-14

### Highlights

- **Answers from your documents.** Give a model an index of uploads, folders, buckets or a table, PDF and Word
  included, and it answers with citations to the page, scored on how well the documents support each answer.

  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/index-dark.webp">
    <img src="docs/assets/screenshots/index-light.webp" alt="The Index tab of Policy answers: up to date, one table source with 5 documents in 10 chunks, the top 5 chunks within 2,000 tokens for each request, and the Demo HR policies source, readable by everyone" width="720">
  </picture>

- **Know the score before you train.** Test examples, a target score and reference models side by side tell you
  whether the untrained baseline is already good enough, and every version is compared on the same rows with its
  cost and latency.

  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/version-results-dark.webp">
    <img src="docs/assets/screenshots/version-results-light.webp" alt="Card support v1 opened from Evaluations: 94.0%, meets the 85% target, 38.7 points above v0, its cost per 1M tokens and p50 and p95 latency beside v0's, and each check of the deploy rule, met" width="720">
  </picture>

- **More ways to train, and pause any run.** Full fine-tuning, DPO and GRPO join LoRA, and a run can be paused and
  resumed from its checkpoint, with its GPU-hours and cost shown as it goes.

  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/training-run-dark.webp">
    <img src="docs/assets/screenshots/training-run-light.webp" alt="The Training panel of Card support v1: 110 of 110 steps, how long it took, its GPU-hours, cost and machine, and the loss chart with training and held-out loss" width="720">
  </picture>

- **Drive it from your agent.** Claude Code, Cursor and other agents add, train, compare and deploy your models over
  the MCP server, with an API key whose every change is audited.

- **Grow from one machine to many.** The coordinator, gateways and GPU workers run apart, across zones, each engine
  and job on whole GPUs, with Compose and Helm layouts to start from.

  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshots/machines-dark.webp">
    <img src="docs/assets/screenshots/machines-light.webp" alt="Infrastructure › Machines grouped by pool: local, with gpu-01 and its two L40S GPUs serving two models, and a100, with two machines of two A100 GPUs each, with the GPU memory, CPU and RAM each one uses" width="720">
  </picture>

### Added

- **Built-in data steps.** A dataset can strip HTML, split long text into chunks, scrub personal data and drop near
  duplicates, in that order, and each version records what every step did. The scrub keeps, masks, replaces with a
  consistent fake or drops each kind of personal data, now street addresses and postcodes too.
- **Personal data checks.** Every dataset version counts personal data by kind with the rows marked, finds names and
  places with Presidio and spaCy, which ship with every install, and takes your own patterns. Download the names model
  under **Settings › Data › Personal data**, or name one with `MINIBRAIN_PII_MODEL`.
- **Columns proposed for each preset.** Picking a source proposes the input, the answer or the chat turns for the preset
  the data looks like. **Pick columns** takes several inputs, context columns, JSON answer fields, filters, held-out
  rows and chat turns, and shows the SQL it writes; **Back to columns** reads simple SQL back.
- **Compare dataset versions.** Two versions open on a page of their own with the label shifts, how each was made and
  every added, removed or relabelled row.
- **Source column changes.** When a source's columns change, the dataset says how, offers the likely replacement for a
  column that is gone ("Use body as the input?") and refuses a version that would lose one (`POST
  /api/datasets/{slug}/schema`, `POST /api/datasets/{slug}/schema/swap`).
- **HTTPS JSON sources.** **Data › Add › HTTPS JSON** reads the rows of an `https://` address that answers with JSON, at
  a path such as `data.items`, with an optional header stored encrypted. Each read is one `GET` of up to 64 MB within
  the Network policy (`POST /api/sources/https`).
- **Send rows from a script.** An API key on all models with Builder MCP access can upload to `POST /api/sources`, and
  `name_taken=replace` replaces a file in place. The data guide has `curl`, Python, cron and Airflow recipes.
- **Demo data on request.** **Add demo data**, on a fresh Home, an empty Data page and an empty Models list, adds the
  demo sources and datasets (travel intents, Banking77, CLINC150, invoice fields, reply drafts, shop questions and HR
  policies), the large sets and a demo classifier, all marked **Demo** (`POST /api/demo-data`).
- **Extract, Rewrite and Text-to-SQL.** Extract turns text into JSON fields held to a schema and scores them field by
  field. Rewrite puts text in your house style, scored against your rewrites and by a judge. Text-to-SQL writes one
  read-only query for a PostgreSQL or MySQL database, or the demo shop, and is scored by running it; each has its own
  view on **Evaluations**.
- **Answers from your documents.** A model can have an index of uploads, server folders, buckets or a table, synced
  incrementally, searched by meaning and by keyword, and read from PDF and Word files too. Answers come back with
  `citations`, page numbers included, and the Answer preset is scored on its citations and on how well the documents
  support it.
- **Access groups.** An index's documents can be limited to access groups that accounts and API keys hold, given by an
  admin or sent by your identity provider. Search, the Playground, `/v1` and MCP read as the caller, and a document with
  no group is open to everyone who may call the model (`access_groups`).
- **Train for your own RAG.** A dataset's **Context** columns lay their passages below the input as numbered sources,
  the version page shows the **Prompt layout** to send, and citations are scored on those passages. A call whose message
  carries numbered `Sources:` gets `citations` back ([Your own RAG](https://getminibrain.com/docs/guides/your-own-rag)).
- **Start a model with no data.** **Add model** takes **No data yet**: v0 is the base with its instructions, reads **Not
  scored** and deploys as it is unless the deploy rule needs a score. Adding test examples or the first dataset scores
  v0 at once, and the MCP `add_model` tool works the same.
- **Download from Discover.** A catalogue model opens in a side panel with its formats, memory and fit per pool, licence
  and lineage, and an admin downloads a format there after accepting its licence. **Remove download** frees a base's
  files, refused while anything needs it, and names the indexes an embedding model would leave without search.
- **Newer models in the catalogue.** Qwen3.5, Qwen3.6, Qwen3.8, Qwen3 Coder Next, Granite 4.2, OLMo 3, GLM-4.7 to
  GLM-5.2, Gemma 4 (text only) and Granite Embedding R2 join, with **Tools** and **Reasoning** marked where minibrain
  reads them; LoRA on a base with image or audio encoders trains its language model only. **Check for updates** under
  **Settings › Models** reads the catalogue on getminibrain.com and leaves out entries for a newer release.
- **Fast kernels for linear attention.** The CUDA image carries flash-linear-attention and causal-conv1d, so Qwen3.5,
  Qwen3.6, Qwen3.8 and Qwen3 Coder Next train and answer on their fast kernels (not yet checked on a GPU).
- **Rebase onto a newer base.** **Rebase models** rebuilds custom models on a new base with the same data and settings,
  scores each against the version it replaces and lets you promote the winners; nothing goes live on its own.
- **Config as code.** A model can live in a `model.yaml` next to your code: `minibrain run model.yaml` creates or
  updates it, scores the baseline and trains when it misses the target, with exit codes for CI. **Download model.yaml**
  on a model's **Settings** tab writes the file, Text-to-SQL with its database included.
- **Download missing.** After a restore made without base models, **Models** shows one line with **Download missing**,
  which fetches every base's missing files at once, and admins get a notification.
- **Data sent outside.** A model whose rows went to a provider outside your network says so under its name, such as
  **Data sent to OpenAI**, with each run, its rows, date and job on hover (`data_sent` on `GET /api/models`).
- **Full fine-tuning, DPO and GRPO.** Beside LoRA, train all the weights, tune on preference pairs from accepted
  feedback corrections (at least 20), or reinforce with your graders as rewards. All three carry a **Beta** badge, and a
  fully fine-tuned version serves on its own engine on every engine kind.
- **Pause and resume training.** **Pause** saves a checkpoint and frees the GPU, and **Resume** continues from that step
  on the machine that holds it; a run retried after a crash resumes from its last checkpoint too. Jobs and Training
  pause or resume runs in bulk, and MCP has `pause_job` and `resume_job`.
- **A run's compute and cost.** A training run names its pool, machine and GPU, the time left, and its GPU-hours and
  cost at the pool's price from **Settings › Compute › Compute prices**, with GPU memory charted against the plan (`GET
  /api/jobs/{job_id}/usage`).
- **Where a queued job will run.** A queued job lists each pool it can use with its machines, free GPU memory, the jobs
  ahead and why it waits, such as "Needs 14 GB, 6.0 GB free (live model Fast Orchid v3 holds 8.0 GB)".
- **Longer instructions.** Instructions take up to 32,000 characters, counted with the base's own tokenizer against its
  context window, in a large editor with an outline, search and the changes against the current instructions.
- **Test examples.** Every version is scored on the model's test examples on top of its held-out rows, and no version
  trains on them. **Add test examples** on the **Evaluation** tab writes them, imports a JSON Lines, JSON, CSV or TSV
  file, picks dataset rows or opens the Playground.
- **Target score.** Set a target such as 85% label accuracy under **How it's scored**: when v0 meets it the model says
  no training is needed and offers **Deploy v0**, and the deploy rule requires it (`PUT /api/models/{name}/target`).
- **The headline.** One line per scored version against the target, the live version and the best reference model, with
  cost per 1M tokens and p50 latency, on the version page, **Evaluations** and the model card.
- **Reference models.** Score OpenAI, Anthropic, Google, Claude on Amazon Bedrock or any OpenAI-compatible endpoint on
  v0's held-out rows beside your versions, at their list price. Admins add them under **Settings › Reference models**;
  they are off by default and off offline, and a private endpoint can be marked **Inside your network**.
- **Live scoring and failure modes.** On a model's **Monitoring** tab, score a share of live answers against the
  held-out score. Low-scoring answers are grouped as failure modes that can become test examples, and Health flags a
  live score 10 points under.
- **General ability.** Every version is also scored offline on instruction following, maths word problems and general
  knowledge, with a warning when it drops more than 5 points below its base. The deploy rule can require it, and these
  runs wait behind your own jobs.
- **MCP server.** Claude Code, Claude Desktop, Cursor and other agents list, add, train, compare, deploy and call your
  models over `/mcp` or `minibrain mcp`, with an API key that has MCP access; every change is audited under the key. An
  agent is told which key a missing tool needs ([MCP
  quickstart](https://getminibrain.com/docs/get-started/mcp-quickstart), [MCP
  tools](https://getminibrain.com/docs/reference/mcp-tools)).
- **Upstream routes and distillation.** Give a reference model an API name and your apps call it through minibrain,
  under your keys and logs. Its kept calls become a dataset, so a model trained on them is scored beside the reference
  model on the same rows.
- **Label rows with a reference model.** Rows without answers go to a reference model with the model's instructions,
  estimated at list price first, and the answers wait for review. Up to 10 recently corrected answers go with each row
  as examples (`plan.corrections`).
- **Tool calls and thinking for newer models.** Qwen3.5 and later, Qwen3 Coder, Granite 4.2, Nemotron 3.5 and GLM-4.5 to
  GLM-5.2 return OpenAI `tool_calls`, streamed too, and `reasoning_effort` turns their thinking on and off, with the
  thought in `reasoning_content`.
- **Trace IDs.** Every request carries a W3C trace through gateways, engines and jobs, answers with `X-Trace-ID`, writes
  `trace_id` in JSON logs and can be found under **Monitoring › Requests**.
- **Try any model in the Playground.** A model with no engine loads on a serving pool with your first message and
  unloads after 15 idle minutes or on **Unload**. The picker says where each model runs, and a waiting message says why
  (`GET /api/playground/status`, `POST /api/playground/unload`).
- **Suggested labels.** Reviewing a labelled answer offers up to three labels on keys 1 to 3: the model's answer, a
  reference model's and the label it is most often confused with, with **Other…** (O) to search every label
  (`suggested_labels`).
- **Notifications.** A bell shows what needs action, kept until it is fixed, and how your own runs ended, such as "Fast
  Orchid v7: 91.2%, +3.1 vs live" with **Deploy v7**. Mute any kind under **Settings › Preferences** (`GET
  /api/notifications`).
- **Resource alerts.** Admins hear when the coordinator's own machine stays short of CPU, memory, disk or API speed, set
  under **Settings › Compute › Resource alerts** (the `coordinator_busy_percent`, `coordinator_busy_minutes`,
  `coordinator_disk_free_gb` and `coordinator_api_p95_ms` policies), with metrics and alert rules to match.
- **Prometheus alert rules.** Rules with a runbook each cover the coordinator or a gateway down, a live model without a
  replica, errors, latency, disks, offline machines, the job queue and the audit chain; `/metrics` adds
  `minibrain_problems`.
- **Why an engine failed.** A failed engine says why wherever it shows (out of memory, weights missing, port in use, did
  not start in time and more), with what to do, its last lines, **View engine log** and **Retry**. An engine that stops
  responding is restarted after 2 minutes.
- **Coordinator, gateways and workers.** `minibrain coordinator` runs the UI, `/api`, the database and downloads,
  `minibrain gateway` answers `/v1` on its own, and `minibrain worker` runs the jobs and engines of a GPU machine;
  `minibrain serve` still runs all three behind one address
  ([Architecture](https://getminibrain.com/docs/reference/architecture)).
- **Zones.** Start workers and gateways with `--zone`: a model's copies spread across zones and each gateway calls its
  own zone first.
- **Compose and Helm.** `deploy/compose/compose.yaml` runs the coordinator, a gateway and a GPU worker in their own
  containers, with Postgres as an option, and a Helm chart runs them on Kubernetes with example values for Postgres and
  air-gapped clusters.
- **Machine charts and panel.** A machine's panel under **Infrastructure** shows its hardware, up to 5 models with their
  state, an hour of CPU, GPU and memory charts (Macs report GPU busy too), its jobs and how it joined. A machine that
  runs only a gateway has its own row with its address and check-in (`GET /api/compute/gateways`).
- **Split a machine's GPUs.** `minibrain worker --gpus device=0,1` uses only those NVIDIA GPUs, so one machine can serve
  two pools; two workers sharing a machine's GPUs raise a **Shared machine** warning.
- **Single sign-on.** Map roles from Microsoft Entra ID app roles (`groups_claim: roles`), take emails without
  `email_verified` with `trust_email: true`, and show only the provider's button while no account has a password. The
  audit log records failed single sign-ons with their reason and roles that change at the provider.
- **Accounts at scale.** **Settings › Accounts** searches, sorts, filters by role and status, loads people as you
  scroll, and changes the role of, turns off or turns on many people at once (`POST /api/accounts/bulk`).
- **Backup and restore.** `minibrain backup` writes the database, data and settings to one archive while minibrain runs,
  with progress; the master key stays out unless `--with-master-key`, and the backup says where it is. `minibrain
  restore` checks the archive, schema and key before it writes anything.
- **Backup before upgrading.** The coordinator copies a SQLite database to `backups/` in the home folder before it
  migrates, keeping the last three, and stops without migrating if the copy fails (`MINIBRAIN_UPGRADE_BACKUP=0` skips
  it). **Upgrades** in the docs explains rolling back.
- **Usage statistics.** The coordinator sends anonymous counts once a day to getminibrain.com: the version, platform,
  engines, features used and ranges such as `10-99`, never prompts, data, names or keys. Turn them off with
  `MINIBRAIN_TELEMETRY=0`, `telemetry: false`, the switch under **Settings › Observability** or offline mode; **Show
  what is sent** shows the last payload ([Usage
  statistics](https://getminibrain.com/docs/observability/usage-statistics)).
- **What's new and feedback.** **What's new** in the menu under your name shows the highlights of the release you run,
  read offline from the changelog it ships with, and admins get one notification after an upgrade. **Send feedback** in
  the same menu requests a feature or reports a problem.
- **Install name.** An admin can name the install under **Settings › This install**, such as "Acme · production"; the
  sign-in pages show it under the logo and in the tab title.
- **Commands by task.** `minibrain` or `minibrain help` lists every command by task with the docs link, each command's
  `--help` says what it does and its defaults, and `serve`, `coordinator`, `worker` and `gateway` start with one line
  naming the version, the address or pool and the home folder.
- **Third-party notices.** `THIRD_PARTY_NOTICES.md` lists every Python and web dependency with its version and licence
  text, and ships with each release, the wheel and the Docker image.
- **Verify the PyPI files.** The wheel and sdist on PyPI carry an attestation from the release workflow, checked with
  `pypi-attestations verify pypi`, and each release's notes give the PyPI install and verify commands ([Verify a
  release](https://getminibrain.com/docs/install/verify-release#verify-the-wheel-from-pypi)).
- **Docs at getminibrain.com.** The docs moved to [getminibrain.com/docs](https://getminibrain.com/docs), one short page
  per topic with screenshots in light and dark, an interactive architecture diagram, a guide for every preset and the
  MCP quickstart.
- **Contributing.** [CONTRIBUTING.md](https://github.com/getminibrain/minibrain/blob/main/CONTRIBUTING.md) says how to
  send a pull request, a first one asks its author to sign the contributor licence agreement by a comment, and new
  issues start from a short **Bug report** or **Feature request** form.
- **Qwen 4.** Qwen4 35B A3B and its FP8 copy are in the catalogue. Until your vLLM or SGLang release supports it, the
  slower `transformers` engine serves it, and a supporting release speeds it up with no change on your side.

### Changed

- **Dataset editor.** The editor builds in three tabs beside the preview, Query (Pick columns or Write SQL), Steps and
  Details, and the title bar keeps only Run, Cancel and Save. A dataset's rows and a model's training rows preview after
  the steps, as chats with the system prompt.
- **Folders and uploads.** Deleting a folder deletes the folders and datasets in it after a confirm that counts them,
  and is refused while a model uses one; it used to move them up a level. Uploading a file under a taken name defaults
  to **Replace**, and its datasets then offer **Update**.
- **Pickers.** Picking a dataset, source, model, base, judge or reference model opens a dialog with search, at any
  length of list; **Data › Add** no longer has **From sources**, as ticked sources still make a dataset.
- **Add model.** **Add model** is two panels, **Model** (the base with its format, state, licence and fit advice, then
  the name) and **Task** (dataset, output and instructions as cards with **Change**), beside a summary. It no longer
  asks for test examples, shows **Output** from the start and keeps a choice made before the dataset, and starts on **No
  data yet** when the install has no datasets.
- **Discover offline.** Offline, Discover shows a quiet **Offline** mark instead of a banner, and `minibrain serve` says
  at start what `MINIBRAIN_OFFLINE=1` turns off.
- **Model page.** The title is the model's name alone, with the API name in **About** and **Use › Connect**. One status
  line under the name holds its problems, work in progress such as "Training v4 · 40% · about 3 min" and the deployment,
  each linked to its reason or job, and tags and the description edit in a dialog.
- **Model activity.** **Activity** is a table by day of when, who, what, version and details, and the **Overview** shows
  the latest activity above its versions, each with its model card on hover.
- **Next step.** A model suggests training again only with a reason, new answers from feedback or new data, and says
  which.
- **Forms.** Every create and edit form reads like **Add model**: instructions grow to 15 lines and open a large editor,
  and labels are typed as chips.
- **Deploy and undeploy.** A live model's page has **Undeploy** next to **Deploy**, a live version can be deleted after
  undeploying it, and a model whose base is still downloading says so with **Deploy** greyed out until it is here.
- **Models list.** A deployed model's status leads with its serving state, live version and pool ("Deployed · v3 on
  local"); one whose engine is not running reads **Down** with the reason, in red. Its columns fit their content, resize
  by dragging and are remembered.
- **Train page.** **Train** is one form of sections: method, data, training, instructions and pool. It recommends
  Supervised (SFT), keeps DPO, full fine-tuning and GRPO under **More methods**, starts on the **Balanced** preset with
  the parameters folded, shows the GPU memory live models hold, and names one reason by the button when a run cannot
  start.
- **Running versions.** A running training or scoring pulses and shows its share, time left, GPU-hours and GPU memory,
  and the models list keeps running versions in view.
- **Version page.** A version's status sits at the right of its **Summary**, and a failed or cancelled version shows the
  step that stopped, the reason, **View logs** and **Retry** in a box under the header. Its **Evaluation** shows the
  scores beside each deploy rule check with Met or Not met, then labels or fields, then the Fixed, Broke and Wrong rows;
  what changed from the compared version shows the two biggest changes and **+N more**.
- **Evaluation tab.** The tab reads Scores, Where it fails, How it's scored, Test examples, then Reference models. **How
  it's scored** is a summary with pencils that open the answers, graders, judge rubric and deploy rule, read-only for
  Viewers.
- **Evaluations.** Each model's row shows its avatar and measure, its live version and its latest candidate; **Score**,
  status and **Deploy vN** have their own columns, unscored versions read **Not scored**, and a search and filters sit
  above.
- **Deploy rule thresholds.** A threshold must name a metric the model's graders produce: one on another name, a typo or
  a latency such as `latency_p95_ms` is refused with the metrics to pick, and one already saved shows a warning. Before,
  it silently failed every version.
- **General ability warning.** General ability warns when a version drops more than 5 points below its base, not 2,
  since a score on 200 questions moves by about 2 points by chance.
- **Judge model.** The judge pickers end with recommended judges that fit your machines and are not downloaded yet, and
  picking one opens it in Discover.
- **Index tab.** The **Index** tab is a summary and its documents: one switch says whether answers use the index, with
  **Only answer from the documents** under it, **Try a search**, **Add source** and **Sync** at the top, and a gear for
  chunks, token budget and the embedding model. Removing a source removes its documents at once, a sync drops files
  deleted from a folder, and a data source an index reads cannot be deleted.
- **Busy models.** A model past its limit of calls at once answers 503 with `Retry-After` instead of slowing the
  platform (`MINIBRAIN_GATEWAY_CONCURRENCY`), as does a model whose engine is still starting, and the Playground runs on
  8 threads of its own. Only live models stay loaded: a model you only tried or scored unloads after 15 idle minutes.
- **Stuck engines.** A gateway stops waiting for an engine that sends nothing for 60 seconds, before or during an
  answer, and moves on to another copy.
- **Playground.** Enter sends and Shift+Enter starts a new line, the Playground opens on a live model, and every model
  in the picker links to its page.
- **API keys.** Builders create keys for all models and keys with MCP access, which expire within 90 days, and **Create
  key** asks for the name, models, documents, agents and expiry with the details in tooltips. A new key ends in
  **Connect**, shown once with API snippets and an **Agent (MCP)** tab for nine agents.
- **Monitoring.** **Requests** names each model by its name and version, with the API name on hover, the **Tokens**
  chart draws a line per model, and chart axes fall on round steps with marker labels that never print over each other.
- **Home.** Home follows your path from data to requests with live counts and the next step, lists your models with
  their state, score and traffic, puts running jobs first, and shows every Health check. **Evaluated** counts every
  scored version, v0 included.
- **Notifications bell.** The bell sits beside the sidebar's collapse button with a dot for unread notifications;
  opening it counts as seeing them, and finished ones clear with **✕** or **Clear all**, for you alone.
- **The coordinator.** What was called main is the coordinator everywhere: commands, the UI, metrics, alerts and
  settings, which an upgrade renames for you. It runs downloads, imports, SQL and reference model calls itself, and
  workers take GPU jobs only.
- **Whole GPUs.** On NVIDIA machines each engine and each training or scoring job takes a whole idle GPU and waits for
  one; **GPU sharing** under **Settings › Compute** lets them share when the model fits in what is left. A live model
  alone on a GPU keeps almost all of it, and a run that needs more than it was given stops itself instead of the live
  model.
- **Placement by free port.** A model goes to another machine of its pool when one has run out of engine ports, waits
  only when none has one ("Waiting for a free port on gpu-01"), and stays on the machine that already runs it.
- **Infrastructure.** **Setup** draws the coordinator, the gateway and each pool as columns, and where files are kept
  moved to **Storage › Locations**. Every machine row names what runs on it (Coordinator, Worker, "Worker · jobs only",
  "· gateway"), and its actions show its state with a coloured dot.
- **Health and disks.** Health warns about a disk only below **Free disk below** in **Settings › Compute**, 20 GB by
  default on every disk, instead of 10 GB or 10% of the disk, and names it by its mount. **Free up space** leaves demo
  uploads and uploads an index reads alone.
- **Jobs.** A general ability run reads "Scoring v0 · general ability", hovering a job's kind says what it does, a
  finished job's log opens at its last line, and **Repair** is **Download again** (or **Import again** for an imported
  base).
- **Lists.** Every list column explains itself in a tooltip on its header, every filtered list says how many rows it
  keeps, filters are menus of checkboxes beside the search, and long lists load as you scroll or say what they leave out
  instead of stopping at a limit.
- **Loading and buttons.** Pages show a grey outline of what is coming instead of "Loading…", after 300 ms, and a
  working button shows a spinner in place of its label.
- **Settings.** Settings is five groups of small pages: **Your account** (Profile, Preferences), **Install** (Compute,
  Observability, This install), **Access** (Accounts, Sign-in), **Models and data** (Models, Reference models,
  Connections, Data, Storage) and **Security** (Network, Encryption, Audit log, Request logs). Each setting sits on the
  page of what it governs, old links open the page that replaced them, and Builders can read Connections and Reference
  models.
- **Settings look.** A number's unit sits beside its field ("hours"), environment variables and config keys read in a
  monospaced font, list rows show **Test**, **Edit** and **Delete** as icons on hover, and each section has one line
  with a **Docs** link. A field that does nothing in the current mode, such as **Allowed hosts** unless Network is
  Allowlist, is disabled and says why, and **Folder sources** is a list, one full path a row.
- **What's new.** Each highlight of the release is a card with its screenshot, in light or dark, then one line counts
  the other changes and links to the full changelog.
- **The menu under your name.** It shows who is signed in, opens **Settings** at your profile, and holds the theme, the
  docs, the API reference, **What's new** with the installed version, and **Send feedback**.
- **Sign-in pages.** The sign-in card holds only the task, with the install name, a theme switch and a faint contour
  drawing behind it; **Forgot password?** says to ask an admin.
- **Look.** The logo is one drawing in the sidebar and on the sign-in pages, light mode is paler and passes WCAG AA for
  text and chart lines, and dark mode is a little lighter with visible borders.
- **Quieter `minibrain serve`.** It prints no line per request, stops at once on Ctrl+C or SIGTERM even while a job
  runs, and a gateway or worker that loses the coordinator says once why and once when it is back.
- **Create a dataset, redesigned.** Auto and SQL are tabs over one bar with the source, what each row is and the input
  and answer columns, and the address keeps the tab. The panel on the right has Overview, Steps, Quality and
  Transcripts: Steps is a numbered list whose options show their settings once they are on, Quality says what each
  check looks for and counts the problems on its tab, and a failed query shows its error where the rows would be.
- **Tags as chips.** Wherever tags are edited, Enter or a comma adds one and the tags already in use are offered.
- **Delete says what is in the way.** Deleting a dataset lists the models that train on it, and deleting a source the
  datasets that read it, each linked, instead of a greyed-out menu item.
- **DuckDB 2.0.1,** whose read-ahead no longer outlives a closed connection.

### Fixed

- **Upload while loading.** A file uploaded while the Data page loads opens **New dataset** with that file as its
  source; it could open with no source picked.
- **Scrubbed fakes.** Scrubbing personal data never puts one person's real value in place of another's: a fake that
  matches a value the scrub found is drawn again.
- **Phone numbers and IBANs.** Personal data checks and the scrub find phone numbers in many more formats, such as
  `(415) 555-2671`, `+33 1 42 68 53 00`, `0151 12345678` and `0049 151 12345678`, and IBANs whole and in either case,
  while order numbers, dates and references stay unflagged.
- **Scrub coverage.** The scrub keeps nothing it did not read: a chat's system prompt and extra message fields leave the
  saved rows.
- **Cancelled queries.** A cancelled dataset query is interrupted while its connection is still open.
- **Missing rows.** When a dataset version's rows are missing from storage, its pages say so and how to fix it instead
  of "Something went wrong on the server".
- **Data page.** A source that cannot be read shows one note and keeps its saved columns, the tree hides zero counts
  after a failed load, and long column names wrap.
- **Fit on one GPU.** Discover, **Add model** and deploys judge whether a model fits by its largest single GPU, since
  minibrain runs each model on one GPU, and the XL size filter no longer says multi-GPU.
- **16-bit models on a Mac.** On a Mac, **Add model** and Discover count a 16-bit model's weights twice, as scoring
  there runs in 32-bit, and warn before you download a model that does not fit. The memory to train is the smallest plan
  on the machines that train, labelled LoRA or QLoRA.
- **Label proposal.** A chat assistant whose data turned out to be labels shows the label proposal again: **Restrict
  answers** makes it a classifier, **Keep free text** dismisses it.
- **Adding a model.** Adding a model no longer flashes "A model called … already exists" under the name, and **Create
  model** waits until the dataset's answers are read, so a quick click no longer makes a free-text model.
- **Training layout.** Training lays out every example exactly as the API serves the same conversation, on every engine.
  Gemma 4, Mistral 7B v0.3, Mistral Nemo, DeepSeek-R1 distills and OLMo 3 Think trained on another layout than they
  served; retrain versions on those bases.
- **Rebase check.** A rebase checks the new base's chat template first and skips trained models, with the reason, when
  it would not train them the way it serves.
- **Full fine-tune size.** A full fine-tune trained on a Mac or a CPU is saved in its base's 16-bit precision, not at
  twice the size.
- **GPU on a Mac.** GPU jobs on a Mac take turns on the Metal GPU, even across workers, so two trainings no longer share
  it and hang or move to the CPU; when a run does move to the CPU, the version and job pages say why.
- **General ability waits.** A general ability run makes way for your own jobs: it runs after them, steps aside when a
  job has waited 30 seconds and carries on from the rows it answered. On a Mac it used to hold the GPU for over an hour.
- **Train button.** **Train vN** waits for its estimate before it can be clicked, and opens the new version as soon as
  it exists instead of spinning while the page reloads.
- **Cancelled runs.** A cancelled training or scoring reads **Cancelled** everywhere, not Failed, and **Retry** works on
  it.
- **Instruction token count.** The token count of the instructions no longer fails with an error 500 on some bases; when
  it cannot count, it shows "–" with the reason.
- **Unscored versions.** A version nothing has scored yet reads **Not scored** for its deploy rule status, never
  **Passes**, in the UI and over MCP.
- **Failed versions.** A failed version can be compared with a scored one, deleting versions no longer reports an error,
  and a live version shows no **Deploy** button.
- **Labels from reasoning models.** A custom model that answers with labels on a base that reasons, such as a
  DeepSeek-R1 distill, gets its label back and scored; it came back empty.
- **Engine fixes.** `tool_choice: none` no longer shows the tools to SGLang and vLLM, Phi-3.5 mini stops at the end of
  its answer, and SGLang 1.0's Hermes parser is named `qwen`.
- **Adapters arrive whole.** A file streamed to an engine or worker arrives whole; an engine could refuse an adapter
  with "content hashes to …".
- **Waiting for a port.** A model waiting for a free engine port says "Waiting for a free port on gpu-01" where its
  status shows, instead of spinning on Deploying and reading as down.
- **Undeploying after Switch base.** Undeploying or deleting a model after **Switch base** waits for the old base's
  engine to unload before its files go.
- **Anthropic labelling.** Anthropic requests no longer carry `temperature`, which API version `2026-10-21` refuses, so
  rows asked 3 times when labelling are no longer refused one by one.
- **Playground and feedback.** Rating an answer in the Playground, or sending a failure mode to review, no longer
  replaces feedback your app sent for the same answer; **Review feedback** counts rows, as Home does.
- **Machines.** **Approve** and **Deny** on a joining machine no longer show an error, two workers with one name joining
  at once get a clear refusal instead of an error 500, the total counts a machine in two pools once, and the machines
  table fits a 1280-pixel window.
- **SGLang 1.0 adapters.** SGLang engines get their own admin key, so SGLang 1.0 loads a trained adapter at runtime
  instead of refusing it with a 403, and they find the build tools installed beside their Python.
- **Training in the CUDA image.** The CUDA image carries gcc, so a training job no longer fails with "Failed to find C
  compiler" when Triton builds its kernels.
- **Docker builds from a checkout.** `docker build .` and `docker compose up --build` from a checkout work again: the
  wheel stage was missing `README.md`.
- **Long machine names.** A long machine name keeps its own line under **Infrastructure › Machines**, with its roles on
  the line below beside cores and RAM; a role badge squeezed it to one letter.
- **Setup link.** The setup link keeps working until an admin exists: a single sign-on with no role before setup no
  longer uses it up.
- **Restore without the key.** A restore of a backup made without the master key lists the secrets that do not open
  once, with where the key goes, instead of one long line per secret.
- **Installer.** The installer puts `minibrain` on the `PATH` of new terminals and prints a start command that works in
  the current one.
- **Postgres installs.** A new install on Postgres sets up its database again instead of stopping partway.
- **Small fixes.** Home counts each API key once, Health rows grow with their text, a problem's whole sentence shows,
  the sidebar logo paints with the first frame, the favicon loads, the sign-in footer stays at the bottom, and
  Monitoring, Evaluations, Infrastructure and the Playground say when they could not load instead of showing an empty
  page.

### Breaking changes

- **Removed `/api` routes.** `GET /api/settings`, `POST /api/models/demo` (use `POST /api/demo-data` with `"model":
  true`), `GET /api/datasets/{slug}` (use `GET /api/datasets`), `GET /api/sources/{source_id}` (`GET /api/sources`),
  `POST /api/sources/{source_id}/query` (`POST /api/query`), `DELETE /api/jobs/{job_id}` (`POST /api/jobs/delete`), `PUT
  /api/models/{name}/instructions` (`instructions` on `POST /api/models/{name}/versions`), `DELETE
  /api/models/{name}/index/sources/{source_id}/files/{file_name}` and `POST /api/models/{name}/versions/{number}/test`
  (`POST /api/playground/chat/completions`) are gone.
- **Job waits.** `GET /api/jobs/{job_id}` returns why a queued job waits as `wait` and no longer returns `waiting`.
- **Whole GPUs by default.** Engines and GPU jobs no longer squeeze beside each other on an NVIDIA GPU: a run on a
  single-GPU machine with a live model waits. Turn on **GPU sharing** under **Settings › Compute** to train beside a
  live model.
- **Deploy rule thresholds.** `PUT /api/models/{name}/promotion`, `POST /api/models` and model files refuse a threshold
  on a metric the model's graders do not produce; fix any that name a latency or a typo.
- **`best_of` on chat.** `best_of` other than 1 on `/v1/chat/completions` is a 400, as on text completions, instead of
  being ignored.
- **Commands for separate machines.** `minibrain serve --no-worker` is gone: run `minibrain coordinator`. `minibrain
  worker --main` is `--coordinator` (`--api-url` still works), `minibrain gateway --main-url` is `--coordinator-url`,
  and `minibrain engine` is no longer run by hand: the worker starts every engine, and `minibrain worker --engine` picks
  the serving engine.
- **Engine ports.** Engines listen on ports 8300 to 8399 of their machine (`minibrain worker --engine-ports`) and answer
  only gateways: open those ports from the gateways to the GPU machines. A coordinator run on its own needs
  `MINIBRAIN_GATEWAY_URL` for the Playground and for stopping models.
- **Coordinator-side jobs.** Downloads, imports, dataset SQL and reference model calls run on the coordinator, not on
  workers, so the coordinator needs the network access and credentials they use.
- **One release everywhere.** Workers, gateways and engines must run the coordinator's minibrain release: the
  coordinator turns one on another release away, naming both. Upgrade them right after the coordinator.
- **Empty `MINIBRAIN_HOME`.** `MINIBRAIN_HOME` set to an empty value stops every command with "MINIBRAIN_HOME is set but
  empty"; it used to mean the current folder.

### Security

- **Dataset SQL.** Dataset SQL can no longer read the server's settings or DuckDB's catalog: only DuckDB's functions for
  shaping data are allowed, and in `FROM` only `range`, `generate_series`, `unnest`, `json_each` and `json_tree`.
- **Scored SQL.** A Text-to-SQL query is refused when it holds comments, quotes or brackets that databases read
  differently, which could hide a second statement or `pg_sleep()` from the check; only one read-only query ever runs.
- **HTTPS JSON sources.** An HTTPS JSON source never reads from the coordinator's own machine or a cloud metadata
  service.
- **Licences before downloads.** Nothing downloads before its licence is accepted: the demo model's base and an index's
  embedding model name their licence first, and `POST /api/demo-data` and `POST /api/models/{name}/index/sync` take
  `"accept_license": true`. Before, both downloaded without asking and recorded an admin as having accepted.
- **API key reach.** An API key with MCP access stays within its own models, documents and role on `/api` and `/mcp`, as
  on `/v1`, and reaches only the routes MCP tools and `minibrain run` call. A key scoped to some models that asks the
  Playground for another is refused before anything is looked up.
- **Feedback by response.** `POST /v1/feedback` takes a `response_id` only from the key that made the response, so
  another key can no longer replace its feedback or read its kept input and answer.
- **Engine paths.** An engine can no longer reach coordinator routes outside its own through its worker with an encoded
  `..` in the path.
- **Engines behind gateways.** Engines answer only gateways holding their pool's token, engines on other machines serve
  HTTPS with certificates from the coordinator's own CA (the **Engine TLS** policy, on by default), and removing a
  machine revokes its certificates.
- **No shared cookies.** Clients minibrain shares between callers, such as the front door, the engine relay, upstream
  routes and provider clients, keep no cookies, so one visitor's session can never reach another.
- **Diagnostics zip.** The diagnostics zip also hides connection passwords, reference model keys, collector headers, the
  master key and anything shaped like an API key.
- **Known vulnerabilities.** Every build fails on a known high or critical vulnerability that has a fix, in the Python
  and web dependencies and, at release, in each Docker image; each release carries the image reports, signed ([Supply
  chain](https://getminibrain.com/docs/security/supply-chain#known-vulnerabilities)).

## [0.1.2](https://github.com/getminibrain/minibrain/releases/tag/v0.1.2) - 2026-11-20

- The Docker image and the Compose file download models by default. Air-gapped installs set `MINIBRAIN_OFFLINE=1`.
- Playground settings are grouped by what they change, with a count of changed values, presets in one row with a menu,
  and a summary of exactly what the request sends. Numbers you have not set read **Default**.
- With no model to answer, the Playground stays open read-only and offers to download one.
- The user menu links to the docs and names the installed version. People signed in through single sign-on see why
  there is no **Sign out**.
- A new logo, and sign-in and setup pages centred under it.
- New guides: your first model, training, adding machines and upgrades.

## [0.1.1](https://github.com/getminibrain/minibrain/releases/tag/v0.1.1) - 2026-11-20

The first release built around the full journey: data in, a scored baseline, training, deployment on your own
machines and calls from your apps.

### Data

- A data catalogue with folders, sources and datasets. Sources come from uploads, server folders, S3, databases and
  Iceberg or Delta Lake tables.
- A dataset is a DuckDB SQL query over your sources, written in an editor with completion, examples and a live
  preview beside it.
- Quality checks list each finding with its rows and offer one-click fixes.
- Every save is a new dataset version. Train on as few as 10 rows; under 100, the check warns that scores will be
  rough.

### Models

- Add a model from the base catalogue or import your own, with the memory and disk it needs on each pool.
- Every model starts as version 0, a scored baseline, with an output of labels, JSON or free text.
- A Train page with Fast, Balanced and Best presets or your own parameters. Each run plans its memory (LoRA or QLoRA,
  gradient checkpointing, 8-bit optimisers) and shows loss and learning rate live.
- The Evaluation tab shows scores by version, where a model fails, what it is tested on and how it is scored.
- Export any version as a merged model in safetensors, with its model card.

### Serving and the API

- Deploy to a compute pool of your choosing; moving a live deployment hands over once the new pool is ready.
- The OpenAI-compatible API gains `/v1/completions`, tool calling, reasoning on or off at an effort, sampling
  parameters on every engine, and a vLLM engine.
- A Playground with settings, presets, streaming, reasoning, tool calls and the code for each request.
- **Connect** creates an API key, fills it into code for your language, sends a test request and shows when the first
  request arrives. API keys can cover every model.

### Machines

- Add machines to a pool with a join token per pool; drain, undrain and remove them.
- Machines report live GPU memory, load and disk, and Infrastructure shows what runs where.
- Storage shows what is using the disk and what can be freed.

### Security and administration

- The audit log gets filters, an event panel and export; its hash chain is checked hourly and nightly, and breaks are
  kept until an admin acknowledges them.
- Provision the whole install from `minibrain.yaml`, locked in the UI.
- Sessions end after a working day idle or a week in total, and the sign-in page says why.
- A **Your account** page to rename yourself, change your password and sign out other sessions.

## [0.1.0](https://github.com/getminibrain/minibrain/releases/tag/v0.1.0) - 2026-11-04

The first release.

- Data sources from uploads, server folders, S3, databases, Iceberg and Delta Lake tables, and datasets as SQL queries
  over them, copied as a snapshot for each training run.
- Discover and compare open models, with licence filters, and add them as base models.
- Train and score versions against a baseline, with a model card, a validation report and an AI-BOM per version.
- An OpenAI-compatible API with structured output, a feedback endpoint and a review queue, and ready-made configs for
  curl, Python, JavaScript, LangChain, LlamaIndex, LiteLLM and more.
- Accounts with Viewer, Builder and Admin roles, single sign-on through OIDC or a trusted proxy, and the first admin
  from a one-time setup link.
- Encryption at rest, each file under its own key, with a local master key, AWS KMS, HashiCorp Vault or a PKCS#11
  HSM.
- A hash-chained audit log with SIEM export over syslog.
- Prometheus metrics, OpenTelemetry export and JSON logs.
- Signed releases: an installer, a wheel and Docker images, each with a Sigstore signature, SBOMs and SLSA provenance.

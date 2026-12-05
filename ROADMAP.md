# minibrain roadmap

What is not built yet, and the principles it is built by. The design of everything built is in git:
`git show bdeb1ee0:ROADMAP.md`. What exists: `handbook/product.md`. Why it is that way: `handbook/decisions.md`. How it
works: `docs/`.

Private platform for building models of any size on your own data, task-specific or general purpose: point at a data
source, build examples, train, evaluate against the base and serve an OpenAI-compatible API, many models per install,
on-prem, in a VPC or in the cloud.

## Principles

- Easy first: one product, one command, on the customer's own servers or cloud, nothing to assemble. Every feature
  keeps the path from data to a live model straightforward; whatever is not easy yet is made easy on the way.
- Any size: a small base where latency and cost matter, a large one where breadth matters; one task or a general
  assistant for a domain.
- A model learns behaviour (task, format, house style, labels) and stable domain knowledge; exact, changing or citable
  facts come from its index, built from the same sources as training.
- Train only when it pays off: every model starts prompt-only on a local base, and the eval shows whether a trained
  version beats it on score, latency or cost.
- Gated on scores: a version goes live only when it passes its rule, a version that was live can always come back, and
  training or scoring never changes what is live.
- Private: on the customer's hardware or cloud, connected by default, air-gapped as an option. Nothing leaves the
  install unless someone points it somewhere; anonymous usage counts are the one default, with one switch to turn
  them off.
- Two products on one install: a private frontier endpoint, and models built on the customer's data.
- The customer owns the result: weights, data, evals and the decision when anything changes. Every model carries
  forward to each new base.
- Standards: Hugging Face transformers, PEFT and TRL; the OpenAI API. One deployable in v1, split into services later.

## The core journey

Every UI change serves one of these steps, or questions itself. Home's journey strip, empty states and each model's
next step follow them.

1. **Install** on one server; sign in with the setup link as the admin.
2. **Add data**: upload a CSV or JSONL, or connect Postgres; it becomes a dataset with held-out rows set aside.
3. **Add a model**: base (downloads or imports in the background if missing), a dataset or No data yet, what the task
   needs (labels, schema, database or instructions), name.
4. **Baseline**: v0 (base + instructions) is scored as soon as there are rows to score it on.
5. **Train**: one click from the Train page; the new version is scored on the same rows ("+18 vs v0").
6. **Deploy** the version that passes the promotion rule; a deploy job loads it and routes the API name to it.
7. **Connect**: create an API key; apps call `/v1` with the model's API name.
8. **Run**: Monitoring shows requests, latency, errors and cost per version; the audit log records every change.
9. **Improve**: reviewed feedback and new dataset versions offer "Train vN" with the reason; retrain, compare, deploy.
10. **Own it**: weights, data, scores and logs stay on the server; export the adapter or a merged model at any time.

## v1: what is left

v1 names a scope, not a version: releases stay 0.x until all of it is built and real users have run it. The owner set
this list on 2026-12-03. Each partial or planned feature in `handbook/product.md` names the section of this file that
finishes it.

### Models and training

- The default recipe's general instruction mix, which training promises but does not add yet (it trains only on the
  dataset version's rows): a pinned, licence-clean, bundled general instruction set that works air-gapped and is
  hashed like a dataset version, sampled at a recipe share (about 10% of rows by default, 0 turns it off), recorded in
  the version's recipe and model card, and kept out of held-out scoring. Check on a chat base that general answers
  hold while the task score does.
- Models larger than one GPU on one machine: tensor-parallel serving (SGLang `--tp`) and multi-GPU training (FSDP or
  DeepSpeed ZeRO), planned by the memory planner like LoRA and QLoRA. One GPU per engine and per job caps the 30B to
  120B sizes today; multi-node stays v2. Built so that how the worker runs an engine or a job can be swapped: a
  process on several GPUs now, a container or a Kubernetes pod later.
- Several copies of a model on one machine (added 2026-12-04): replicas are placed per GPU or group of GPUs, not one
  per machine, so a machine with 8 GPUs can run 8 copies of a busy model. Built with the item above, since both
  change placement: the coordinator assigns each engine and job its GPUs (one or several whole GPUs on one machine,
  a share of one only when turned on), and the worker starts it on exactly those.

### GPU day

Rent one 80 GB NVIDIA box and run for real what has only run against fakes or on a CPU:

- The CUDA image, and the core journey with SGLang serving and runtime adapters.
- LoRA and QLoRA training, with the memory planner's CUDA estimates against what the GPU really uses; full
  fine-tuning, DPO and GRPO; full versions served on their own engines, SGLang and vLLM included.
- vLLM serving a base and loading adapters at run time; JSON and label answers held while decoding on SGLang (zero
  invalid labels); gpt-oss-20b served and trained.
- The GPU split: fractions honoured, two engines on one GPU, training beside a live model, planning again inside a
  share, device numbering under Docker `--gpus`.
- The 2026-12-03 catalogue work: Gemma 4 LoRA training and serving on its language model, the CUDA image's
  linear-attention kernels for Qwen3.5 and later (the `causal-conv1d` compile included), and SGLang and vLLM with the
  `qwen3_coder`, `glm47` and `qwen3` parsers on those models.
- Reference hardware: two or three tested servers (1× 80 GB, 2× 80 GB, 8× for many models), each with exact driver,
  CUDA and image versions, and sizing guidance for 30B to 120B models on several GPUs.

### Operations

- Coordinator and worker (added 2026-12-04, target agreed 2026-12-05 in `handbook/decisions.md`; target picture
  `docs/diagrams/topology.html`). Built in this order, each step landing with its tests and docs; a step leaves this
  list when it lands:
  1. Rename main to coordinator everywhere: code, CLI output, UI, docs, metrics and alerts, and policy keys through a
     new migration. Commands `minibrain serve`, `minibrain coordinator`, `minibrain gateway` and `minibrain worker
     --pool …`; `--no-worker` goes and `minibrain engine` leaves the help. No change in behaviour.
  2. The coordinator runs the jobs that need the internet, your credentials or the model store (downloads, imports,
     file checks, SQL, reference models, labelling) as its own child processes; workers take GPU work only.
     Downloads go through Hugging Face's own downloader: 20 to 60 MB/s against 7 MB/s today on the same line, so a
     9 GB base took 22 minutes.
  3. The gateway is always its own process and the only one that talks to engines: the Playground, **Test** and
     engine health go through it. `minibrain serve` is a small supervisor that runs the coordinator, the gateway and
     the worker side by side and restarts any that stops; on one machine the gateway is the one address.
  4. Engines talk only to their worker, over a Unix socket: the worker fetches their files, requests their
     certificates and reports their state. Engines listen on a fixed port range. One check-in carries the machine's
     state, the engines it should run and a job request; it never waits on a download, and an empty reply keeps the
     last desired state. The worker advertises its machine's name: on a Mac today it advertises the reverse-DNS name
     of `::1` (`1.0.0.0…ip6.arpa`), which resolves to nothing.
  5. Engines and jobs hold whole GPUs, and sharing a GPU is a setting. The gateway stops sending to an engine that
     refuses connections or is slow to start answering, and ends an answer that stalls.
  6. Docs: the architecture page and pictures (held in the working tree until then), concepts, production, network,
     and which serving backends are tested.
- `THIRD_PARTY_NOTICES.md` generated at build time instead of committed.

### Before release

- Simplify: cut system and code complexity and pay down code debt. Remove dead code and unused columns, merge
  duplicate components and helpers, flatten needless layers, shorten long files, drop features nobody needs, and leave
  the codebase smaller than it was.
- Page reviews (layout; empty, loading and error states; light and dark): Infrastructure (Machines, Storage, Setup),
  Data, Monitoring, Feedback, Evaluations, Home, Playground and Settings (each section against what it controls).
- Security review of auth, roles, joining, worker and engine tokens, secrets and audit, an outside one if possible (a
  paid penetration test is not a v1 gate). With it, the rest of our own abuse tests in CI: the SQL sandbox,
  connections and imports pointed at internal addresses, path traversal on artifacts and server folders, join and
  call tokens.
- Documentation pass: install, first model, joining machines, training, serving, API, security, upgrades.
- Release process: versioning, the changelog and signed releases (keyless Sigstore signatures on every release file,
  image and PyPI upload, checked offline). The scripts, checks and checklist are in place (2026-12-04,
  `handbook/releasing.md`); left: a tagged pre-release run through the whole checklist, with the GHCR package made
  public and `scripts/verify_release.sh` passing on it.
- Real runs as a release gate, not only fakes:
  - A GPU box (the GPU day), Postgres (a CI job since 2026-11-24), two machines joined over a network (join, deploy,
    engine TLS with certificates), Compose on one GPU host, and the Helm chart on a cluster with GPUs.
  - Work never run for real: single sign-on against Entra, Okta, ADFS and Keycloak and behind a real proxy; a
    production HSM and real AWS KMS for the master key; native Windows and WSL; `install.sh` against a tagged release;
    the Grafana dashboard with real traffic.
  - More browser tests: one Playwright spec per v1 area a person walks through, on the core journey's fake server and
    in its CI job. Presets (Extract, Rewrite and Text-to-SQL from demo data to version 0 scored, each with its
    evaluation view); data steps (upload a CSV, a new dataset with Strip HTML and Scrub, Transcripts and the Steps
    panel); feedback to training (accept thumbs-down corrections, DPO counts the pairs, train, the version shows its
    method); the deploy rule and rollback; roles and keys (a Viewer sees no build actions, an MCP key shows "Connect an
    agent"); backup and restore into a fresh home. A bug found by hand adds its case here or as a backend test.
  - A scripted release smoke on a rented NVIDIA box: install the published release with the installer, then through
    the API download a small model, score version 0, train a LoRA, deploy and answer `/v1`; back up and restore;
    start Compose with Postgres. It runs before every stable release, so the gate is one command.
  - The time from install to the first scored and trained model, measured on a Mac and on a GPU box.
- An independent final check, the last step: a fresh agent that built none of it reviews the whole product end to end
  (every feature in the inventory against the running platform, the docs against the UI, the core journey on a clean
  install, security and access by role, the code for bugs and debt) and reports findings with evidence; nothing ships
  until each is fixed or consciously accepted.

## Large datasets

Small, curated fine-tunes stay the default. This milestone makes training scale to data that does not fit in memory
or on one GPU: continued pretraining on a domain corpus, instruction tuning or distillation on 100k to millions of
examples. Training today loads every row into memory, defaults to 3,000 rows and runs on one GPU.

1. Streaming training data: dataset versions written as sharded Parquet in the store and streamed into training, with
   packing (short examples joined into full-length sequences).
2. Multi-GPU on one machine (v1, above).
3. Multi-node through Ray (v2).
4. Continued pretraining as a method, with a data mix (the corpus plus general text) to limit forgetting.
5. Checkpoints to the object store every N steps, so a days-long run resumes after a crash or on another machine.
6. An estimate before starting: tokens, GPU hours and finish time on the chosen machines.

Order: 1 and 2, then 5 and 6, then 3 and 4.

## v2

- Teacher (moved from v1 on 2026-11-17): a local teacher pool, permanent or temporary, with version 0 on it, and an
  API teacher opt-in and off by default; labelling by it; `generate_qa` (documents into question and answer pairs,
  checked against their chunk, including questions the chunk cannot answer); distillation and upstream routes to it;
  the private frontier endpoint (the teacher through the gateway with scoped keys); answers filled from it for the
  Chat assistant (`expected: teacher`); list prices for API teachers in the cost report; synthetic data aimed at
  failure modes and multi-turn tool-use conversations, checked by the graders with a sample reviewed by a person;
  on-policy distillation (the teacher scores the student's own answers).
- Labelling (moved from v1 on 2026-12-03): rows the reference model disagreed on are labelled again. Labels at scale's
  group review: similar rows reviewed as a group and accepted or rejected together ("38 inputs answered
  `card_arrival`, users suggest `card_delivery_estimate`"). Its label guide: each label's display name, a description
  and two example inputs, drafted by a reference model for the owner to confirm and kept beside the contract, never
  in it; descriptions also go into new version 0 prompts and the labelling prompt, and pairs often corrected into each
  other are flagged to merge.
- Air-gapped (moved from v1 on 2026-11-20): an offline install bundle tested in CI without network; signed offline
  update bundles for minibrain and base models, carried across by disk, verified offline, with rollback; then the
  bundle tested on an air-gapped machine, with an upgrade and a rollback.
- Data: dlt API connectors (Zendesk, Jira, Confluence, Salesforce, HubSpot); one-click retrain on new data (dlt
  incremental); arbitrary Python transforms (admin-only, sandboxed, no network).
- Retrieval without a framework: connectors that carry each document's access rights (SharePoint, Confluence, Google
  Drive), a reranker, follow-up questions rewritten from the chat, search as a tool the model calls; adapters trained
  to answer from the index's own chunks and cite them.
- Training: multi-node (Ray) and serving pools across nodes; hyperparameter search within a GPU budget; preset and
  saved training recipes; MLflow, optional; vision-language models.
- Improve: automatic retrain when feedback since the last version crosses a threshold; a version diff of scores;
  review only what is uncertain (rows where the model and the teacher agree, or the model is confident, skip the
  queue, and suggestions rank by the model's probability for each label); agreement between reviewers in the review
  queue, per item and per reviewer (moved from v1 on 2026-12-03).
- Agents: score and train multi-turn tool-use conversations; bring your own harness; GRPO in environments the
  customer defines.
- Models: OCI model sources (Harbor, Quay, KitOps ModelKits); GGUF and standalone LoRA imports; GGUF export (merged
  and quantised with llama.cpp; the Export dialog lists it as Coming soon) and AWQ, GPTQ or FP8 export; catalogue
  export and import for air-gapped sites, only if needed; releasing a reserved API name, with a warning, audited.
- Serving: batch jobs (a version over a file, dataset version or query; OpenAI-compatible `/v1/files` and
  `/v1/batches`); dedicated or merged-adapter instances for high-traffic models; sgl-router per pool and llm-d on
  Kubernetes; the AMD ROCm production image; LoRA adapters on llama.cpp; the safety model back in the UI as an
  advanced option; per-model request bodies in the gateway (moved from v1 on 2026-12-03).
- Infrastructure: split into services (data, train, serve, gateway); launchers for Kubernetes (training as Jobs,
  engines as autoscaled Deployments), Slurm and cloud VMs started for a run; resource limits per worker (GPUs, GPU
  memory, CPU and RAM); OpenShift; a preinstalled appliance.
- Upgrades (moved from v1 on 2026-12-03): rolling and without downtime, on migrations both releases run against, and a
  version-skew policy for main, workers and gateways beyond refusing a mismatched version.
- Security: FIPS 140-3 validated mode with FIPS-enabled images and the tests run in it; STIG and Iron Bank images;
  native SAML and CAC or PIV if customers' proxies are not enough; control mappings (CMMC, NIST 800-171, NIST 800-53,
  HIPAA); teams and sharing, with rights per team.
- Operations: notifications beyond the v1 inbox (models that need examples and missing files, snooze and acknowledge
  per person, history, email and webhooks); global search (⌘K) with actions, returning only what the caller's role may
  see; guided setup that proposes each step for a person's approval and never deploys on its own; a public catalogue
  page; security and architecture PDFs for buyers' reviews, generated from the docs at each release, never by hand,
  and not behind a form.
- The feature list in code (moved from v1 on 2026-12-03): a typed registry in `minibrain/features.py` (name, area,
  group, status, summary, docs), routes tagged with their feature and tests marked with theirs, and
  `handbook/product.md` generated from it, replacing the Markdown parser in `scripts/check_product.py`.
- Kept simple until the engine settles: pick the base from a chart of quality against cost and latency; worked use
  case recipes; shadow mode; change a model's dataset (only if users ask; Duplicate covers it); continue from a
  version (warm start; the first of these); make base model (always explicit); MLX training on Macs behind a flag,
  only if MPS is too slow.

## v3

- Managed compute (minibrain Cloud): GPUs run by us, added from "Add compute" like any pool, for teams without
  hardware. Opt-in per install and never the default; the UI says plainly that data and weights leave the customer's
  network when a managed pool is used. Jobs and deployments place onto it with the same pool rules; usage is metered
  per pool.
- Keyboard shortcuts `[` and `]` for the previous and next version on the version page.

## Later

Not yet placed in a release.

- Zero-copy dataset versions for Iceberg and Delta tables (pin the table's snapshot id instead of copying rows), and an
  opt-in "update when sources change".
- Iceberg REST catalogues.
- Clear cache on an idle machine (admin, audited), and retention of `work/` checkpoints on remote workers.
- GPU machines that open no ports (added 2026-12-04): requests to an engine travel over a connection its worker
  opens outwards, so a machine joins from any network with no firewall change and no port per engine.
- Engines and jobs that outlive a worker restart (added 2026-12-04): the worker picks them up again when it starts,
  so it upgrades without a drain. Each must stop itself when it loses the server, or a run is done twice.
- Scoring a deployed model through a gateway (added 2026-12-05), as an option beside today's scoring job, which loads
  the version on its own GPUs: for a model too large to load a second time, and to test the live endpoint as apps
  see it. The scores must say which engine settings answered, and the run must not slow live traffic.
- Per-model rules instead of scripts: "Train when a new dataset version is saved" and "Deploy when the new version
  passes the rule", each run a job with the rule as its reason.
- Custom regex recognizers per model for internal IDs (customer numbers, employee IDs) in the personal-data checks.
- Sharing Playground presets.
- Postgres LISTEN/NOTIFY for job pickup; request logs in ClickHouse or Parquet, or sampled, at very high volume.
- A nightly job against a real S3-compatible server (SeaweedFS or MinIO), if moto's fidelity falls short.

### Left out of v1 (2026-12-03)

Open in the v1 list before 2026-12-03, and neither in the owner's v1 scope of that day nor moved by name. They wait for
the owner to place them.

- Answer: retrieval hit rate and answer correctness in the eval, on golden questions with known sources.
- Rewrite: raw documents as a house-style source, not only input and output pairs.
- Python graders, run sandboxed like the SQL execution grader.
- The CLI for CI: `minibrain train <model> [--preset] [--data] [--pool] [--from] [--wait]` and `minibrain deploy
  <model> v<n>`, exiting non-zero when the run fails or scores below the rule, and `minibrain rebase --base <model>`.
- The staff Chat app: a ChatGPT-like app for everyone in the organisation, with per-person history, retrieval over
  company documents, sharing and admin retention, apart from the Playground.
- Auto-mapping by a model: the pool's base model proposes the mapping from sampled rows (columns are proposed by rules
  today).
- `minibrain.yaml` reloads when the file changes, and ships with a JSON Schema for editors.
- Serving first on pools used for both: GPU leases prefer engines, and a job takes only GPUs no engine needs, waiting
  (or, for a long run, checkpointing and yielding) when serving needs them back.
- Infrastructure shows each pool's use and load, such as "gpu-a10 · Serving · 2 engines · 0 jobs"; Discover's fit
  check still judges every pool.

## Known defects

- **Add model** lets a base through that leaves too little memory on a Mac: Qwen3.5 4B at full precision (9.3 GB)
  on a 16 GB Mac downloaded for 22 minutes, then scoring v0 failed with "MPS … Insufficient Memory". Warn before
  the download.
- Full fine-tunes on a Mac are saved in 32-bit, twice their base's size; save them in the base's precision.
- `test_long_polls_leave_threads_for_other_requests` is flaky in CI: `/api/jobs` took 2.98 s and 3.87 s (limit 1 s) in
  2 of its first 4 runs, finishing only when the 3 s long polls did. It always passes locally, even with every CPU
  busy. Ruled out by slowing each step in turn: the gateway config rebuild and its lock, worker check-in, claims and
  session-touch writes.

## Risks to verify early

- SGLang LoRA on ROCm, MI300X specifically.
- `transformers` backend throughput with several adapters; serialize requests if PEFT adapter switching is not safe
  under concurrency.
- DuckDB's Postgres scanner load on customer databases: read replicas, `LIMIT`, materialize.
- MPS dtype and op gaps during local training; Metal GPU hangs in LoRA backward (seen on an M1 Pro, macOS 27.0.1).
- Teacher quality on generated Q&A: track the check-pass drop rate per source.
- Banking77 on a GPU (`handbook/findings.md` has the laptop run): a 4B student on full data, SGLang with runtime
  adapters, constrained decoding to zero invalid labels, and cost per 1M tokens.

# Operations notes (contributors)

Internal detail moved out of the published pages Add machines, Machine health, Metrics, OpenTelemetry, Logs,
Architecture, How serving works and CLI. Unpublished; true as of 0.1.2.

## Sources

- Endpoints (`/v1`, `/api`, `/internal/gateway`, `/internal/worker`, `/internal/join`): `web/openapi.json`.
- Tables: `minibrain/registry/migrations/versions/`.
- Failure modes: `docs/reference/one-machine.md` › When something stops and `docs/reference/distributed.md` › When a
  part fails. Several coordinators: `docs/install/production.md` › More than one coordinator. Job kinds, lifecycle,
  retries: `docs/reference/jobs.md`.
- `docs/diagrams/topology.html` is the interactive version of the deployment shapes, with failure drills: a
  full-screen page, never embedded, with zoom and pan and the description panel beside the diagram. Its header
  links back to `../reference/architecture` and shows `../assets/logo-light.svg` or `logo-dark.svg`, so both must
  stay at those paths.
  `#shape=distributed` opens a shape. The docs link to `docs/diagrams/one-machine.html` and `distributed.html`, which
  only redirect there: the website's docs build turns a diagram link with a query into a link to the repository and
  drops a fragment, so a docs page cannot link `topology.html#shape=…` itself.
- One machine and Distributed show `one-machine.svg` and `distributed.svg` with their `-dark` versions: dark colours on
  a transparent background, for the docs' dark theme. `pnpm --dir web diagrams` writes all four from `topology.html`;
  run it after changing a box, a label or a colour there. The Architecture page shows `layout-one-machine.svg` and
  `layout-distributed.svg` (and `-dark`), and How serving works shows `serving-planes.svg`, `serving-request.svg` and
  `serving-engine-joins.svg` (and `-dark`): drawn SVGs in the same palette, not generated from `topology.html`. Change
  both files of a pair together, and keep every fact on them (intervals, timeouts) true of the code.
- A box's texts in `topology.html` (`ROLES`: what it does, how it runs, what stops) are facts about the code: ports,
  intervals and restart delays come from `minibrain/cli.py`, `minibrain/supervise.py`, `minibrain/worker.py` and
  `minibrain/gateway/config.py`. Check them there when the code changes.

## Why and what next

Why each design choice was made: `handbook/decisions.md`. Who starts workers and engines in v2 and later, and
what else is not built yet: `ROADMAP.md`.

## Engines

- SGLang runs with `--enable-lora`, adapters loaded at runtime; vLLM with `--enable-lora` and runtime LoRA updates on.
  The vLLM engine shares SGLang's request path (an OpenAI-compatible server per base model).
- MLX (`mlx-lm`) converts PEFT LoRA on load and swaps it per request.
- Remote engine working copy: `<home>/engines/<key>/weights`; pruned against the coordinator at start and every 10 minutes.
- Local engines on the coordinator use the coordinator's working copy, `<home>/models/<id>`, fetched from the bucket the first time they
  start when the model lives there.
- Fetching the working copy is its own step before load: `/health` answers 503 with
  `{"state": "fetching", "done", "total", "message"}` and the engine announces state `fetching`. Each file gets a
  freshly signed link, so a fetch longer than the links' 15 minutes still completes. The 600 s startup window starts
  only when loading starts.
- With a bucket, the coordinator hands out a presigned link and the data key per file.

## Machine heartbeats

Every worker claim or engines call (about every 10 to 25 s) and every engine announcement (every 10 s) carries the
machine's static `hardware` and a `metrics` sample:

| Field | Source | Unknown |
|---|---|---|
| `gpus[]`: `index`, `memory_used_bytes`, `memory_total_bytes`, `utilization` (percent) | `nvidia-smi`, else `rocm-smi`, when on the PATH | No GPU tool: an empty list; a field the tool prints as `[N/A]`: null |
| `ram_used_bytes`, `ram_total_bytes`, `cpu_percent` | psutil | null; `cpu_percent` is null on the first sample |
| `disks[]`: `path`, `mount`, `total_bytes`, `free_bytes`, `minibrain_bytes` | The disk under `MINIBRAIN_HOME`; minibrain's share is recounted every 5 minutes | No disk found: an empty list |

- Samples are taken at most every 15 s per process.
- The coordinator keeps the last hour per machine in memory, at most one sample every 10 s, and samples itself the same way.
  `GET /api/compute/pools` returns each machine's latest sample while it is under 2 minutes old (`metrics`, with
  `memory_used_bytes` and `memory_total_bytes` summed where models run) and its last reported disks even when it is
  offline (`disks`); `GET /api/compute/pools/{pool}/machines/{host}/metrics` returns the latest sample and the hour of
  history.
- Each pool has `room`: how many more models of one size still fit (the largest size the pool already serves that
  fits, else the largest catalogue size that fits) and the largest catalogue model the planner can train, from the
  measured free memory of its online active machines, or estimates from weights, adapters and training plans where a
  machine does not measure. SGLang and vLLM reserve most of a GPU up front, so measured free memory is small there.

## Drain and remove: API

| Action | Effect |
|---|---|
| Drain (`POST …/machines/{host}/drain`) | The machine's claims return no job; jobs it runs finish. It drops out of engine placement; each engine keeps serving until a replica on another machine of the pool is ready, then stops |
| Undrain | It takes jobs and engines again |
| Remove (`DELETE …/machines/{host}`) | Refused (409) while it runs a job or a live engine, and while it is online and not drained. Its next claim or engine call gets 410 and the worker exits |

Audit actions: `machine.drain`, `machine.undrain`, `machine.remove`.

## Flows with internal endpoints

- Inference: load balancer HTTPS :443 to gateway :8100; gateway `POST /generate` to the engine with model and adapter
  ID; the engine pulls an adapter by artifact ID.
- Deploy: the gateway long-polls `GET /internal/gateway/config` with an ETag; the coordinator rebuilds the snapshot about every
  second.
- Join by approval: `POST /internal/join/requests` (request key, host, hardware, pool) returns the code; the worker
  polls `GET /internal/join/requests/self` every 3 s; the credential is saved in `<home>/worker/approval.json`.

## CLI internals

- Hidden options: `worker --parent PID` and `engine --parent PID`, `engine --spec JSON` (the coordinator's supervisor uses them).
- `minibrain serve` starts its worker with `--kinds` set to every job kind (download, import, catalog_sync, verify,
  repair included) and `MINIBRAIN_JOIN_TOKEN` set to `<home>/secrets/worker_token`.
- Engines started by a worker get `MINIBRAIN_ENGINE_TOKEN`; `minibrain engine` reads it first, then
  `MINIBRAIN_JOIN_TOKEN`, then a saved approval for the same `--coordinator-url`, then `MINIBRAIN_GATEWAY_TOKEN`, then
  `<home>/secrets/gateway_token`.
- `minibrain gateway` reads `MINIBRAIN_GATEWAY_TOKEN`, else `<home>/secrets/gateway_token` (made on first use). The
  CLI page tells users to copy the coordinator's file into the variable on another machine; the old docs never said how a remote
  gateway authenticates.
- Any `<home>/secrets/<name>` can be overridden with `MINIBRAIN_<NAME>` (for example `MINIBRAIN_WORKER_TOKEN`).
- On the coordinator, `gateway_token`, `worker_token` and `engine_token` live in `app_settings` rows `secret.<name>`, sealed
  under the master key with the row key as context (`minibrain/shared_secrets.py`), so `rekey` reseals them like other
  sealed settings. The coordinator adopts them at start (`create_app` and `serve`'s first start): a missing row is created from
  `MINIBRAIN_<NAME>`, else `<home>/secrets/<name>`, else a new random value, with an insert that retries when another
  the coordinator wins the race. The coordinator then rewrites `<home>/secrets/<name>` from the database (not for names set in the
  environment), for processes without the database on that machine. A master key it cannot use logs an error and
  leaves the coordinator on its own files. The bucket's secret key saved in the UI is row `secret.storage_s3_secret`; an old
  `<home>/secrets/storage_s3_secret` is moved into it and removed.
- `minibrain backup` hard-links artifact and model files into `<home>/.backup-<hex>` before and after the database
  snapshot (copying in place where a link fails), so files deleted during the backup stay in it; `manifest.json` is
  the first tar member and `SHA256SUMS` the last, so a restore from a stream checks the release and schema before it
  extracts anything else. Restore extracts into `<home>/.restore-<hex>` and moves into place only after every hash
  matches.

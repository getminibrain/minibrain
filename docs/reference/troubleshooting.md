---
title: Troubleshooting
description: "What you see when something goes wrong, why, and what to do: install, sign-in, machines, models, API."
sidebar:
  order: 6
---

Find where you are stuck, then the message or symptom. Each row says why and what to do, and links to the page with
the detail.

## Where to look first

- **Home › Health** lists what needs attention, worst first, each with a link to the fix
  ([Health](../guides/monitoring.md#health)).
- A failed job keeps its reason and log under **Jobs**. **Show library output** adds the libraries' own lines.
- A failed engine keeps its reason and log: the model's status, under its name, says why, and **Engine log** opens
  what it printed ([When an engine fails](how-serving-works.md#when-an-engine-fails)).
- A part of a page that fails to load says so in place, with **Retry**. **Details** shows the HTTP status, API path
  and request ID; search the coordinator's log for that ID ([Logs](../observability/logs.md#fields)).
- A process that stops prints why: read its terminal, or `docker logs minibrain`.
- **Settings › This install** shows the software versions and where settings, database and files live. For a support
  request, **Download diagnostics** there gives a zip of versions, settings, policies and recent warnings, without
  secrets.

## Install and start

| You see | Why | Do |
|---|---|---|
| `minibrain install: PyTorch has no builds for Intel Macs: use Docker instead (install.sh --docker)` | A native install needs PyTorch, which has no Intel Mac build | Run the installer with `--docker` ([Installer](../install/installer.md#pull-the-docker-image)) |
| `minibrain install: PyTorch has no builds for musl (Alpine): use Docker or a glibc distribution` | The same, on musl distributions | Use the Docker image or a glibc distribution |
| The shell does not find `minibrain` after the installer | uv's tool folder is not on `PATH` yet | Run `uv tool update-shell` and open a new shell ([Installer](../install/installer.md#what-it-does)) |
| The coordinator stops with `minibrain.yaml:` and a key, such as `data.row_limit: Input should be greater than or equal to 100` | A value is invalid, or the file holds a secret | Fix the key named. Secrets go in a file or variable the file names ([Configuration](../install/configuration.md#keep-secrets-out-of-it)) |
| The first start stops with a reason about the admin email or password | `MINIBRAIN_ADMIN_PASSWORD_FILE` is missing or unreadable, the password is under 12 characters, or the email is malformed | Fix it and start again ([First admin](../install/first-admin.md#create-the-admin-from-the-environment)) |
| The setup link is lost, or `This setup link was used or replaced. Run minibrain admin setup-link on the server for a new one.` | The link works once, and a new one voids the old | `minibrain admin setup-link`; in Docker, `docker exec minibrain minibrain admin setup-link` ([First admin](../install/first-admin.md#use-the-setup-link)) |
| `This install already has an admin. Sign in, or run minibrain admin reset-password.` | `setup-link` only creates the first admin | Sign in, or [recover access](../install/first-admin.md#recover-access) |
| In Docker, minibrain cannot write to `/data` | A bind mount there must be writable by uid 1000 | `sudo chown -R 1000:1000` on the host folder ([Docker](../install/docker.md#how-the-container-runs)) |
| `Can't locate revision identified by '…'` | An older release started on a database a newer one migrated | Install the newer release, or restore the backup from before the upgrade ([Roll back](../install/upgrades.md#roll-back)) |
| A database made by 0.1.0 does not upgrade | It predates the current migrations | Start 0.1.1 or later on a new home folder and database ([Upgrades](../install/upgrades.md)) |
| `the backup before migrating the database … failed, so nothing was migrated` | The SQLite copy before a migration failed, such as on a full disk | Fix the cause, or copy the database yourself and start once with `MINIBRAIN_UPGRADE_BACKUP=0` ([Upgrades](../install/upgrades.md#the-backup-before-migrating)) |
| `this install already encrypts with a local master key that is not on this server: …` | Every coordinator needs the key file the first one made | Copy it, or mount it and set `MINIBRAIN_MASTER_KEY_FILE` ([Local key file](../security/key-providers.md#local-key-file)) |
| `The DuckDB … extension is not installed on this server, …` when adding a source | Native installs do not carry DuckDB extensions, and minibrain never downloads them while it runs | `minibrain extensions install` ([Python and uv](../install/python.md#install-the-duckdb-extensions)) |

## Sign-in

| You see | Why | Do |
|---|---|---|
| "This page is not served over HTTPS, so your browser will not keep you signed in." | On plain HTTP anywhere but `localhost`, the browser drops the session cookie | Put TLS in front of minibrain, or open it at `localhost` ([Sessions](../security/accounts.md#sessions), [TLS](../security/network.md#tls)) |
| "Wrong email or password" | It does not say which | An Admin sends a **New password link** from **Settings › Accounts**, or runs `minibrain admin reset-password --email …` |
| "Too many failed sign-ins. Try again in N minutes." | 10 wrong passwords for one account from one address lock it there for 15 minutes | Wait, or reset the password, which clears the lockout ([Passwords](../security/accounts.md#passwords)) |
| "Too many sign-in attempts from this address. Try again in N minutes." | 30 attempts per address in 5 minutes. Behind an untrusted proxy, everyone shares the proxy's address | Wait. To count people apart, [trust the proxy](../security/accounts.md#sign-in-through-a-reverse-proxy) |
| "This link has expired or was already used. Ask an admin for a new one." | Invite and password links work once, for 24 hours | An Admin sends a new one ([Invite people](../security/accounts.md#invite-people)) |
| **Ask an admin for access** | Signed in through single sign-on or a proxy, with no role | An Admin gives a role under **Settings › Accounts**, or maps your group ([Roles](../security/accounts.md#roles)) |
| "This account is turned off. Ask an admin to turn it back on." | An Admin turned it off | An Admin turns it on. The API keys it created were deleted and do not come back |
| Single sign-on returns to the sign-in page with a message | The message names the step, such as "The identity provider's settings do not match this install." | Check `auth.oidc` and the redirect URI ([Single sign-on with OIDC](../security/accounts.md#single-sign-on-with-oidc)) |
| `minibrain admin reset-password` says `has no local account` | Single sign-on and proxy accounts have no password in minibrain | Reset it at the identity provider, or add a local Admin account with `minibrain admin create` |

## Machines and GPUs

| You see | Why | Do |
|---|---|---|
| `minibrain worker` stops with a line starting `minibrain worker:` | The line says why; `the coordinator refused this machine:` for a refused credential | Each message and its fix: [Machine health](../install/machine-health.md#troubleshooting) |
| `cannot reach the coordinator at … (connection refused); check --coordinator and that minibrain coordinator runs there` | The worker lost the coordinator. It says so once, keeps running, and logs `coordinator reachable again at …` | Check `--coordinator`, that the coordinator runs, and the [network](../install/machines.md#network) |
| `cannot reach the coordinator at … (…); no routes yet; check --coordinator-url …` from `minibrain gateway` | The gateway has never reached the coordinator, so it serves nothing. With a saved configuration it says `serving the N routes it sent last` | Check `--coordinator-url`. `it answered 401 Unauthorized` means a wrong `MINIBRAIN_GATEWAY_TOKEN` |
| `This machine's name gpu-01 resolves to 127.0.1.1, …` | Gateways on other machines cannot reach engines there | Pass `--advertise` with an address they reach ([Add machines](../install/machines.md#what-runs-on-the-machine)) |
| A machine reads **Offline** | No check-in for 2 minutes | Check the worker runs and reaches the coordinator; its sheet says how under **How to fix** ([Heartbeats and offline](../install/machine-health.md#heartbeats-and-offline)) |
| `the coordinator refused this machine: this worker runs minibrain 0.2.0 and the coordinator runs 0.2.1: …` | Another release than the coordinator's | Install the coordinator's release and start again ([Machines on another release](../install/upgrades.md#machines-on-another-release)) |
| **Version drift** | Its torch, transformers or peft differ from the coordinator's | Install the coordinator's versions ([Version drift](../install/machine-health.md#version-drift)) |
| **Disk low** | Less free than **Free disk below** (20 GB by default) under `MINIBRAIN_HOME` | Free space; **Infrastructure › Storage** shows what uses it |
| A machine with a GPU trains and serves on the CPU | The PyTorch build decides. Windows gets the CPU build from PyPI, Docker on macOS has no GPU, and uv's `auto` picks CPU with no driver | **Infrastructure › Machines** shows each device. Install the build for your GPU ([GPUs](../install/gpus.md#choose-another-build)) |
| The CUDA image does not see the GPU | The host needs an NVIDIA driver for CUDA 13.2, the NVIDIA Container Toolkit and `--gpus all` | `nvidia-smi` on the host must show CUDA Version 13.2 or higher ([Docker](../install/docker.md#run-on-nvidia-gpus)) |
| `Waiting for an idle GPU on gpu-01 for training job 12: …` or `Waiting for a GPU on gpu-01 with 38 GB free …` | Every GPU is in use; with GPU sharing, none has that much room | It starts when a GPU frees up ([Engines and jobs on one machine](../install/gpus.md#engines-and-jobs-on-one-machine)) |

## Model downloads

| You see | Why | Do |
|---|---|---|
| **Needs access from the publisher**, or `… is gated. Accept its licence at … and set HF_TOKEN on the minibrain server, then retry.` | The model is gated on Hugging Face | Accept its licence, set `HF_TOKEN` on the server and restart ([Download a catalogue model](../guides/models.md#download-a-catalogue-model)) |
| `Needs …; … free on the disk that holds models (…). Delete unused models or free up space.` | A download needs its size plus 1 GB free | Free space or delete models. A download stopped by a full disk resumes |
| `Network policy is Allowlist and … is not on it`, or `Network policy is Offline: minibrain does not contact …` | The Network policy does not allow the host | An Admin adds the host or changes the policy under **Settings › Network** ([What leaves your network](../security/network.md#what-leaves-your-network)) |
| `Offline: downloads need a connection. Import the model files instead.` | The install runs offline | Import from a folder on the server ([Carry model weights](../install/air-gapped.md#carry-model-weights)) |
| A model cannot be added from Hugging Face, or its download is refused | **Model sources** allows approved publishers and **Allowed licences** selected licences by default | An Admin changes the policy ([Licences and policies](../guides/models.md#licences-and-policies)) |
| `Only pickle weights found: pickle weights can run code when loaded; use the safetensors version` | Imports take `.safetensors` only | Use the safetensors version ([Import a model](../guides/models.md#import-a-model)) |
| A base model's files are damaged or have moved | Each file is recorded with its SHA-256 | **Verify files**, then **Download again** (**Import again** for an import), or point it at the new location. After a restore without base models, **Download missing** on **Models** fetches them ([After it is on the install](../guides/models.md#after-it-is-on-the-install)) |

## Training

| You see | Why | Do |
|---|---|---|
| **Train** is greyed out | Its tooltip says why: the base is downloading, the dataset has under 10 rows, or the base is quantized | Wait, add rows, or use the full-precision format ([Start a run](../guides/training.md#start-a-run)) |
| The run stays queued | **Where it can start** on the job page says why per pool: no worker, no GPU with room and what holds it, or jobs ahead | Start a worker, undeploy what holds the GPU, or wait ([Why a queued job waits](../guides/training.md#why-a-queued-job-waits)) |
| The Train page says no plan fits | Even the smallest plan needs more memory than the machine has; the page says how much | Another pool or a smaller base. QLoRA needs the `qlora` extra on the worker ([Memory planning](../guides/training-recipes.md#memory-planning)) |
| The training API answers 409 | Nothing fits; the body has the Train page's sentence | [Training API](../guides/training-recipes.md#training-api) |
| A version reads failed, with a reason | A retryable failure runs again, up to 3 attempts; an attempt past 24 hours fails for good ([When an attempt fails](jobs.md#when-an-attempt-fails)) | **View logs**, fix the cause, **Retry** ([Pause, cancel and retry](../guides/training.md#pause-cancel-and-retry)) |
| On a Mac, the run starts again on the CPU | A run that fails or stalls on the Apple GPU moves to the CPU and stays there | Nothing ([Apple silicon](../install/gpus.md#apple-silicon)) |
| "Overfitting from step N: fewer epochs or more dropout may help" under the loss chart | The run's loss curves say so | Train again with fewer epochs or more dropout ([Follow the run](../guides/training.md#follow-the-run)) |
| **Update** says "The source changed since v1: text is gone…" | A column the dataset reads left its source | **Use** the column offered, pick another, or restore it ([When a source's schema changes](../guides/data.md#when-a-sources-schema-changes)) |

## Evaluation

| You see | Why | Do |
|---|---|---|
| **Deploy vN** is greyed out: "Doesn't meet your deploy rule: …" | The version fails a check of the deploy rule | Train a better version, or change the rule under **Evaluation › How it's scored**. A version that was live before always deploys ([The deploy rule](../guides/evaluation.md#the-deploy-rule)) |
| No score yet, or "Queued · waiting for a worker to start scoring" | Scoring is a job: it needs the base and a free worker in a training pool | Wait for the base, and check **Infrastructure › Machines** |
| Scores move a lot between versions | Under 50 held-out rows, one row moves the score by several points | Add rows ([When to train](../guides/training.md#when-to-train)) |
| **Data vs live** says the data changed | The versions were scored on different held-out rows | Follow its link to compare ([How a version is scored](../guides/evaluation.md#how-a-version-is-scored)) |
| **Invalid answers** above zero | Some answers fall outside the labels or JSON schema | Read the version's **Mistakes** on **Evaluations** ([The Evaluations page](../guides/evaluation.md#the-evaluations-page)) |
| Scores lag after changing graders | **Save and re-score** starts one job per scored version | Follow them under **Jobs** ([How it's scored](../guides/evaluation.md#how-its-scored)) |

## Serving and the API

Every status and body: [Errors](../api/overview.md#errors).

| You see | Why | Do |
|---|---|---|
| 401 `invalid API key` or `API key expired` | Missing, unknown, revoked or expired key | Send a valid key as `Authorization: Bearer mb_…` ([Create an API key](../api/overview.md#create-an-api-key)) |
| 403 `this API key does not cover support-triage` | The key names other models | **Edit scope**, or create a key for this model |
| 404 `support-triage is not deployed; deploy it, or call one of its versions such as support-triage@1` | No live version | Deploy one, or call one by number ([Deployments](../guides/deployments.md#deploy-a-version)) |
| 502 `The coordinator is not answering yet; it starts or restarts in a few seconds. Try again.` | `minibrain serve`'s coordinator is starting | Wait; `/v1` keeps answering ([When the coordinator is down](how-serving-works.md#when-the-coordinator-is-down)) |
| `No gateway is set, so the Playground and stopping models cannot reach an engine: …` | A standalone coordinator has no `MINIBRAIN_GATEWAY_URL` | Set it to a gateway's address and restart ([Configuration](../install/configuration.md#environment-variables)) |
| 400 with a field in `param` | The field is invalid or unsupported. A custom model also needs the last message to be `user` or a `tool` result | Fix the field ([Messages](../api/chat-completions.md#messages)) |
| 409 `… will not load against them: restore …'s original files or train a new version.` | The base's files changed after training | Restore them, or train a new version |
| 422 from `/v1/feedback`: `Send input with the feedback: …` | The model does not keep inputs, so feedback must carry one | Send `input`, or turn the switch on ([Feedback](../guides/feedback.md#send-feedback-from-an-app)) |
| 503 `overloaded`, `Retry-After: 5` | The gateway is at its limit, 64 calls by default | Retry. Raise `MINIBRAIN_GATEWAY_CONCURRENCY`, or add gateways and replicas ([Busy and starting models](../api/overview.md#busy-and-starting-models)) |
| 503, `Retry-After: 10` | The engine is starting or fetching weights | Retry; raise the SDK's `max_retries` for slow starts |
| "Waiting for a machine" on the model, or "Waiting for a machine in gpu-a10 to come online" in the Playground | No machine of the pool is online | Start a worker there, or deploy to another pool ([Deploy a version](../guides/deployments.md#deploy-a-version)) |
| "Fetching weights" for a long time | A machine copies base weights; its engine logs progress every 30 seconds | Wait, and read that engine's log ([Weights on other machines](how-serving-works.md#weights-on-other-machines)) |
| "Moving to gpu-a10 failed: its engine in pool gpu-a10 failed to start. It stays on local." | The new engine did not start, or no machine was online for 5 minutes | Fix the pool, then move again ([Move to another pool](../guides/deployments.md#move-to-another-pool)) |
| A pool reads "Too small", "No machine online" or "Not used for serving" in **Deploy** | The model does not fit, nothing is online, or the pool trains only | Pick another pool, add a machine, or change **Used for** ([Pool use](../guides/deployments.md#pool-use)) |
| "Down · Out of memory" on the model, or on **Health** | Its engine could not load or exited; the part after the dot says why | Follow the advice, read **View engine log**, then **Retry** ([When an engine fails](how-serving-works.md#when-an-engine-fails)) |
| "… is down: no machine is running it" | No machine of the pool runs it | Start a worker there, or deploy elsewhere ([Machine health](../install/machine-health.md#troubleshooting)) |
| "Waiting for a free port on gpu-01" | Every `--engine-ports` port on every machine that fits is taken | Undeploy a model there, or widen `--engine-ports`. It starts once a port frees ([Pools](../guides/deployments.md#pools)) |
| A custom model ignores your system message | It answers after its own instructions and drops `system` and `developer` messages | Change the model's instructions ([Messages](../api/chat-completions.md#messages)) |
| A revoked key still answers for a moment | Gateways pick up key changes within about a second | Nothing ([The request path](how-serving-works.md#the-request-path)) |

## Request a feature or report a problem

1. Open the menu under your name and click **Send feedback**.
2. Pick **Feature request** or **Problem**, and fill in **What are you trying to do?**.
3. Optionally fill in **Your role or company**, and tick **Reply to me at …** to send your email.
4. Click **Send**.

The coordinator sends exactly that, with the minibrain version, to `https://getminibrain.com/feedback`, which emails it
to the developers; nothing is stored there.

Under `MINIBRAIN_OFFLINE=1`, the Offline network policy, or an Allowlist without `getminibrain.com`, nothing is sent:
the dialog gives `hello@getminibrain.com` and
[GitHub Discussions](https://github.com/getminibrain/minibrain/discussions) instead. **Settings › Network ›
Destinations** shows whether it is allowed. `MINIBRAIN_FEEDBACK_URL` points it elsewhere, such as a test server.

### On GitHub

[Open an issue](https://github.com/getminibrain/minibrain/issues/new/choose) with the **Bug report** or **Feature
request** form. Both ask for your minibrain version, which **What's new** in the menu under your name shows. Questions
and ideas go to [GitHub Discussions](https://github.com/getminibrain/minibrain/discussions).

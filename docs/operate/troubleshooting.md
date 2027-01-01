---
title: Troubleshooting
description: "What you see when something goes wrong, why, and what to do: install, sign-in, machines, models, API."
sidebar:
  order: 14
---

Find your message or symptom in the index and jump to it. Each problem says why and what to do, links to the page with
the detail, and has a permanent ID, such as `MB-INS-03`, to quote in a support request or an issue. A problem that
another page owns is listed here and links there. No message yet? See [Where to look first](#where-to-look-first).

| ID | [Install and start](#install-and-start) |
|---|---|
| [MB-INS-01](#mb-ins-01) | The shell does not find `minibrain` after the installer |
| [MB-INS-02](#mb-ins-02) | The coordinator stops with `minibrain.yaml:` and a key |
| [MB-INS-03](#mb-ins-03) | The first start stops with a reason about the admin email or password |
| [MB-INS-04](#mb-ins-04) | The setup link is lost, or `This setup link was used or replaced. …` |
| [MB-INS-05](#mb-ins-05) | `This install already has an admin. …` |
| [MB-INS-06](#mb-ins-06) | In Docker, minibrain cannot write to `/data` |
| [MB-INS-07](#mb-ins-07) | `Can't locate revision identified by '…'` |
| [MB-INS-08](#mb-ins-08) | A database made by 0.1.0 does not upgrade |
| [MB-INS-09](#mb-ins-09) | `the backup before migrating the database … failed, …` |
| [MB-INS-10](#mb-ins-10) | `this install already encrypts with a local master key …` |
| [MB-INS-11](#mb-ins-11) | `The DuckDB … extension is not installed on this server, …` |
| [MB-INS-12](../install/installer.md#mb-ins-12) | `on Windows, run this in WSL, use Docker Desktop, or pip (…)` |
| [MB-INS-13](../install/installer.md#mb-ins-13) | `PyTorch has no builds for Intel Macs: …` |
| [MB-INS-14](../install/installer.md#mb-ins-14) | `PyTorch has no builds for musl (Alpine): …` |
| [MB-INS-15](../install/installer.md#mb-ins-15) | `SHA256SUMS does not carry a valid signature from …` |
| [MB-INS-16](../install/installer.md#mb-ins-16) | `asked for …, but … holds …` |
| [MB-INS-17](../install/installer.md#mb-ins-17) | `cannot reach the Docker daemon (…)` |
| [MB-INS-18](../get-started/quickstart.md#mb-ins-18) | The installer prints the start command instead of asking |
| [MB-INS-19](../get-started/quickstart.md#mb-ins-19) | The setup page did not open |

| ID | [Sign-in](#sign-in) |
|---|---|
| [MB-SIGN-01](#mb-sign-01) | `This page is not served over HTTPS, …` |
| [MB-SIGN-02](#mb-sign-02) | `Wrong email or password` |
| [MB-SIGN-03](#mb-sign-03) | `Too many failed sign-ins. Try again in N minutes.` |
| [MB-SIGN-04](#mb-sign-04) | `Too many sign-in attempts from this address. Try again in N minutes.` |
| [MB-SIGN-05](#mb-sign-05) | `This link has expired or was already used. Ask an admin for a new one.` |
| [MB-SIGN-06](#mb-sign-06) | **Ask an admin for access** |
| [MB-SIGN-07](#mb-sign-07) | `This account is turned off. Ask an admin to turn it back on.` |
| [MB-SIGN-08](#mb-sign-08) | Single sign-on returns to the sign-in page with a message |
| [MB-SIGN-09](#mb-sign-09) | `minibrain admin reset-password` says `has no local account` |
| [MB-SIGN-10](#mb-sign-10) | HTTP 421 `minibrain does not answer to this host name. …` |

| ID | [Machines and GPUs](#machines-and-gpus) |
|---|---|
| [MB-MACH-01](#mb-mach-01) | `cannot reach the coordinator at … (connection refused); …` |
| [MB-MACH-02](#mb-mach-02) | `cannot reach the coordinator at … (…); no routes yet; …` |
| [MB-MACH-03](#mb-mach-03) | `This machine's name gpu-01 resolves to 127.0.1.1, …` |
| [MB-MACH-04](#mb-mach-04) | A machine reads **Offline** |
| [MB-MACH-05](#mb-mach-05) | `the coordinator refused this machine: this worker runs minibrain …` |
| [MB-MACH-06](#mb-mach-06) | **Version drift** |
| [MB-MACH-07](#mb-mach-07) | **Disk low** |
| [MB-MACH-08](#mb-mach-08) | A machine with a GPU trains and serves on the CPU |
| [MB-MACH-09](#mb-mach-09) | The CUDA image does not see the GPU |
| [MB-MACH-10](#mb-mach-10) | `Waiting for an idle GPU on gpu-01 …`, `Waiting for a GPU on gpu-01 …` |
| [MB-MACH-11](../install/machine-health.md#mb-mach-11) | `Pool local-2 shares studio with pool local, …` |
| [MB-MACH-12](../install/machine-health.md#mb-mach-12) | `this join token was revoked` |
| [MB-MACH-13](../install/machine-health.md#mb-mach-13) | `invalid worker token; check MINIBRAIN_JOIN_TOKEN: …` |
| [MB-MACH-14](../install/machine-health.md#mb-mach-14) | `…; this machine's approval is forgotten: …` |
| [MB-MACH-15](../install/machine-health.md#mb-mach-15) | `this join token joins pool gpu-a10 only, not local` |
| [MB-MACH-16](../install/machine-health.md#mb-mach-16) | `the local pool is the coordinator's own machine; …` |
| [MB-MACH-17](../install/machine-health.md#mb-mach-17) | `an admin denied this machine`, `nobody approved this machine …` |
| [MB-MACH-18](../install/machine-health.md#mb-mach-18) | `this approval is for gpu-01 only, not gpu-02` |
| [MB-MACH-19](../install/machine-health.md#mb-mach-19) | `5 machines from this network (…) already wait for approval` |
| [MB-MACH-20](../install/machine-health.md#mb-mach-20) | `another worker named gpu-01 joined pool gpu-a10 at the same moment; …` |
| [MB-MACH-21](../install/machine-health.md#mb-mach-21) | `the coordinator at … answered 404 to POST /internal/worker/register: …` |
| [MB-MACH-22](../install/machine-health.md#mb-mach-22) | `--gpus device=0,1 found 1 of 2 NVIDIA GPUs on this machine (…); …` |
| [MB-MACH-23](../install/machine-health.md#mb-mach-23) | `CUDA_VISIBLE_DEVICES=4,5 already picks this worker's GPUs; …` |
| [MB-MACH-24](../install/gpus.md#mb-mach-24) | `nvidia-smi` lists the GPUs, but PyTorch fails with CUDA error 802 |
| [MB-MACH-25](../install/gpus.md#mb-mach-25) | SGLang stops with `CUDA compiler and CUDA toolkit headers are incompatible` |
| [MB-MACH-26](../build/monitoring.md#mb-mach-26) | `coordinator-01 is short of resources: CPU 98% for 7 min` |
| [MB-MACH-27](#mb-mach-27) | `Scoring job 12 does not fit on vm-01: it needs about 4.4 GB of RAM, …`, `Waiting for 4.4 GB of RAM on vm-01 …`, `… of unified memory …` |

| ID | [Model downloads](#model-downloads) |
|---|---|
| [MB-DL-01](#mb-dl-01) | **Needs access from the publisher**, or `… is gated. Accept its licence at …` |
| [MB-DL-02](#mb-dl-02) | `Needs …; … free on the disk that holds models (…). …` |
| [MB-DL-03](#mb-dl-03) | `Network policy is Allowlist …`, `Network policy is Offline: …` |
| [MB-DL-04](#mb-dl-04) | `Offline: downloads need a connection. Import the model files instead.` |
| [MB-DL-05](#mb-dl-05) | A model cannot be added from Hugging Face, or its download is refused |
| [MB-DL-06](#mb-dl-06) | `Only pickle weights found: pickle weights can run code when loaded; …` |
| [MB-DL-07](#mb-dl-07) | A base model's files are damaged or have moved |
| [MB-DL-08](#mb-dl-08) | `… is limiting downloads, continuing in … s` |

| ID | [Training](#training) |
|---|---|
| [MB-TRAIN-01](#mb-train-01) | **Train** is greyed out |
| [MB-TRAIN-02](#mb-train-02) | The run stays queued |
| [MB-TRAIN-03](#mb-train-03) | The Train page says no plan fits |
| [MB-TRAIN-04](#mb-train-04) | The training API answers 409 |
| [MB-TRAIN-05](#mb-train-05) | A version reads failed, with a reason |
| [MB-TRAIN-06](#mb-train-06) | On a Mac, the run starts again on the CPU |
| [MB-TRAIN-07](#mb-train-07) | `Overfitting from step N: fewer epochs or more dropout may help` |
| [MB-TRAIN-08](#mb-train-08) | **Update** says `The source changed since v1: text is gone…` |

| ID | [Evaluation](#evaluation) |
|---|---|
| [MB-EVAL-01](#mb-eval-01) | **Deploy vN** is greyed out: `Doesn't meet your deploy rule: …` |
| [MB-EVAL-02](#mb-eval-02) | No score yet, or `Queued · waiting for a worker to start scoring` |
| [MB-EVAL-03](#mb-eval-03) | Scores move a lot between versions |
| [MB-EVAL-04](#mb-eval-04) | **Data vs live** says the data changed |
| [MB-EVAL-05](#mb-eval-05) | **Invalid answers** above zero |
| [MB-EVAL-06](#mb-eval-06) | Scores lag after changing graders |
| [MB-EVAL-07](../build/monitoring.md#mb-eval-07) | `Support triage scores 18 points lower live than v4 held out` |

| ID | [Serving and the API](#serving-and-the-api) |
|---|---|
| [MB-SERVE-01](#mb-serve-01) | HTTP 401 `invalid API key`, `API key expired` |
| [MB-SERVE-02](#mb-serve-02) | HTTP 403 `this API key does not cover support-triage` |
| [MB-SERVE-03](#mb-serve-03) | HTTP 404 `support-triage is not deployed; …` |
| [MB-SERVE-04](#mb-serve-04) | HTTP 502 `The coordinator is not answering yet; …` |
| [MB-SERVE-05](#mb-serve-05) | `No gateway is set, so the Playground and stopping models …` |
| [MB-SERVE-06](#mb-serve-06) | HTTP 400 with a field in `param` |
| [MB-SERVE-07](#mb-serve-07) | HTTP 409 `… will not load against them: restore …'s original files …` |
| [MB-SERVE-08](#mb-serve-08) | HTTP 422 from `/v1/feedback`: `Send input with the feedback: …` |
| [MB-SERVE-09](#mb-serve-09) | HTTP 503 `overloaded`, `Retry-After: 5` |
| [MB-SERVE-10](#mb-serve-10) | HTTP 503 with `Retry-After: 10` |
| [MB-SERVE-11](#mb-serve-11) | `Waiting for a machine`, `Waiting for a machine in gpu-a10 to come online` |
| [MB-SERVE-12](#mb-serve-12) | "Fetching weights" for a long time |
| [MB-SERVE-13](#mb-serve-13) | `Moving to gpu-a10 failed: its engine in pool gpu-a10 failed to start. …` |
| [MB-SERVE-14](#mb-serve-14) | A pool reads "Too small", "No machine online" or "Not used for serving" in **Deploy** |
| [MB-SERVE-15](#mb-serve-15) | `Down · Out of memory` on the model, or on **Health** |
| [MB-SERVE-16](#mb-serve-16) | `… is down: no machine is running it` |
| [MB-SERVE-17](#mb-serve-17) | `Waiting for a free port on gpu-01` |
| [MB-SERVE-18](#mb-serve-18) | A custom model ignores your system message |
| [MB-SERVE-19](#mb-serve-19) | A revoked key still answers for a moment |
| [MB-SERVE-20](../build/monitoring.md#mb-serve-20) | `Qwen3-8B on gpu-01 · Weights missing` |
| [MB-SERVE-21](#mb-serve-21) | HTTP 503 `… did not finish loading within 5 minutes: …` |
| [MB-SERVE-22](#mb-serve-22) | HTTP 503 `… could not load: …` |
| [MB-SERVE-23](#mb-serve-23) | `Pool gpu-a10 has no room left to reserve for …`, `Fixed needs GPU sharing, …` |
| [MB-SERVE-24](#mb-serve-24) | HTTP 409 `Another request changed or deleted this at the same moment; …` |

| ID | [Agents (MCP)](../api/mcp.md#troubleshooting) |
|---|---|
| [MB-MCP-01](../api/mcp.md#mb-mcp-01) | `This API key calls models on /v1 only. …` |
| [MB-MCP-02](../api/mcp.md#mb-mcp-02) | `… needs a Builder key; a Builder or Admin creates one under API keys` |
| [MB-MCP-03](../api/mcp.md#mb-mcp-03) | `… needs an API key for all models; …` |
| [MB-MCP-04](../api/mcp.md#mb-mcp-04) | `… is not on this install; an admin downloads it in Discover` |
| [MB-MCP-05](../api/mcp.md#mb-mcp-05) | Tools are missing |
| [MB-MCP-06](../get-started/mcp-quickstart.md#mb-mcp-06) | The agent cannot reach `127.0.0.1:8000` |

| ID | [Audit log](../build/monitoring.md#health) |
|---|---|
| [MB-AUDIT-01](../build/monitoring.md#mb-audit-01) | `Audit log integrity broken at #…` |
| [MB-AUDIT-02](../build/monitoring.md#mb-audit-02) | `Audit events are not reaching the SIEM: …` |

## Where to look first

- **Home › Health** lists what needs attention, worst first, each with a link to the fix
  ([Health](../build/monitoring.md#health)).
- A failed job keeps its reason and log under **Jobs**. **Show library output** adds the libraries' own lines.
- A failed engine keeps its reason and log: the model's status, under its name, says why, and **Engine log** opens
  what it printed ([When an engine fails](../reference/how-serving-works.md#when-an-engine-fails)).
- A part of a page that fails to load says so in place, with **Retry**. **Details** shows the HTTP status, API path
  and request ID; search the coordinator's log for that ID ([Logs](logs.md#fields)).
- A process that stops prints why: read its terminal, or `docker logs minibrain`.
- **Settings › This install** shows the software versions and where settings, database and files live. For a support
  request, **Download diagnostics** there gives a zip of versions, settings, policies and recent warnings. Before it
  writes the zip, minibrain replaces the keys, tokens, passwords and credentials it holds with `[redacted]`, those it
  reads from the environment or from files included. Read the zip before you send it. Each download is in the
  [audit log](audit.md#download-events).

## Install and start

A message that starts with `minibrain install:` means the installer stopped before installing. Each message and its
fix: [Installer › Troubleshooting](../install/installer.md#troubleshooting).

### MB-INS-01

The shell does not find `minibrain` after the installer

**Cause:** uv's tool folder is not on `PATH` yet.

**Fix:** Run `uv tool update-shell` and open a new shell ([Installer](../install/installer.md#what-it-does)).

### MB-INS-02

The coordinator stops with `minibrain.yaml:` and a key, such as

```text
minibrain.yaml: data.row_limit: Input should be greater than or equal to 100
```

**Cause:** A value is invalid, or the file holds a secret.

**Fix:** Fix the key named. Secrets go in a file or variable the file names
([Configuration](../install/configuration.md#keep-secrets-out-of-it)).

### MB-INS-03

The first start stops with a reason about the admin email or password

**Cause:** `MINIBRAIN_ADMIN_PASSWORD_FILE` is missing or unreadable, the password is under 12 characters or too common,
or the email is malformed.

**Fix:** Fix it and start again ([First admin](../install/first-admin.md#create-the-admin-from-the-environment)).

### MB-INS-04

The setup link is lost, or

```text
This setup link was used or replaced. Run minibrain admin setup-link on the server for a new one.
```

**Cause:** The link works once, and a new one voids the old.

**Fix:** `minibrain admin setup-link`; in Docker, `docker exec minibrain minibrain admin setup-link`
([First admin](../install/first-admin.md#use-the-setup-link)).

### MB-INS-05

```text
This install already has an admin. Sign in, or run minibrain admin reset-password.
```

**Cause:** `setup-link` only creates the first admin.

**Fix:** Sign in, or [recover access](../install/first-admin.md#recover-access).

### MB-INS-06

In Docker, minibrain cannot write to `/data`

**Cause:** A bind mount there must be writable by uid 1000.

**Fix:** `sudo chown -R 1000:1000` on the host folder ([Docker](../install/docker.md#how-the-container-runs)).

### MB-INS-07

```text
Can't locate revision identified by '…'
```

**Cause:** An older release started on a database a newer one migrated.

**Fix:** Install the newer release, or restore the backup from before the upgrade
([Roll back](../install/upgrades.md#roll-back)).

### MB-INS-08

A database made by 0.1.0 does not upgrade

**Cause:** It predates the current migrations.

**Fix:** Start 0.1.1 or later on a new home folder and database ([Upgrades](../install/upgrades.md)).

### MB-INS-09

```text
the backup before migrating the database … failed, so nothing was migrated
```

**Cause:** The SQLite copy before a migration failed, such as on a full disk.

**Fix:** Fix the cause, or copy the database yourself and start once with `MINIBRAIN_UPGRADE_BACKUP=0`
([Upgrades](../install/upgrades.md#the-backup-before-migrating)).

### MB-INS-10

```text
this install already encrypts with a local master key that is not on this server: …
```

**Cause:** Every coordinator needs the key file the first one made.

**Fix:** Copy it, or mount it and set `MINIBRAIN_MASTER_KEY_FILE` ([Local key file](key-providers.md#local-key-file)).

### MB-INS-11

When adding a source

```text
The DuckDB … extension is not installed on this server, …
```

**Cause:** Native installs do not carry DuckDB extensions, and minibrain never downloads them while it runs.

**Fix:** `minibrain extensions install` ([Python and uv](../install/python.md#install-the-duckdb-extensions)).

## Sign-in

### MB-SIGN-01

```text
This page is not served over HTTPS, so your browser will not keep you signed in.
```

**Cause:** On plain HTTP anywhere but `localhost`, the browser drops the session cookie.

**Fix:** Put TLS in front of minibrain, or open it at `localhost` ([Sessions](accounts.md#sessions),
[TLS](network.md#tls)).

### MB-SIGN-02

```text
Wrong email or password
```

**Cause:** It does not say which.

**Fix:** An Admin sends a **New password link** from **Settings › Accounts**, or runs
`minibrain admin reset-password --email …`.

### MB-SIGN-03

```text
Too many failed sign-ins. Try again in N minutes.
```

**Cause:** 10 wrong passwords for one account from one address lock it there for 15 minutes.

**Fix:** Wait, or reset the password, which clears the lockout ([Passwords](accounts.md#passwords)).

### MB-SIGN-04

```text
Too many sign-in attempts from this address. Try again in N minutes.
```

**Cause:** 30 attempts per address in 5 minutes. Behind an untrusted proxy, everyone shares the proxy's address.

**Fix:** Wait. To count people apart, [trust the proxy](accounts.md#sign-in-through-a-reverse-proxy).

### MB-SIGN-05

```text
This link has expired or was already used. Ask an admin for a new one.
```

**Cause:** Invite and password links work once, for 24 hours.

**Fix:** An Admin sends a new one ([Invite people](accounts.md#invite-people)).

### MB-SIGN-06

**Ask an admin for access**

**Cause:** Signed in through single sign-on or a proxy, with no role.

**Fix:** An Admin gives a role under **Settings › Accounts**, or maps your group ([Roles](accounts.md#roles)).

### MB-SIGN-07

```text
This account is turned off. Ask an admin to turn it back on.
```

**Cause:** An Admin turned it off.

**Fix:** An Admin turns it on. The API keys it created were deleted and do not come back.

### MB-SIGN-08

Single sign-on returns to the sign-in page with a message

**Cause:** The message names the step, such as "The identity provider's settings do not match this install.".

**Fix:** Check `auth.oidc` and the redirect URI ([Single sign-on with OIDC](accounts.md#single-sign-on-with-oidc)).

### MB-SIGN-09

`minibrain admin reset-password` says `has no local account`

**Cause:** Single sign-on and proxy accounts have no password in minibrain.

**Fix:** Reset it at the identity provider, or add a local Admin account with `minibrain admin create`.

### MB-SIGN-10

HTTP 421

```text
minibrain does not answer to this host name. An admin lists the names it answers to in server.hosts.
```

**Cause:** `server.hosts` is set and the browser or client used a name it does not list.

**Fix:** Use a listed name, or add this one to `server.hosts` on the coordinator and every gateway
([Names minibrain answers to](accounts.md#names-minibrain-answers-to)).

## Machines and GPUs

`minibrain worker` stops with a line starting `minibrain worker:`. The line says why;
`the coordinator refused this machine:` for a refused credential. Each message and its fix:
[Machine health](../install/machine-health.md#when-the-worker-stops).

### MB-MACH-01

```text
cannot reach the coordinator at … (connection refused); check --coordinator and that minibrain coordinator runs there
```

**Cause:** The worker lost the coordinator. It says so once, keeps running, and logs
`coordinator reachable again at …`.

**Fix:** Check `--coordinator`, that the coordinator runs, and the [network](../install/machines.md#network).

### MB-MACH-02

From `minibrain gateway`

```text
cannot reach the coordinator at … (…); no routes yet; check --coordinator-url …
```

**Cause:** The gateway has never reached the coordinator, so it serves nothing. With a saved configuration it says
`serving the N routes it sent last`.

**Fix:** Check `--coordinator-url`. `it answered 401 Unauthorized` means a wrong `MINIBRAIN_GATEWAY_TOKEN`.

### MB-MACH-03

```text
This machine's name gpu-01 resolves to 127.0.1.1, …
```

**Cause:** Gateways on other machines cannot reach engines there.

**Fix:** Pass `--advertise` with an address they reach
([Add machines](../install/machines.md#what-runs-on-the-machine)).

### MB-MACH-04

A machine reads **Offline**

**Cause:** No check-in for 2 minutes.

**Fix:** Check the worker runs and reaches the coordinator; its sheet says how under **How to fix**
([Heartbeats and offline](../install/machine-health.md#heartbeats-and-offline)).

### MB-MACH-05

```text
the coordinator refused this machine: this worker runs minibrain 0.2.0 and the coordinator runs 0.2.1: …
```

**Cause:** Another release than the coordinator's.

**Fix:** Install the coordinator's release and start again
([Machines on another release](../install/upgrades.md#machines-on-another-release)).

### MB-MACH-06

**Version drift**

**Cause:** Its torch, transformers or peft differ from the coordinator's.

**Fix:** Install the coordinator's versions ([Version drift](../install/machine-health.md#version-drift)).

### MB-MACH-07

**Disk low**

**Cause:** Less free than **Free disk below** (20 GB by default) under `MINIBRAIN_HOME`.

**Fix:** Free space; **Infrastructure › Storage** shows what uses it.

### MB-MACH-08

A machine with a GPU trains and serves on the CPU

**Cause:** The PyTorch build decides. Windows gets the CPU build from PyPI, Docker on macOS has no GPU, and uv's `auto`
picks CPU with no driver.

**Fix:** **Infrastructure › Machines** shows each device. Install the build for your GPU
([GPUs](../install/gpus.md#choose-another-build)).

### MB-MACH-09

The CUDA image does not see the GPU

**Cause:** The host needs an NVIDIA driver for CUDA 13.2, the NVIDIA Container Toolkit and `--gpus all`.

**Fix:** `nvidia-smi` on the host must show CUDA Version 13.2 or higher
([Docker](../install/docker.md#run-on-nvidia-gpus)).

### MB-MACH-10

```text
Waiting for an idle GPU on gpu-01 for training job 12: …
Waiting for 2 idle GPUs on gpu-01 for …
Waiting for a GPU on gpu-01 with 38 GB free …
```

**Cause:** Always on and Fixed models and other jobs hold the GPUs, and a job makes room only by unloading On demand
models; with GPU sharing, no GPU has that much room. The message says what holds each GPU.

**Fix:** It starts when a GPU frees up. To free one, deploy a model there as On demand or undeploy it
([GPU classes](../build/gpu-classes.md#rules)).

### MB-MACH-27

```text
Scoring job 12 does not fit on vm-01: it needs about 4.4 GB of RAM, and vm-01 has 3.8 GB of RAM (3.2 GB after 15% headroom). …
Waiting for 4.4 GB of RAM on vm-01 for the engine for qwen3-0.6b: 2.4 GB free after 15% headroom (scoring job 12 holds 4.4 GB).
Scoring job 12 does not fit on mac-01: it needs about 4.4 GB of unified memory, and macOS lets the GPU on mac-01 use 3.0 GB of its 8.0 GB. …
```

**Cause:** On a machine with no GPU, models load into RAM, and on a Mac into unified memory. The first: the model
needs more than 85% of the machine's RAM, or more than the share of a Mac's memory macOS lets the GPU use. The second:
it fits, but engines and jobs already running hold the rest.

**Fix:** For the first, use a smaller base, a machine with more memory or a GPU, or a CPU with bf16 support, which
loads 16-bit weights at half the size (`minibrain check` says which). The second starts by itself when the memory
frees ([RAM on a machine with no GPU](../install/gpus.md#ram-on-a-machine-with-no-gpu),
[Apple silicon](../install/gpus.md#apple-silicon)).

## Model downloads

### MB-DL-01

**Needs access from the publisher**, or

```text
… is gated. Accept its licence at … and set HF_TOKEN on the minibrain server, then retry.
```

**Cause:** The model is gated on Hugging Face.

**Fix:** Accept its licence, set `HF_TOKEN` on the server and restart
([Download a catalogue model](../build/models.md#download-a-catalogue-model)).

### MB-DL-02

```text
Needs …; … free on the disk that holds models (…). Delete unused models or free up space.
```

**Cause:** A download needs its size plus 1 GB free.

**Fix:** Free space or delete models. A download stopped by a full disk resumes.

### MB-DL-03

```text
Network policy is Allowlist and … is not on it
Network policy is Offline: minibrain does not contact …
```

**Cause:** The Network policy does not allow the host.

**Fix:** An Admin adds the host or changes the policy under **Settings › Network**
([What leaves your network](network.md#what-leaves-your-network)).

### MB-DL-04

```text
Offline: downloads need a connection. Import the model files instead.
```

**Cause:** The install runs offline.

**Fix:** Import from a folder on the server ([Carry model weights](../install/air-gapped.md#carry-model-weights)).

### MB-DL-05

A model cannot be added from Hugging Face, or its download is refused

**Cause:** **Model sources** allows approved publishers and **Allowed licences** selected licences by default.

**Fix:** An Admin changes the policy ([Licences and policies](../build/models.md#licences-and-policies)).

### MB-DL-06

```text
Only pickle weights found: pickle weights can run code when loaded; use the safetensors version
```

**Cause:** Imports take `.safetensors` only.

**Fix:** Use the safetensors version ([Import a model](../build/models.md#import-a-model)).

### MB-DL-07

A base model's files are damaged or have moved

**Cause:** Each file is recorded with its SHA-256.

**Fix:** **Verify files**, then **Download again** (**Import again** for an import), or point it at the new location.
After a restore without base models, **Download missing** on **Models** fetches them
([After it is on the install](../build/models.md#after-it-is-on-the-install)).

### MB-DL-08

```text
https://huggingface.co is limiting downloads, continuing in 241 s; a free HF_TOKEN on the minibrain server raises the limit
https://huggingface.co is still limiting downloads, retry later; a free HF_TOKEN on the minibrain server raises the limit
```

**Cause:** Hugging Face limits requests per 5 minutes: per IP address without a token, so everyone behind one office
address or VPN shares the limit, and per account with one
([Hugging Face's limits](https://huggingface.co/docs/hub/rate-limits)).

**Fix:** For the first, nothing: the download waits as long as it is asked to, then continues. After 6 waits for one
file it stops with the second. Set `HF_TOKEN` on the server, restart and retry; finished files are kept.

## Training

### MB-TRAIN-01

**Train** is greyed out

**Cause:** Its tooltip says why: the base is downloading, the dataset has under 10 rows, or the base is quantized.

**Fix:** Wait, add rows, or use the full-precision format ([Start a run](../build/training.md#start-a-run)).

### MB-TRAIN-02

The run stays queued

**Cause:** **Where it can start** on the job page says why per pool: no worker, no GPU with room and what holds it, or
jobs ahead.

**Fix:** Start a worker, undeploy what holds the GPU, or wait
([Why a queued job waits](../build/training.md#why-a-queued-job-waits)).

### MB-TRAIN-03

The Train page says no plan fits

**Cause:** Even the smallest plan needs more memory than the machine has; the page says how much.

**Fix:** Another pool or a smaller base. QLoRA needs the `qlora` extra on the worker
([Memory planning](../build/training-recipes.md#memory-planning)).

### MB-TRAIN-04

The training API answers 409

**Cause:** Nothing fits; the body has the Train page's sentence.

**Fix:** [Training API](../build/training-recipes.md#training-api).

### MB-TRAIN-05

A version reads failed, with a reason

**Cause:** A retryable failure runs again, up to 3 attempts; an attempt past 24 hours fails for good
([When an attempt fails](../reference/jobs.md#when-an-attempt-fails)).

**Fix:** **View logs**, fix the cause, **Retry**
([Pause, cancel and retry](../build/training.md#pause-cancel-and-retry)).

### MB-TRAIN-06

On a Mac, the run starts again on the CPU

**Cause:** A run that fails or stalls on the Apple GPU moves to the CPU and stays there.

**Fix:** Nothing ([Apple silicon](../install/gpus.md#apple-silicon)).

### MB-TRAIN-07

Under the loss chart

```text
Overfitting from step N: fewer epochs or more dropout may help
```

**Cause:** The run's loss curves say so.

**Fix:** Train again with fewer epochs or more dropout ([Follow the run](../build/training.md#follow-the-run)).

### MB-TRAIN-08

**Update** says

```text
The source changed since v1: text is gone…
```

**Cause:** A column the dataset reads left its source.

**Fix:** **Use** the column offered, pick another, or restore it
([When a source's schema changes](../build/data.md#when-a-sources-schema-changes)).

## Evaluation

### MB-EVAL-01

**Deploy vN** is greyed out

```text
Doesn't meet your deploy rule: …
```

**Cause:** The version fails a check of the deploy rule.

**Fix:** Train a better version, or change the rule under **Evaluation › How it's scored**. A version that was live
before always deploys ([The deploy rule](../build/evaluation.md#the-deploy-rule)).

### MB-EVAL-02

No score yet, or

```text
Queued · waiting for a worker to start scoring
```

**Cause:** Scoring is a job: it needs the base and a free worker in a training pool.

**Fix:** Wait for the base, and check **Infrastructure › Machines**.

### MB-EVAL-03

Scores move a lot between versions

**Cause:** Under 50 held-out rows, one row moves the score by several points.

**Fix:** Add rows ([When to train](../build/training.md#when-to-train)).

### MB-EVAL-04

**Data vs live** says the data changed

**Cause:** The versions were scored on different held-out rows.

**Fix:** Follow its link to compare ([How a version is scored](../build/evaluation.md#how-a-version-is-scored)).

### MB-EVAL-05

**Invalid answers** above zero

**Cause:** Some answers fall outside the labels or JSON schema.

**Fix:** Read the version's **Mistakes** on **Evaluations**
([The Evaluations page](../build/evaluation.md#the-evaluations-page)).

### MB-EVAL-06

Scores lag after changing graders

**Cause:** **Save and re-score** starts one job per scored version.

**Fix:** Follow them under **Jobs** ([How it's scored](../build/evaluation.md#how-its-scored)).

## Serving and the API

Every status and body: [Errors](../api/overview.md#errors).

### MB-SERVE-01

HTTP 401

```text
invalid API key
API key expired
```

**Cause:** Missing, unknown, revoked or expired key.

**Fix:** Send a valid key as `Authorization: Bearer mb_…` ([Create an API key](../api/overview.md#create-an-api-key)).

### MB-SERVE-02

HTTP 403

```text
this API key does not cover support-triage
```

**Cause:** The key names other models.

**Fix:** **Edit scope**, or create a key for this model.

### MB-SERVE-03

HTTP 404

```text
support-triage is not deployed; deploy it, or call one of its versions such as support-triage@1
```

**Cause:** No live version.

**Fix:** Deploy one, or call one by number ([Deployments](../build/deployments.md#deploy-a-version)).

### MB-SERVE-04

HTTP 502

```text
The coordinator is not answering yet; it starts or restarts in a few seconds. Try again.
```

**Cause:** `minibrain serve`'s coordinator is starting.

**Fix:** Wait; `/v1` keeps answering
([When the coordinator is down](../reference/how-serving-works.md#when-the-coordinator-is-down)).

### MB-SERVE-05

```text
No gateway is set, so the Playground and stopping models cannot reach an engine: …
```

**Cause:** A standalone coordinator has no `MINIBRAIN_GATEWAY_URL`.

**Fix:** Set it to a gateway's address and restart
([Configuration](../install/configuration.md#environment-variables)).

### MB-SERVE-06

HTTP 400 with a field in `param`

**Cause:** The field is invalid or unsupported. A custom model also needs the last message to be `user` or a `tool`
result.

**Fix:** Fix the field ([Messages](../api/chat-completions.md#messages)).

### MB-SERVE-07

HTTP 409

```text
… will not load against them: restore …'s original files or train a new version.
```

**Cause:** The base's files changed after training.

**Fix:** Restore them, or train a new version.

### MB-SERVE-08

HTTP 422 from `/v1/feedback`

```text
Send input with the feedback: …
```

**Cause:** The model does not keep inputs, so feedback must carry one.

**Fix:** Send `input`, or turn the switch on ([Feedback](../build/feedback.md#send-feedback-from-an-app)).

### MB-SERVE-09

HTTP 503 with `Retry-After: 5`

```text
overloaded
```

**Cause:** The gateway is at its limit, 64 calls by default.

**Fix:** Retry. Raise `MINIBRAIN_GATEWAY_CONCURRENCY`, or add gateways and replicas
([Busy and starting models](../api/overview.md#busy-and-starting-models)).

### MB-SERVE-10

HTTP 503 with `Retry-After: 10`

**Cause:** The engine is starting or fetching weights.

**Fix:** Retry; raise the SDK's `max_retries` for slow starts.

### MB-SERVE-11

On the model, or in the Playground

```text
Waiting for a machine
Waiting for a machine in gpu-a10 to come online
```

**Cause:** No machine of the pool is online.

**Fix:** Start a worker there, or deploy to another pool
([Deploy a version](../build/deployments.md#deploy-a-version)).

### MB-SERVE-12

"Fetching weights" for a long time

**Cause:** A machine copies base weights; its engine logs progress every 30 seconds.

**Fix:** Wait, and read that engine's log
([Weights on other machines](../reference/how-serving-works.md#weights-on-other-machines)).

### MB-SERVE-13

```text
Moving to gpu-a10 failed: its engine in pool gpu-a10 failed to start. It stays on local.
```

**Cause:** The new engine did not start, or no machine was online for 5 minutes.

**Fix:** Fix the pool, then move again ([Move to another pool](../build/deployments.md#move-to-another-pool)).

### MB-SERVE-14

A pool reads "Too small", "No machine online" or "Not used for serving" in **Deploy**

**Cause:** The model does not fit, nothing is online, or the pool trains only.

**Fix:** Pick another pool, add a machine, or change **Used for** ([Pool use](../build/deployments.md#pool-use)).

### MB-SERVE-15

On the model, or on **Health**

```text
Down · Out of memory
```

**Cause:** Its engine could not load or exited; the part after the dot says why.

**Fix:** Follow the advice, read **View engine log**, then **Retry**
([When an engine fails](../reference/how-serving-works.md#when-an-engine-fails)).

### MB-SERVE-16

```text
… is down: no machine is running it
```

**Cause:** No machine of the pool runs it.

**Fix:** Start a worker there, or deploy elsewhere ([Machine health](../install/machine-health.md#troubleshooting)).

### MB-SERVE-17

```text
Waiting for a free port on gpu-01
```

**Cause:** Every `--engine-ports` port on every machine that fits is taken.

**Fix:** Undeploy a model there, or widen `--engine-ports`. It starts once a port frees
([Pools](../build/deployments.md#pools)).

### MB-SERVE-18

A custom model ignores your system message

**Cause:** It answers after its own instructions and drops `system` and `developer` messages.

**Fix:** Change the model's instructions ([Messages](../api/chat-completions.md#messages)).

### MB-SERVE-19

A revoked key still answers for a moment

**Cause:** Gateways pick up key changes within about a second.

**Fix:** Nothing ([The request path](../reference/how-serving-works.md#the-request-path)).

### MB-SERVE-21

HTTP 503 with `Retry-After: 30`

```text
support-triage did not finish loading within 5 minutes: it is waiting for a GPU held by …; try again in 30 s (request …)
```

**Cause:** The model is On demand and was unloaded. The call waited for it to load, up to the **Wait for a model to
load** policy, and the message says what the load waits for: a GPU, a machine or a free engine port. `code` is
`model_load_timeout`.

**Fix:** Retry. For a model that must answer at once, deploy it Always on or Fixed
([When an On demand model loads](../build/gpu-classes.md#when-an-on-demand-model-loads)).

### MB-SERVE-22

HTTP 503

```text
support-triage could not load: …
```

**Cause:** The engine of an unloaded On demand model failed to start while the call waited. `code` is
`model_load_failed`.

**Fix:** Read the model's status and **View engine log**, then **Retry**
([When an engine fails](../reference/how-serving-works.md#when-an-engine-fails)).

### MB-SERVE-23

HTTP 422 from **Deploy**

```text
Pool gpu-a10 has no room left to reserve for Support triage as Always on: GPU 0 of gpu-01 holds …. Pick On demand, fewer replicas or another pool.
Fixed needs GPU sharing, which is off: …
```

**Cause:** Always on and Fixed models reserve their memory and are never overbooked: the first message names what
holds each GPU. Fixed needs **GPU sharing** on.

**Fix:** Pick On demand, fewer replicas or another pool, or have an Admin turn on **Settings › Compute › GPU sharing**
([GPU classes](../build/gpu-classes.md#rules)).

### MB-SERVE-24

HTTP 409 from `/api`

```text
Another request changed or deleted this at the same moment; reload and retry.
```

**Cause:** Another request, another tab or minibrain itself changed or deleted the same model, version or setting
while this request was saving, and this request stopped rather than overwrite it.

**Fix:** Reload the page, or read the item again through the API, and retry if it is still there. A delete of a model
that is already gone answers 404 instead, and two deletes of one model at once are one delete.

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

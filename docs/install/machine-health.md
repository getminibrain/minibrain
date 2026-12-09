---
title: Machine health
description: See whether joined machines are online and current, drain and remove them, and fix what Infrastructure reports.
sidebar:
  order: 9
---

**Infrastructure › Machines** shows every machine with its status, and **Home › Health** warns about the ones
that need you. Click a machine's row to open its sheet: problems with **How to fix**, hardware, what runs there, live
usage, library versions, how it joined, the last heartbeat and, for admins, the actions to drain or remove it.

Under **Connection**, **Joined** says how the machine got in: with the pool's join token, or approved by whom and
when. That approval is read from the audit log, so admins get **View in audit log** beside it, which opens the
**Machine approved** event. Once audit retention has deleted that event, it reads "Approved; its audit event was
deleted".

## The machine list

**Infrastructure › Machines** lists each pool with its machines under it. A pool's row shows its name, what it is
used for, its problems, how many of its machines are online and its description, then its GPUs, GPU memory, CPU and
RAM across its online machines and what runs there; its **…** menu holds the pool settings and the join token. **All
pools** at the bottom adds them up, counting a machine in two pools once. Each machine shows:

| Column | Shows |
|---|---|
| **Machine** | Its name, everything that runs on it (**Coordinator · worker · gateway** on a machine that runs all three, **Worker · jobs only** for one started with `--no-serve`, **Gateway** for a machine that runs only one; hover the label for each), and its cores and RAM; hover the icon for the operating system |
| **Status** | Online, Offline, Draining or Drained, with its problems such as **Version drift** |
| **GPU** and **GPU memory** | The accelerator, and each GPU's memory in use against its size |
| **CPU** and **RAM** | The latest load and memory in use |
| **Running** | The engines and jobs on it now |

Bars turn amber at 85% and red at 95%.

A machine that runs only a gateway (`minibrain gateway`) gets its own row under **Gateways**, labelled **Gateway**,
with the address it answers `/v1` on, and its status: **Healthy** while it checks in (every 10 seconds), **Config
behind** while it serves an older configuration than the coordinator's, and **Offline** after 90 seconds without a
check-in. A gateway on a coordinator or worker machine shows on that machine's row as **· gateway**.

Click a row for its details, in this order:

1. **Hardware**: its GPUs, memory for models, RAM, CPU, operating system, address, role, backends, disks and last
   check-in.
2. **Models**: up to 5 models running or trying to run there, each with its state (Ready, Loading, Fetching weights,
   Failed, Waiting for a free port), its backend (vLLM, SGLang, MLX, llama.cpp, Transformers) and the memory it holds;
   a link lists the rest under **Group by** › **Model**.
3. **Usage**: the memory gauge and the CPU, GPU and memory charts of the last hour.
4. **Jobs**: the jobs running there and the last ones it finished, with their status and when.

Versions (opened when they differ from the coordinator's) and **Drain** and **Remove** follow. A gateway's details
show its address, zone, last check-in, start and whether its configuration is current.

- Search by machine name, and filter by status, pool, role and accelerator with the menus beside the search.
- Click a column header to sort, and drag a column's edge to resize it; **View options** › **Reset column widths**
  puts the widths back.
- **Group by** › **Model** lists each deployed model with the machines that serve it, and the search then also finds
  models. **Group by** › **Pool** is the default.
- Machines in training and serving pools are meant to run full, so their load raises nothing. When the coordinator's own machine
  stays busy, admins get a notification under the bell instead
  ([Resource alerts](../guides/monitoring.md#resource-alerts)).

## Heartbeats and offline

Workers check in with the coordinator every 10 seconds, and engines report through their worker every 10 seconds. Each
check-in carries the machine's hardware, a usage sample, the engines it runs and, when the machine is free, a request
for a job; the answer says which engines to run and may hand over a job. A machine that goes quiet is taken out of use in steps:

| Silent for | Effect |
|---|---|
| 30 seconds | Its engines leave gateway routing; replicas move to other online machines of the pool |
| 60 seconds | A job it runs is queued again while it has attempts left |
| 2 minutes | Offline: Status reads "Offline" and for how long, and Health warns "gpu-01 is offline" |
| 24 hours | The warning offers admins **Remove** |
| 7 days | Forgotten, except machines that joined by approval: they stay listed until removed |

A drained machine raises no offline warning. When the coordinator is down, a worker logs
`cannot reach the coordinator at <address> (<reason>); check --coordinator and that minibrain coordinator runs there` once,
retries every 30 seconds at most, logs `coordinator reachable again at <address>` and carries on; it needs no restart. The
reason is `connection refused`, `timed out`, `name not found` or the HTTP status it answered.

## Usage

The sheet's **Live** section charts the last hour, one point a minute: **CPU and GPU busy**, and memory in use (GPU
memory and RAM on a GPU machine, the shared memory on a Mac), each with its peak. Hover a chart for the values at
that minute. Below them, a machine with several GPUs lists each GPU's memory and how busy it is. **Hardware** shows
the disk under `MINIBRAIN_HOME` with its free space and, on an NVIDIA machine, **Visible GPUs**: the GPU ids its worker
may use from `CUDA_VISIBLE_DEVICES` or `--gpus device=…`, or All. Each GPU is listed under its id.

- GPU figures come from `nvidia-smi` or `rocm-smi` when either is on the machine's `PATH`. On a Mac, how busy the
  GPU is comes from `ioreg`, which needs no administrator rights.
- Apple silicon and CPU machines report no GPU entry; their model memory is host RAM.
- A value the machine cannot read shows as "Not reported" rather than a guess.
- The coordinator keeps the hour of history in memory: restarting the coordinator starts it again.

## Version drift

Each machine reports its minibrain, torch, transformers and peft versions, the engine libraries it has, and CUDA and
the NVIDIA driver, or ROCm. Its sheet lists them under **Versions** beside the coordinator's. minibrain, torch, transformers and
peft are compared with the coordinator, ignoring a build tag such as `+cu132`.

Another minibrain release is refused, not flagged: the coordinator turns the worker away when it joins and on every call after
([Machines on another release](upgrades.md#machines-on-another-release)). A difference in torch, transformers or peft
does not stop the machine, but its Status reads **Version drift**, its row under **Versions** is highlighted, and
Health warns "gpu-01 runs other library versions than the coordinator: torch 2.8.0 (the coordinator has 2.9.0)".

To fix it, install the coordinator's versions on the machine, then restart the worker with the command under **How to fix**. In
Docker, run the coordinator's image tag. A native install resolves torch, transformers and peft when it installs, so pin them:

```sh
uv tool install --python 3.12 minibrain==<version> \
  --with torch==<version> --with transformers==<version> --with peft==<version>
```

Upgrading the coordinator and its machines: [Upgrades](upgrades.md).

## Drain and remove a machine

Open the machine's sheet; **Actions** (admins only, audited):

| Action | Effect |
|---|---|
| **Drain** | Running jobs finish and no new job starts. Each engine serves until another machine in the pool has its model ready, then stops; a model no other machine can take keeps serving here. Status reads Draining, then Drained |
| **Undrain** | The machine takes jobs and engines again |
| **Remove from pool** | Only once the machine is drained and idle, or offline. It leaves the pool, and its worker stops at its next check-in |

A token-joined worker stops with "An admin removed gpu-01 from pool gpu-a10. Restart minibrain worker on gpu-01 to join
the pool again." To keep it out, stop the worker there, and rotate the pool's join token if it may have been copied. A
machine that joined by approval must be approved again. The coordinator cannot be drained or removed.

## Troubleshooting

Problems show in a machine's Status and its sheet, as a badge on the pool's row, and under Health:

| Problem | Shown as | Fix |
|---|---|---|
| gpu-01 is offline | Offline 3h | Check the worker runs and reaches the coordinator; **How to fix** gives the command that restarts it. After a day, **Remove** |
| gpu-01 runs other library versions than the coordinator: … | Version drift | [Version drift](#version-drift) |
| gpu-01's disk (/data) has only 6.2 GB free | Disk low | Under the **Free disk below** setting, 20 GB by default (Settings › Compute), on the disk under `MINIBRAIN_HOME`. The sheet says how much minibrain keeps there; **Infrastructure › Storage** lists the disks of other machines |
| The engine for Qwen3-8B on gpu-01 failed: out of memory | Engine failed | Critical. The sheet shows the reason, the advice, the engine's last lines, **View engine log** and **Retry** ([When an engine fails](../reference/how-serving-works.md#when-an-engine-fails)) |
| Support triage v3 is down: out of memory | Badge on the pool's row | Critical. The words after the colon are the reason its engine failed: as above. "No machine is running it" there means none started: the model reads "Waiting for a machine in gpu-a10" while no worker of its pool is online: start one, or deploy to another pool |
| Support triage v3 is waiting for a free port on gpu-01 | Warning | Every port in that worker's `--engine-ports` range is in use: undeploy another model in the pool, or restart the worker with a wider range |
| Pool local-2 shares studio with pool local, … | Shared machine | [Shared machines](#shared-machines) |

## Shared machines

Two online workers on one machine in different pools both count its GPU and memory, so placement can overcommit it.
Health warns for each of their pools, admins get a notification under the bell, and the worker that joined second printed
a warning when it started:

> Pool local-2 shares studio with pool local, which can overcommit it; run one worker per machine

Only workers that checked in within the last 2 minutes count: a worker from an earlier `minibrain serve` that is now
offline, or a coordinator started without its own worker, shares nothing.

minibrain takes two machines as one when they report the same name, system, CPU count, RAM and accelerator. Workers
on one NVIDIA machine that use different GPUs (`--gpus device=…` or `CUDA_VISIBLE_DEVICES`) share nothing, and the
warning then adds "or give each worker its own GPUs with --gpus device=<ids>" when the GPUs can be split.

To fix it, stop all but one of the workers, or restart them on GPUs of their own:
[One worker per machine](machines.md#one-worker-per-machine). The warning goes within two minutes of the other worker
going offline, or at once when you remove it.

## When the worker stops

A worker's engines and jobs stop with it: on a clean stop it ends them itself, and an engine or job whose worker was
killed stops within a few seconds on its own. A stopped job runs again when its lease runs out, from its last
checkpoint when it has one.

When `minibrain worker` stops, it prints why after `minibrain worker:`, with `the coordinator refused this machine:` first for a
refused credential:

| Message | Fix |
|---|---|
| `this join token was revoked` | The token was rotated: use the new one |
| `invalid worker token; check MINIBRAIN_JOIN_TOKEN: …` | Copy the token again, or rotate it |
| `…; this machine's approval is forgotten: run minibrain worker again to ask for a new one` | Run it again and approve the new code |
| `this join token joins pool gpu-a10 only, not local` | Add `--pool gpu-a10` |
| `the local pool is the coordinator's own machine; name another pool with --pool` | Name another pool |
| `an admin denied this machine`, `nobody approved this machine within an hour; …` | Run it again and approve the new code |
| `this approval is for gpu-01 only, not gpu-02` | The machine was renamed: delete `worker/approval.json` under `MINIBRAIN_HOME` and ask again |
| `5 machines from this address already wait for approval` | Approve or deny the waiting requests |
| `This machine's name gpu-01 resolves to 127.0.1.1, …` | Pass `--advertise` with an address other machines reach |
| `another worker named gpu-01 joined pool gpu-a10 at the same moment; …` | Two workers with one name joined one pool at once. Run one worker per machine, and give machines in a pool different names |
| `cannot reach the coordinator at https://minibrain.corp (…); …` | Only while asking for approval: check `--coordinator`, that the coordinator runs and the [network](machines.md#network) |
| `the coordinator at https://minibrain.corp answered 404 to POST /internal/worker/register: Not Found; check that --coordinator is the coordinator's address` | `--coordinator` points at another server: give the coordinator's address |
| `--gpus device=0,1 found 1 of 2 NVIDIA GPUs on this machine (…); check the ids with nvidia-smi` | Use the GPU ids `nvidia-smi` lists |
| `CUDA_VISIBLE_DEVICES=4,5 already picks this worker's GPUs; drop it or --gpus device=0,1` | Pick the GPUs one way only |

Two things keep it running instead of stopping it:

- `Waiting for the coordinator: cannot reach the coordinator at … (…); check that the coordinator is running and that --coordinator is its address`, said
  once at start: check `--coordinator` and the [network](machines.md#network). It joins as soon as the coordinator answers.
- `cannot reach the coordinator at … (…); check --coordinator and that minibrain coordinator runs there`, once, after it
  joined: the coordinator restarted or the network dropped. `coordinator reachable again at …` follows when it is back.

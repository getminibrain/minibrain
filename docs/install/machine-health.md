---
title: Machine health
description: See whether joined machines are online and current, drain and remove them, and fix what Infrastructure reports.
sidebar:
  order: 15
---

**Infrastructure › Machines** lists every machine with its status, and **Home › Health** warns about the ones that
need you. Click a machine for its sheet: problems with **How to fix**, hardware, **GPU memory** by what holds each GPU
([GPU classes](../build/gpu-classes.md#where-to-see-it)), what runs there, live usage, versions, how it joined and,
for Admins, **Drain** and **Remove from pool**.

:::note[At a glance]
- Find a message under [Troubleshooting](#troubleshooting) or [When the worker stops](#when-the-worker-stops).
- A machine silent for 2 minutes reads Offline.
:::

<img class="docs-shot dark:sl-hidden" data-path="/infrastructure/machines" src="../assets/screenshots/machine-light.webp" alt="The sheet of the machine a100-01, open over Infrastructure: online with a worker, its two A100 GPUs, CPU, RAM, disk and installed engines, the memory of each GPU, and Invoice fields v0 as its one model">
<img class="docs-shot light:sl-hidden" data-path="/infrastructure/machines" src="../assets/screenshots/machine-dark.webp" alt="The sheet of the machine a100-01, open over Infrastructure: online with a worker, its two A100 GPUs, CPU, RAM, disk and installed engines, the memory of each GPU, and Invoice fields v0 as its one model">

## The machine list

Machines are grouped by pool. A pool's row shows what it is used for, its problems, how many machines are online, and
their GPUs, memory, CPU and what runs there; its **…** menu holds the pool settings and the join token. **All pools**
adds them up, counting a machine in two pools once.

| Column | Shows |
|---|---|
| **Machine** | Its name, its cores and RAM, and what runs on it: **Coordinator · worker · gateway**, **Worker · jobs only** for `--no-serve`, or **Gateway** |
| **Status** | **Ready**, **Loading**, **Draining**, **Drained** or **Offline**, or its problems, such as **Version drift** |
| **GPU**, **GPU memory** | The accelerator, and each GPU's memory in use against its size |
| **CPU**, **RAM** | The latest load and memory in use |
| **Running** | The engines and jobs on it now |

- Bars turn amber at 85% and red at 95%. Busy pool machines raise nothing: only the coordinator's own machine raises
  a [resource alert](../build/monitoring.md#resource-alerts).
- **Group by › Model** lists each deployed model with the machines that serve it; **Pool** is the default.
- A machine that runs only `minibrain gateway` shows under **Gateways** with its `/v1` address: **Healthy** while it
  checks in every 10 seconds, **Config behind** while it serves an older configuration, **Offline** after 90 seconds
  without one.
- **Joined**, on the sheet, says how the machine got in: the pool's join token, or approved by whom and when, with
  a link to the event in the **Audit log**.

## Heartbeats and offline

Workers check in every 10 seconds, and engines report every 10 seconds through their worker. A machine that goes quiet
is taken out of use in steps:

| Silent for | Effect |
|---|---|
| 30 seconds | Its engines leave gateway routing; replicas move to other online machines of the pool |
| 60 seconds | A job it runs is queued again, while it has attempts left |
| 2 minutes | Offline: Health warns "gpu-01 is offline" |
| 24 hours | The warning offers Admins **Remove** |
| 7 days | Forgotten, unless it joined by approval: those stay listed until removed |

A drained machine raises no offline warning. A worker that loses the coordinator logs
`cannot reach the coordinator at <address> (<reason>); check --coordinator and that minibrain coordinator runs there`
once, retries every 30 seconds at most, and logs `coordinator reachable again at <address>` when it is back. It needs
no restart.

## Usage

The sheet's **Usage** section charts the last hour, one point a minute: CPU and GPU busy, and memory in use, each with
its peak. A machine with several GPUs lists each one's memory and load. **Hardware** shows the disk under the home
folder with its free space and, on NVIDIA, **Visible GPUs**: the GPUs its worker may use, or All.

- GPU figures come from `nvidia-smi` or `rocm-smi` on the machine's `PATH`; on a Mac, GPU load comes from `ioreg`.
- Apple silicon and CPU machines report no GPU entry: their model memory is RAM.
- A value the machine cannot read shows as "Not reported".
- The coordinator keeps the hour in memory, so a restart of the coordinator starts it again.

## Version drift

Each machine reports its minibrain, torch, transformers and peft versions, its engine libraries, and CUDA and the
NVIDIA driver, or ROCm. The sheet lists them under **Versions** beside the coordinator's.

- Another minibrain release is refused, not flagged
  ([Machines on another release](upgrades.md#machines-on-another-release)).
- Another torch, transformers or peft keeps the machine running, but its Status reads **Version drift** and Health
  warns "gpu-01 runs other library versions than the coordinator: torch 2.8.0 (the coordinator has 2.9.0)". A build
  tag such as `+cu132` does not count.

To fix it, install the coordinator's versions on the machine and restart the worker with the command under **How to
fix**. In Docker, run the coordinator's image tag. A native install picks those libraries when it installs, so pin
them:

```sh
uv tool install --python 3.12 minibrain==<version> \
  --with torch==<version> --with transformers==<version> --with peft==<version>
```

## Drain and remove a machine

Needs: the Admin role. Each action is on the machine's sheet, and each is audited.

| Action | Effect |
|---|---|
| **Drain** | Running jobs finish and no new job starts. Each engine serves until another machine of the pool has its model ready, then stops; a model no other machine can take keeps serving here. Status reads Draining, then Drained |
| **Undrain** | The machine takes jobs and engines again |
| **Remove from pool** | Once the machine is drained and idle, or offline. It leaves the pool, and its worker stops at its next check-in |

A removed worker stops with "An admin removed gpu-01 from pool gpu-a10. Restart minibrain worker on gpu-01 to join the
pool again." A machine that joined by approval needs a new approval. The coordinator cannot be drained or removed.

:::caution
To keep a removed machine out, stop the worker, and rotate the pool's join token if it may have been copied.
:::

## Troubleshooting

Problems show in a machine's Status and sheet, on its pool's row, and under Health:

### MB-MACH-04

```text
gpu-01 is offline
```

**Shown as:** Offline 3h.

**Fix:** Check the worker runs and reaches the coordinator; **How to fix** gives the command. After a day, **Remove**.

### MB-MACH-06

```text
gpu-01 runs other library versions than the coordinator: …
```

**Shown as:** Version drift.

**Fix:** [Version drift](#version-drift).

### MB-MACH-07

```text
gpu-01's disk (/data) has only 6.2 GB free
```

**Shown as:** Disk low.

**Fix:** Free space, or change **Free disk below** (20 GB) under **Settings › Compute › Resource alerts**.
**Infrastructure › Storage** shows what uses it.

### MB-SERVE-15

```text
The engine for Qwen3-8B on gpu-01 failed: out of memory
```

**Shown as:** Engine failed.

**Fix:** The sheet shows the reason, the engine's last lines, **View engine log** and **Retry**
([When an engine fails](../reference/how-serving-works.md#when-an-engine-fails)).

### MB-SERVE-16

```text
Support triage v3 is down: no machine is running it
```

**Shown as:** On the pool's row.

**Fix:** No worker of its pool is online: start one, or deploy to another pool.

### MB-SERVE-17

```text
Support triage v3 is waiting for a free port on gpu-01
```

**Shown as:** Warning.

**Fix:** Every port in that worker's `--engine-ports` is in use: undeploy a model there, or restart the worker with a
wider range.

### MB-MACH-11

```text
Pool local-2 shares studio with pool local, …
```

**Shown as:** Shared machine.

**Fix:** [Shared machines](#shared-machines).

## Shared machines

Two online workers in different pools on one machine both count its GPUs and memory, so placement can overcommit it.
Health warns for both pools, and Admins get a notification:

> Pool local-2 shares studio with pool local, which can overcommit it; run one worker per machine

- Machines count as one when they report the same name, system, CPU count, RAM and accelerator. Only workers seen in
  the last 2 minutes count.
- Workers on one NVIDIA machine with different GPUs (`--gpus device=…` or `CUDA_VISIBLE_DEVICES`) share nothing.

To fix it, stop all but one worker, or give each its own GPUs
([One worker per machine](machines.md#one-worker-per-machine)). The warning goes within 2 minutes of the other worker
going offline, or at once when you remove it.

## When the worker stops

A worker's engines and jobs stop with it. A worker that stops cleanly, as on a restart, hands its job back: it is
queued again at once, from its last checkpoint when it has one, and the stop does not count as one of its attempts.
A job whose worker stopped without a word, killed or cut off, runs again when its lease runs out. Downloads run on
the coordinator and are handed back the same way when it restarts, then carry on from the files already fetched.

A coordinator it cannot reach does not stop it: before it joins it says
`Waiting for the coordinator: cannot reach the coordinator at …` once, and after it joined it logs the line under
[Heartbeats and offline](#heartbeats-and-offline). Check `--coordinator` and the [network](machines.md#network).

`minibrain worker` prints why it stopped after `minibrain worker:`:

### MB-MACH-12

```text
this join token was revoked
```

**Fix:** The token was rotated: use the new one.

### MB-MACH-13

```text
invalid worker token; check MINIBRAIN_JOIN_TOKEN: …
```

**Fix:** Copy the token again, or rotate it.

### MB-MACH-14

```text
…; this machine's approval is forgotten: run minibrain worker again to ask for a new one
```

**Fix:** Run it again and approve the new code.

### MB-MACH-15

```text
this join token joins pool gpu-a10 only, not local
```

**Fix:** Add `--pool gpu-a10`.

### MB-MACH-16

```text
the local pool is the coordinator's own machine; name another pool with --pool
```

**Fix:** Name another pool.

### MB-MACH-17

```text
an admin denied this machine
nobody approved this machine within an hour; …
```

**Fix:** Run it again and approve the new code.

### MB-MACH-18

```text
this approval is for gpu-01 only, not gpu-02
```

**Fix:** The machine was renamed: delete `worker/approval.json` in its home folder and ask again.

### MB-MACH-19

```text
5 machines from this network (…) already wait for approval
50 machines already wait for approval
```

**Fix:** Approve or deny the waiting requests.

### MB-MACH-03

```text
This machine's name gpu-01 resolves to 127.0.1.1, …
```

**Fix:** Pass `--advertise` with an address other machines reach.

### MB-MACH-20

```text
another worker named gpu-01 joined pool gpu-a10 at the same moment; …
```

**Fix:** Give machines in a pool different names, and run one worker per machine.

### MB-MACH-21

```text
the coordinator at https://minibrain.example.com answered 404 to POST /internal/worker/register: …
```

**Fix:** `--coordinator` names another server: give the coordinator's address.

### MB-MACH-22

```text
--gpus device=0,1 found 1 of 2 NVIDIA GPUs on this machine (…); …
```

**Fix:** Use the GPU ids `nvidia-smi` lists.

### MB-MACH-23

```text
CUDA_VISIBLE_DEVICES=4,5 already picks this worker's GPUs; …
```

**Fix:** Pick the GPUs one way only.

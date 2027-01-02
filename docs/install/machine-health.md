---
title: Machine health
description: See whether joined machines are online and current, drain and remove them, and fix what Infrastructure reports.
sidebar:
  order: 15
---

**Infrastructure › Machines** lists every machine with its status, and **Home › Health** warns about the ones that
need you. Click a machine for its sheet, which shows its problems with **How to fix**.

:::note[At a glance]
- Find a message under [Troubleshooting](#troubleshooting) or [When the worker stops](#when-the-worker-stops).
- A machine silent for 2 minutes reads Offline.
:::

<img class="docs-shot dark:sl-hidden" data-path="/infrastructure/machines" src="../assets/screenshots/machine-light.webp" alt="The sheet of the machine a100-01, open over Infrastructure: online with a worker, its two A100 GPUs, CPU, RAM, disk and installed engines, the memory of each GPU, and Invoice fields v0 as its one model">
<img class="docs-shot light:sl-hidden" data-path="/infrastructure/machines" src="../assets/screenshots/machine-dark.webp" alt="The sheet of the machine a100-01, open over Infrastructure: online with a worker, its two A100 GPUs, CPU, RAM, disk and installed engines, the memory of each GPU, and Invoice fields v0 as its one model">

## The machine list

- Busy pool machines raise nothing: only the coordinator's own machine raises a
  [resource alert](../build/monitoring.md#resource-alerts).
- A machine that runs only `minibrain gateway` shows under **Gateways** with its `/v1` address: **Healthy** while it
  checks in every 10 seconds, **Config behind** while it serves an older configuration, **Offline** after 90 seconds
  without one.

## Heartbeats and offline

A machine that goes quiet is taken out of use in steps:

| Silent for | Effect |
|---|---|
| 30 seconds | Its engines leave gateway routing; replicas move to other online machines of the pool |
| 60 seconds | A job it runs is queued again, while it has attempts left |
| 2 minutes | Offline: Health warns "gpu-01 is offline" |
| 24 hours | The warning offers Admins **Remove** |
| 7 days | Forgotten, unless it joined by approval: those stay listed until removed |

A drained machine raises no offline warning. A worker that loses the coordinator logs
`cannot reach the coordinator at <address> (<reason>); …` once and keeps retrying. It needs no restart.

## Usage

The sheet's **Usage** section charts the last hour of CPU, GPU and memory use.

- GPU figures come from `nvidia-smi` or `rocm-smi` on the machine's `PATH`.
- A value the machine cannot read shows as "Not reported".

## Version drift

A machine's sheet lists its library versions under **Versions**, beside the coordinator's.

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

Problems show in a machine's Status and sheet, on its pool's row, and under Health. Find a message and its fix by its
ID under [Troubleshooting](../operate/troubleshooting.md).

### MB-MACH-11

```text
Pool local-2 shares studio with pool local, …
```

**Shown as:** Shared machine.

**Fix:** [Shared machines](#shared-machines).

## Shared machines

Two online workers in different pools on one machine both count its GPUs and memory, so placement can overcommit it.
Health warns for both pools, and Admins get a notification.

- Workers on one NVIDIA machine with different GPUs (`--gpus device=…` or `CUDA_VISIBLE_DEVICES`) share nothing.

To fix it, stop all but one worker, or give each its own GPUs
([One worker per machine](machines.md#one-worker-per-machine)).

## When the worker stops

A worker's engines and jobs stop with it. A worker that stops cleanly, as on a restart, hands its job back: it is
queued again at once, from its last checkpoint when it has one, and the stop does not count as one of its attempts.
A job whose worker stopped without a word, killed or cut off, runs again when its lease runs out.

A coordinator it cannot reach does not stop it ([Heartbeats and offline](#heartbeats-and-offline)). Check
`--coordinator` and the [network](machines.md#network).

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

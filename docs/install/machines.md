---
title: Add machines
description: Join other machines to minibrain as workers in a compute pool, so training and deployed models run on their GPUs.
sidebar:
  order: 8
---

Other machines join minibrain as workers in a compute pool. Training, scoring and deployed models then run on their
GPUs (or CPUs) instead of on the coordinator. A worker is the same minibrain package as the coordinator and only needs to reach the coordinator over
HTTP.

## Pools

A pool is a named group of machines. Every machine belongs to exactly one, picked when it joins, because the pool
decides what runs there and who may join:

| The pool sets | Where |
|---|---|
| Where a deployment's replicas run, one per online machine where the model fits | Deploy dialog, **Pool** and **Replicas** |
| Which workers claim a model's training and scoring jobs | Train page, **Pool** |
| Whether it takes any work, serving only or training only | Pool row's **…** menu › **Pool settings** › **Used for** |
| The price of an hour of its GPU time | **Settings › General › Compute prices**, or `compute.prices` in `minibrain.yaml` |
| Whether a catalogue model fits, judged on its best machine | Discover |
| Who may join: one join token per pool | Pool row's **…** menu |

`local` is the coordinator's own machine and takes no other. Pool names are up to 63 lowercase letters, digits, dots, dashes or
underscores. Put machines that should be placed and priced alike in one pool, such as one per GPU type or rack.
Placing models on pools: [Deployments](../guides/deployments.md).

Wherever the UI says where something runs or is stored, such as a deployment, a training run, a job or a base
model's files, it names the pool, with the machine after it when one is known. Hover or click the pool's name for its
card: how many machines are online, each machine's accelerator and memory, its description, what it is used for,
the engines it runs and **Open in Infrastructure**.

<img class="dark:sl-hidden" src="../assets/screenshots/machines-light.webp" alt="Infrastructure › Machines grouped by pool: local, with gpu-01 and its L40S serving Policy answers and Travel desk, and a100, with two machines of two A100 GPUs each, a100-01 serving Invoice fields, with the GPU memory, CPU and RAM each one uses">
<img class="light:sl-hidden" src="../assets/screenshots/machines-dark.webp" alt="Infrastructure › Machines grouped by pool: local, with gpu-01 and its L40S serving Policy answers and Travel desk, and a100, with two machines of two A100 GPUs each, a100-01 serving Invoice fields, with the GPU memory, CPU and RAM each one uses">

## Add a machine

Install minibrain on the machine first, the same release as the coordinator. The [installer](installer.md) takes the version and,
on Linux with an NVIDIA driver, installs the CUDA build of torch:

```sh
curl -LsSf https://getminibrain.com/install.sh | MINIBRAIN_VERSION=<version> sh
```

Then, as an admin:

1. Open **Infrastructure › Machines** and click **Add machine**.
2. Under **Pool**, pick a pool, or **A new pool** and type its name. Click **Continue**.
3. Copy the command under **Run this on the machine**. For a pool without a join token, the dialog makes one and shows
   it this once:

   ```sh
   MINIBRAIN_JOIN_TOKEN=mbj_… minibrain worker --coordinator https://minibrain.corp --pool gpu-a10
   ```

   For a pool that already has a token, the command comes without it and the dialog shows the token's first
   characters: set `MINIBRAIN_JOIN_TOKEN` to the token you kept, or click **Rotate** for a new one.
4. Run the command on the machine. It says what it does as it starts, and the dialog shows "gpu-01 joined pool
   gpu-a10". Click **Done**.

```text
minibrain v0.1.2 · worker · home /home/ml/.minibrain
Connecting to the coordinator at https://minibrain.corp…
Joined pool gpu-a10 as host gpu-01
GPUs 0, 1: 2 x NVIDIA A10G, 22 GB each
Engines: vLLM, Transformers
Ready and waiting for jobs
Serving engines at gpu-01; engine TLS on
```

The GPU line names each GPU the worker uses with its memory: "GPU: Apple GPU (arm64), 48 GB of unified memory" on a
Mac, "No GPU found: jobs run on the CPU, 64 GB RAM" without one. While the coordinator does not answer, the worker says
"Waiting for the coordinator: cannot reach the coordinator at … (…); check that the coordinator is running and that --coordinator is its address" once and
keeps trying; it joins as soon as the coordinator answers. Then it says each job it starts and how it ended ("Job 12 started:
train, model support-triage v3", "Job 12 finished after 14 min 3 s"). When it stops, it prints why: [When the worker
stops](machine-health.md#when-the-worker-stops).

`--coordinator` is the address your browser uses for minibrain. If that is `127.0.0.1`, replace it with an address the machine
reaches. Keep the worker running with systemd, a container restart policy or your scheduler.

## Join by approval

The same command without `MINIBRAIN_JOIN_TOKEN` asks an admin to let the machine in. **Copy join command** in the pool
row's **…** menu copies it. The worker prints a code and waits:

```text
This machine asked the coordinator to join pool gpu-a10. Code K7QM2P: waiting for approval in Infrastructure, Machines (the request lasts an hour).
```

The request appears under **Infrastructure › Machines › Waiting for approval** with the machine's name, hardware, code
and the pool it asked for (Any without `--pool`). Approve it only if it shows the same code: click **Approve**, pick
the pool and click **Approve**, or click **Deny**. An open **Add machine** dialog offers **Approve into gpu-a10** too.

The worker prints "Approved: this machine joins pool gpu-a10." and keeps its credential in `worker/approval.json`
under `MINIBRAIN_HOME`. Later starts with the same `--coordinator` reuse it and ignore `--pool`: the pool is the
one the admin picked.

Each approval is a **Machine approved** event in the audit log, and the machine's sheet shows it under **Connection ›
Joined**: who approved it and when ([Machine health](machine-health.md)).

## Join tokens

Each pool has one join token. **Make join token** or **Rotate join token** in the pool row's **…** menu makes a new one
and shows it once, with the command to run.

Rotating replaces the token at once: workers that joined with the old one stop with `this join token was revoked`, and
their engines are cut off. Machines that joined by approval stay. Restart each token-joined machine with the new
command.

## What runs on the machine

`minibrain worker` is the only process to start. It:

- registers the machine's hardware: GPUs, memory, CPU, RAM, installed engines and library versions;
- checks in every 10 seconds with the machine's state, the engines it runs and, when it is free, a request for a job;
- runs the training, scoring and export jobs it is given, and pulls what each needs from the coordinator, or from the
  bucket when Storage is S3, while it keeps checking in;
- starts or stops one engine per model the answer names, each on a port from `--engine-ports` and reaching the
  coordinator only through the worker;
- keeps working copies in `worker/` and `engines/` under `MINIBRAIN_HOME` (`~/.minibrain`), pruned as the coordinator drops
  models.

Downloads, imports, SQL and calls to reference models run on the coordinator itself; workers take GPU jobs only.

<img class="dark:sl-hidden" src="../assets/screenshots/machine-light.webp" alt="The sheet of the machine a100-01: online with a worker and an engine, its two A100 GPUs, CPU, RAM, disk and installed engines, the GPU memory in use, the SGLang engine serving Invoice fields, and its live CPU and GPU">
<img class="light:sl-hidden" src="../assets/screenshots/machine-dark.webp" alt="The sheet of the machine a100-01: online with a worker and an engine, its two A100 GPUs, CPU, RAM, disk and installed engines, the GPU memory in use, the SGLang engine serving Invoice fields, and its live CPU and GPU">

| Option | Does |
|---|---|
| `--coordinator URL` | The coordinator's address (`--api-url` also works); default `http://127.0.0.1:8000` |
| `--pool NAME` | The pool to join; required with a join token |
| `--advertise ADDRESS` | The address gateways reach this machine's engines at; default the machine's name, or the address it reaches the coordinator from when the name resolves to loopback |
| `--engine-bind ADDRESS` | The interface engines listen on; default the `--advertise` address |
| `--zone ZONE` | The zone this machine is in, such as `eu-west-1a` ([Zones](#zones)) |
| `--engine-ports FIRST-LAST` | The ports engines listen on, one per engine; default `8300-8399` |
| `--no-serve` | Run jobs only; the coordinator never places an engine on this machine |
| `--gpus device=IDS` | Use only these NVIDIA GPUs, such as `device=0,1`; the same as `CUDA_VISIBLE_DEVICES=0,1` |

All options: [CLI](../reference/cli.md#minibrain-worker).

## One worker per machine

Run one worker on each machine. Each worker reports the whole machine to its pool, so two workers on one machine,
such as pools `local` and `local-2` on one Mac, both count its GPU and memory as their own, and placement can put more
on it than it holds. When two pools report the same machine (same name, system, CPUs, RAM and accelerator), the worker
that joins second prints a warning, and Health and the machine's Status show **Shared machine** until one stops:

```text
Warning: Pool local-2 shares studio with pool local: each counts the machine's whole GPU and memory, so placement can overcommit it; run one worker per machine
```

To split a machine with several NVIDIA GPUs between pools, give each worker its own GPUs; workers whose GPUs do not
overlap share nothing:

```sh
MINIBRAIN_JOIN_TOKEN=mbj_… minibrain worker --coordinator https://minibrain.corp --pool train --gpus device=0,1
MINIBRAIN_JOIN_TOKEN=mbj_… minibrain worker --coordinator https://minibrain.corp --pool serve --gpus device=2,3
```

`CUDA_VISIBLE_DEVICES` per worker does the same; give one or the other, not both. The machine's sheet lists the GPUs
each worker sees under **Hardware** › **Visible GPUs**. CPU and RAM stay shared, and a Mac's one GPU cannot be split:
there, run one worker.

## Run the worker in Docker

On a Linux host with NVIDIA GPUs and the NVIDIA Container Toolkit, run the worker from the same image tag as the coordinator:

```sh
docker run -d --name minibrain-worker --restart unless-stopped --no-healthcheck \
  --gpus all --shm-size 8g --network host \
  -e MINIBRAIN_JOIN_TOKEN=mbj_… -v minibrain-worker:/data \
  ghcr.io/getminibrain/minibrain:<version>-cuda worker --coordinator https://minibrain.corp --pool gpu-a10
```

- `--network host` lets gateways reach the engines the worker starts on ports 8300 to 8399, and gives the worker the host's
  name.
- `--no-healthcheck` turns off the image's check of `/healthz` on port 8000, which only the coordinator serves.
- Without the token, the approval code is in `docker logs minibrain-worker`. The volume keeps the approval and the
  working copies.
- The image pins its libraries, so the coordinator's tag gives the coordinator's versions. This setup is not verified yet on an NVIDIA GPU.

## Network

Every machine's worker must reach the coordinator. Nothing connects to a worker; gateways connect to the engines it starts.

| From | To | Port |
|---|---|---|
| Workers | The coordinator | 8000, or 443 through a TLS proxy |
| Workers, engines | The bucket endpoint, when Storage is S3 | 443 |
| Gateways (`minibrain serve` or `minibrain gateway`) | Engines on other machines, over TLS | 8300 to 8399 on the `--advertise` address, one port per engine (`--engine-ports`) |

- `minibrain serve` listens on `127.0.0.1` by default. Start it with `--host 0.0.0.0`, publish the Docker port on an
  address other machines reach, or put a proxy in front.
- The coordinator serves plain HTTP, and this channel carries tokens, data and adapters. Put a TLS reverse proxy in front of the coordinator
  and give workers its `https://` address.
- Engines answer gateways over TLS with a certificate the coordinator issues for the `--advertise` address when each engine
  starts, so there is nothing to set up. Gateways check it before they send a prompt, and removing the machine revokes
  it. Advertise the name or address gateways connect to: a certificate for `gpu-01` does not cover `10.0.0.5`. Details
  and the setting that turns it off: [Engine TLS](../security/network.md#engine-tls).
- Machines need no internet access. Trust zones and ports: [Network and ports](../security/network.md).

## Zones

In a cloud region with several availability zones, start each worker and each gateway with the zone it runs in,
such as `minibrain worker --pool gpu --zone eu-west-1a` and `minibrain gateway --zone eu-west-1a`:

- A model's replicas go to as many zones as the pool has machines in, so losing one zone leaves it running.
- Each gateway sends calls to ready engines in its own zone first, and to other zones only when its own has none.
- Machines and gateways without `--zone` count as one zone. On Kubernetes, give each zone its own pool entry with a
  node selector for that zone and `--zone` in its `extraArgs`.

One install serves one region: the coordinator and its database are in one place. For several regions, run one install
per region.

Status, drain and remove, and troubleshooting: [Machine health](machine-health.md).

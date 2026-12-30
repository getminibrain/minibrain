---
title: Add machines
description: Join other machines to minibrain as workers in a compute pool, so training and deployed models run on their GPUs.
sidebar:
  order: 14
---

A worker is a machine that runs training, scoring and deployed models for the coordinator, in a compute pool. It runs
the same minibrain package and needs only to reach the coordinator over HTTP.

:::note[At a glance]
- Click **Infrastructure › Machines › Add machine** and run the command it shows on the machine.
- Run one worker per machine. Machines need no internet access.
:::

<img class="docs-shot dark:sl-hidden" data-path="/infrastructure/machines" src="../assets/screenshots/machines-light.webp" alt="Infrastructure › Machines grouped by pool: local, with gpu-01 and its two L40S GPUs running 2 models, and a100, with two machines of two A100 GPUs each, a100-01 running Invoice fields, with the GPU memory, CPU and RAM each one uses">
<img class="docs-shot light:sl-hidden" data-path="/infrastructure/machines" src="../assets/screenshots/machines-dark.webp" alt="Infrastructure › Machines grouped by pool: local, with gpu-01 and its two L40S GPUs running 2 models, and a100, with two machines of two A100 GPUs each, a100-01 running Invoice fields, with the GPU memory, CPU and RAM each one uses">

## Add a machine

Needs: the Admin role, and the coordinator's release installed on the machine.

Install the release on the machine first. The installer takes the version and, on Linux with an NVIDIA driver,
installs the CUDA build of PyTorch:

```sh
curl -LsSf https://getminibrain.com/install.sh | MINIBRAIN_VERSION=0.2.3 sh
```

Then join it:

<img class="docs-shot dark:sl-hidden" data-path="/infrastructure/machines" src="../assets/screenshots/add-machine-light.webp" alt="The Add machine dialog for pool a100, with the minibrain worker command to run on the new machine">
<img class="docs-shot light:sl-hidden" data-path="/infrastructure/machines" src="../assets/screenshots/add-machine-dark.webp" alt="The Add machine dialog for pool a100, with the minibrain worker command to run on the new machine">

1. Open **Infrastructure › Machines** and click **Add machine**.
2. Under **Pool**, pick a pool, or **A new pool** and type its name. Click **Continue**.
3. Copy the command under **Run this on the machine**. For a pool without a join token, the dialog makes one and shows
   it this once:

   ```sh
   MINIBRAIN_JOIN_TOKEN=mbj_… minibrain worker --coordinator https://minibrain.example.com --pool gpu-a10
   ```

   For a pool that has a token, the command comes without it: set `MINIBRAIN_JOIN_TOKEN` to the token you kept, or
   click **Rotate** for a new one.
4. Run the command on the machine.

The dialog shows "gpu-01 joined pool gpu-a10"; click **Done**. The worker prints:

```text
minibrain v0.2.3 · worker · home /home/ml/.minibrain
Connecting to the coordinator at https://minibrain.example.com…
Joined pool gpu-a10 as host gpu-01
GPUs 0, 1: 2 x NVIDIA A10G, 22 GB each
Engines: vLLM, Transformers
Ready and waiting for jobs
Serving engines at gpu-01; engine TLS on
```

- `--coordinator` is the address your browser uses for minibrain; replace `127.0.0.1` with an address the machine
  reaches.
- A coordinator that does not answer yet gets "Waiting for the coordinator: …" once; the worker joins as soon as it
  answers.
- The worker then prints each job it starts and how it ended: "Job 12 started: train, model support-triage v3", "Job
  12 finished after 14 min 3 s".
- Keep it running with systemd, a container restart policy or your scheduler. Why it stops:
  [When the worker stops](machine-health.md#when-the-worker-stops).

## Join by approval

The same command without `MINIBRAIN_JOIN_TOKEN` asks an Admin to let the machine in. **Copy join command**, in the
pool row's **…** menu, copies it. The worker prints a code and waits:

```text
This machine asked the coordinator to join pool gpu-a10. Code K7QM2P: waiting for approval in Infrastructure, Machines (the request lasts an hour).
```

1. Open **Infrastructure › Machines › Waiting for approval**. The request shows the machine's name, hardware, code
   and the pool it asked for.
2. If the code matches, click **Approve**, pick the pool and click **Approve**. Otherwise click **Deny**.

The worker prints "Approved: this machine joins pool gpu-a10." and keeps its credential in `worker/approval.json` in
its home folder. Later starts with the same `--coordinator` reuse it and ignore `--pool`. Each approval is a **Machine
approved** event in the audit log, and the machine's sheet shows who approved it under **Joined**.

## Join tokens

Each pool has one join token. **Make join token** or **Rotate join token**, in the pool row's **…** menu, makes a new
one and shows it once, with the command to run.

:::caution
Rotating replaces the token at once: workers that joined with the old one stop with `this join token was revoked`, and
their engines are cut off. Machines that joined by approval stay. Restart each token-joined machine with the new
command.
:::

## Pools

A pool is a named group of machines; each machine is in exactly one. `local` is the coordinator's own machine and
takes no other. Pool names are up to 63 lowercase letters, digits, dots, dashes or underscores. Put machines that are
placed and priced alike in one pool, such as one per GPU type or rack.

| The pool decides | Set in |
|---|---|
| Where a deployment's replicas run: one per GPU or group of GPUs on NVIDIA machines, else one per machine where it fits | The Deploy dialog ([Deployments](../build/deployments.md)) |
| Which workers run a model's training and scoring | The Train page, **Pool** |
| Any work, serving only or training only | The pool row's **…** menu › **Pool settings › Used for** |
| The price of an hour of its GPU time | **Settings › Compute › Compute prices**, or `compute.prices` in `minibrain.yaml` |
| Who may join | The pool's join token, or an Admin's approval |

Wherever the UI says where something runs or is stored, it names the pool, with the machine after it when one is
known. Hover the pool's name for its machines, what they hold and **Open in Infrastructure**.

## What runs on the machine

`minibrain worker` is the only process to start. It:

- registers the machine's GPUs, memory, CPU, RAM, engines and library versions;
- checks in every 10 seconds with the machine's state and, when it is free, asks for a job;
- runs the training, scoring and export jobs it is given, fetching what each needs from the coordinator, or from the
  bucket when artifacts live in one;
- starts the engines the coordinator places on it, each on a port from `--engine-ports` and on the GPUs the
  coordinator gave it: one copy per GPU, or per group of GPUs for a model larger than one
  ([Engines and jobs on one machine](gpus.md#engines-and-jobs-on-one-machine)). The machine's sheet lists each copy,
  with the GPUs it holds after its engine name, such as "SGLang · split over GPUs 0, 1";
- keeps working copies under `worker/` and `engines/` in its home folder, pruned as the coordinator drops models.

Downloads, imports, SQL and calls to reference models run on the coordinator; workers take GPU jobs only.

<img class="docs-shot dark:sl-hidden" data-path="/infrastructure/machines" src="../assets/screenshots/machine-light.webp" alt="The sheet of the machine a100-01, open over Infrastructure: online with a worker, its two A100 GPUs, CPU, RAM, disk and installed engines, the memory of each GPU, and Invoice fields v0 as its one model">
<img class="docs-shot light:sl-hidden" data-path="/infrastructure/machines" src="../assets/screenshots/machine-dark.webp" alt="The sheet of the machine a100-01, open over Infrastructure: online with a worker, its two A100 GPUs, CPU, RAM, disk and installed engines, the memory of each GPU, and Invoice fields v0 as its one model">

| Option | Default | Does |
|---|---|---|
| `--coordinator URL` | `http://127.0.0.1:8000` | The coordinator's address; `--api-url` also works |
| `--pool NAME` | none | The pool to join; required with a join token |
| `--advertise ADDRESS` | The machine's name, or the address that reaches the coordinator when the name resolves to loopback | Where gateways reach this machine's engines |
| `--engine-bind ADDRESS` | The `--advertise` address | The interface engines listen on |
| `--engine-ports FIRST-LAST` | `8300-8399` | Engine ports, one per engine |
| `--zone ZONE` | none | The machine's zone, such as `eu-west-1a` ([Zones](#zones)) |
| `--no-serve` | off | Jobs only: no engine is placed here |
| `--gpus device=IDS` | all | Only these NVIDIA GPUs, such as `device=0,1` |

All options: [CLI](../reference/cli.md#minibrain-worker).

## One worker per machine

Each worker reports the whole machine to its pool. Two workers on one machine both count its GPUs and memory, and
placement can put more on it than it holds. The second to join prints a warning, and the machine shows **Shared
machine** ([Shared machines](machine-health.md#shared-machines)):

```text
Warning: Pool local-2 shares studio with pool local, which can overcommit it; run one worker per machine
```

To split a machine with several NVIDIA GPUs between pools, give each worker its own GPUs:

```sh
MINIBRAIN_JOIN_TOKEN=mbj_… minibrain worker --coordinator https://minibrain.example.com --pool train --gpus device=0,1
MINIBRAIN_JOIN_TOKEN=mbj_… minibrain worker --coordinator https://minibrain.example.com --pool serve --gpus device=2,3
```

`CUDA_VISIBLE_DEVICES` does the same; use one or the other. The machine's sheet lists each worker's GPUs under
**Visible GPUs**. CPU and RAM stay shared, and a Mac's one GPU cannot be split.

## Run the worker in Docker

On a Linux host with NVIDIA GPUs and the NVIDIA Container Toolkit, from the coordinator's image tag:

```sh
docker run -d --name minibrain-worker --restart unless-stopped --no-healthcheck \
  --gpus all --shm-size 8g --network host \
  -e MINIBRAIN_JOIN_TOKEN=mbj_… -v minibrain-worker:/data \
  ghcr.io/getminibrain/minibrain:0.2.3-cuda worker --coordinator https://minibrain.example.com --pool gpu-a10
```

- `--network host` lets gateways reach the engines on ports 8300 to 8399, and gives the worker the host's name.
- `--no-healthcheck` turns off the image's check of port 8000, which only the coordinator serves.
- Without the token, the approval code is in `docker logs minibrain-worker`. The volume keeps the approval and the
  working copies.

## Network

Each worker connects to the coordinator; nothing connects to a worker. Gateways connect to the engines it starts.

| From | To | Port |
|---|---|---|
| Workers | The coordinator | 8000, or 443 through a TLS proxy |
| Workers, engines | The bucket, when artifacts live in one | 443 |
| Gateways | Engines on other machines, over TLS | 8300 to 8399 on the `--advertise` address |

- `minibrain serve` listens on `127.0.0.1`. Start it with `--host 0.0.0.0`, or put a proxy in front.
- The coordinator serves plain HTTP, and this channel carries tokens, data and adapters: put a TLS proxy in front and
  give workers its `https://` address.
- Engines answer gateways over TLS with a certificate the coordinator issues for the `--advertise` address, so
  advertise the name or address gateways connect to: a certificate for `gpu-01` does not cover `10.0.0.5`
  ([Engine TLS](../operate/network.md#engine-tls)).
- Machines need no internet access ([Network and ports](../operate/network.md)).

## Zones

In a region with several availability zones, start each worker and each gateway with its zone:

```sh
minibrain worker --coordinator https://minibrain.example.com --pool gpu --zone eu-west-1a
minibrain gateway --coordinator-url https://minibrain.example.com --zone eu-west-1a
```

- A model's replicas spread over as many zones as its pool has machines in, so losing one zone leaves it running.
- Each gateway calls ready engines in its own zone first.
- Machines and gateways without `--zone` count as one zone.

Several regions: [Zones and regions](production.md#zones-and-regions). Status, drain and remove:
[Machine health](machine-health.md).

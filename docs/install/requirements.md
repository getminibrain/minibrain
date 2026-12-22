---
title: Requirements
description: "What a machine needs before you install minibrain: system, Python, GPU, memory, disk and network access."
sidebar:
  order: 1
---

Most people need one answer: will minibrain run on this machine, and how big a model can it use? Start with the
machine you have; the reference tables below cover the rest. Once minibrain is installed, `minibrain check` answers for
this machine:

```sh
minibrain check
```

```text
System    Darwin arm64, Python 3.12.12
Device    mps: Apple GPU (arm64)
          11.8 GB unified memory usable by the GPU
PyTorch   2.15.0 (MPS)
Disk      120.6 GB free at /Users/me/.minibrain
Access    Hugging Face answers
          PyPI answers
Serving   up to 1.7B on this machine (11.8 GB usable, 16-bit weights load in 32-bit here)
Training  see Discover for each model

Ready
```

What each line means: [minibrain check](../reference/cli.md#minibrain-check).

## Will it run here?

<div class="docs-cards docs-fit not-content">
<div class="docs-card" data-icon="brand-apple"><strong>Apple silicon Mac</strong><b class="docs-fit-size">Up to 8B</b><span>16 GB serves up to 1.7B, 32 GB up to 4B, 64 GB up to 8B. For the Quickstart, trying minibrain and building with smaller models.</span></div>
<div class="docs-card" data-icon="device-desktop"><strong>24 GB NVIDIA GPU</strong><b class="docs-fit-size">Up to 8B</b><span>Such as an L4, A10G or RTX 4090. Trains and serves one model at a time; the usual first GPU machine.</span></div>
<div class="docs-card" data-icon="server"><strong>80 GB NVIDIA GPU</strong><b class="docs-fit-size">Up to 32B</b><span>32B in FP8, 14B in 16-bit, on one H100 or A100 80 GB. Production: several models, on one or several machines.</span></div>
<div class="docs-card" data-icon="arrows-split"><strong>Several NVIDIA GPUs</strong><b class="docs-fit-size">70B and larger</b><span>A model larger than one GPU splits across 2, 4, 8 or 16 GPUs of one machine with SGLang or vLLM: a 70B model in 16-bit takes four 80 GB GPUs.</span></div>
</div>

- A machine without a GPU runs minibrain and serves the smallest models, such as 0.6B, slowly; training on it is for
  trying only.
- Training needs more memory than serving, and how much depends on the method. **Discover** shows the memory to run
  and to train each model, and the pools it fits, before anything downloads ([Base
  models](../build/models.md#browse-the-catalogue)).
- A GGUF mixture of experts runs on one GPU with the experts that do not fit there in RAM, so a 16 to 24 GB GPU and
  enough RAM serve models such as Qwen3.6 35B A3B ([Experts in RAM](../build/deployments.md#experts-in-ram)).
- Training a model larger than one GPU on several GPUs of one machine is in beta ([Several
  GPUs](../build/training-recipes.md#several-gpus)).
- AMD and Intel GPUs work with their own PyTorch builds and count memory the same way as NVIDIA ([GPUs](#gpus)).

## How much memory a model needs

To serve a model, minibrain counts its weights × 1.2, plus 0.5 GB. Weights take 2 bytes for each parameter in 16-bit.
On Apple silicon, and on a CPU without bf16 support, 16-bit weights load in 32-bit, so they count twice. A CPU with
bf16 (x86 with AVX512-BF16 or AMX, such as Intel Xeon from Sapphire Rapids or AMD EPYC from Zen 4, or Arm with BF16,
such as AWS Graviton 3) loads them in bf16 and counts as a GPU does; `minibrain check` says which.

| Model size | NVIDIA, AMD or Intel GPU, or a CPU with bf16 | Apple silicon or another CPU |
|---|---|---|
| 0.6B | About 2 GB | About 3.5 GB |
| 1.7B | About 4.5 GB | About 9 GB |
| 4B | About 10 GB | About 20 GB |
| 8B | About 20 GB | About 39 GB |
| 14B | About 34 GB | About 68 GB |
| 32B | About 77 GB, or 39 GB in FP8 | Too large |

- One GPU counts 90% of its memory as usable. Each engine and job takes whole GPUs unless GPU sharing is on, and an
  Always on model always does ([GPU classes](../build/gpu-classes.md)). A model larger than one GPU splits across 2,
  4, 8 or 16 NVIDIA GPUs of one machine, each holding its share plus 0.5 GB
  ([Models larger than one GPU](gpus.md#models-larger-than-one-gpu)).
- A Mac's GPU can use about two thirds to three quarters of its memory, the share macOS allows. Each engine, and
  each scoring, judging, general ability, export or training job, counts its model against that share, so they never
  load more than fits ([Apple silicon](gpus.md#apple-silicon)).
- On a machine with no GPU, the model shares RAM with minibrain itself and the system: allow about 2 GB more than
  the table. The demo's Qwen3 0.6B wants a machine with 8 GB of RAM.
- On a machine with no GPU, minibrain keeps 15% of RAM free. Each engine, and each scoring, judging, general ability,
  export or training job, counts its model's RAM against the rest (the table, plus 0.5 GB for its process), so they
  never load more than fits ([RAM on a machine with no GPU](gpus.md#ram-on-a-machine-with-no-gpu)).
- A model shows as fitting when it needs under 80% of that memory, which leaves room for long requests; up to 100%, it
  runs with less room.
- Training plans stay under 85% of the memory of the largest GPU, the unified memory, or RAM on a CPU ([Memory
  planning](../build/training-recipes.md#memory-planning)). The Deploy dialog shows each pool's fit, such as "Runs ·
  2.2 of 24 GB".

## Choose how to install

minibrain is one Python package for Python 3.12 or 3.13, with the UI built in. Each way runs the whole platform on one
machine at `http://127.0.0.1:8000`; the [Quickstart](../get-started/quickstart.md) uses the installer.

<div class="docs-cards docs-cards-3 not-content">
<a class="docs-card" data-icon="terminal-2" href="installer.md"><strong>Installer</strong><span>Linux (x86_64, arm64) and macOS on Apple silicon.</span></a>
<a class="docs-card" data-icon="brand-python" href="python.md"><strong>Python and uv</strong><span>Running from PyPI with uv, or pip in a virtual environment you manage.</span></a>
<a class="docs-card" data-icon="brand-docker" href="docker.md"><strong>Docker</strong><span>Containers, Docker Desktop included.</span></a>
<a class="docs-card" data-icon="stack-2" href="compose.md"><strong>Docker Compose</strong><span>One host, with Postgres, or the coordinator, gateway and worker as separate services.</span></a>
<a class="docs-card" data-icon="steering-wheel" href="kubernetes.md"><strong>Kubernetes</strong><span>A cluster, with the Helm chart.</span></a>
<a class="docs-card" data-icon="topology-star-3" href="production.md"><strong>Deploy in production</strong><span>Several machines, with Postgres, a bucket and GPU workers.</span></a>
</div>

## Operating system

| System | Native install | Docker |
|---|---|---|
| <span class="docs-mark" data-mark="linux" aria-hidden="true"></span>Linux, x86_64 or arm64, with glibc | Yes | Yes; GPUs through the CUDA image |
| <span class="docs-mark" data-mark="apple" aria-hidden="true"></span>macOS on Apple silicon | Yes | CPU only: Docker on macOS has no GPU access |
| <span class="docs-mark" data-mark="apple" aria-hidden="true"></span>macOS on Intel | No: PyTorch has no builds for it | The CPU image |
| <span class="docs-mark" data-mark="alpine" aria-hidden="true"></span>Alpine and other musl distributions | No: PyTorch has no builds for them | Yes |
| <span class="docs-mark" data-mark="windows" aria-hidden="true"></span>Windows | With pip, CPU only | Docker Desktop, or the installer in WSL |

- A native install needs Python 3.12 or 3.13, with uv or pip. The installer installs uv when it is missing. The UI
  is inside the package, so it needs no Node.
- Docker needs none of these: the image carries Python and every library, for linux/amd64 and linux/arm64.

## GPUs

minibrain trains and serves with PyTorch, on the best device it finds: an NVIDIA, AMD or Intel GPU, the Apple GPU, then
the CPU.

| Hardware | PyTorch build | Suits |
|---|---|---|
| <span class="docs-mark" data-mark="nvidia" aria-hidden="true"></span>NVIDIA GPU | CUDA 13.2, the build a plain install gets on Linux | Production |
| <span class="docs-mark" data-mark="amd" aria-hidden="true"></span>AMD GPU | ROCm | Training and serving |
| <span class="docs-mark" data-mark="intel" aria-hidden="true"></span>Intel GPU | XPU | Training and serving |
| <span class="docs-mark" data-mark="apple" aria-hidden="true"></span>Apple silicon | Metal (MPS), the build a native install gets on macOS | Development and smaller models |
| <span class="docs-mark" data-mark="cpu" aria-hidden="true"></span>No GPU | CPU | The smallest models |

- In Docker, NVIDIA GPUs need a Linux host with a driver that supports CUDA 13.2 (`nvidia-smi` shows CUDA Version
  13.2 or higher) and the NVIDIA Container Toolkit.
- Engines serve with `transformers` unless you add SGLang, vLLM, MLX or llama.cpp.

Builds, devices and engines: [GPUs](gpus.md).

## Disk

Everything goes into one home folder: `~/.minibrain`, the folder `MINIBRAIN_HOME` names, or the `minibrain-data` volume
in Docker ([Where data lives](data-folder.md)).

| What | Size |
|---|---|
| PyTorch, CUDA build on Linux | About 3 GB to download |
| The CPU image | About 1.7 GB |
| The CUDA image | About 7 GB |
| A base model | Its download size, shown in **Discover**, plus 1 GB free on the disk that holds models |

- Datasets, adapters, job logs and checkpoints add to the home folder as you work. **Infrastructure › Storage**
  shows what uses the space.
- Workers keep working copies of the models they train and serve in their own home folder.
- With artifacts in an S3-compatible bucket, base models and artifacts live in the bucket.
- Health warns when a disk minibrain uses has less free than **Free disk below**, 20 GB by default, under
  **Settings › Compute › Resource alerts**. With large models, set it above the size of the largest one.

## Network access

To install:

| Install | Reaches |
|---|---|
| Installer | getminibrain.com and GitHub for the script and the release, astral.sh when it installs uv, PyPI and the PyTorch index |
| uv or pip | PyPI, and `download.pytorch.org` for another PyTorch build |
| Docker | `ghcr.io` |

- While it runs, minibrain reaches Hugging Face for base models when you add them, and the buckets and databases you
  add as sources. These calls follow the Network policy under **Settings › Network**. Every outbound call:
  [What leaves your network](../operate/network.md#what-leaves-your-network).
- Workers and gateways reach the coordinator, the coordinator reaches the gateways, and gateways reach the engines.
  Machines that join need no internet access ([Network](machines.md#network)).
- Sign-in needs HTTPS anywhere but `localhost`: put a TLS proxy in front of the coordinator before others use it
  ([TLS](../operate/network.md#tls)).
- Without internet access, `MINIBRAIN_OFFLINE=1` turns off every outbound call, and you carry minibrain, model weights
  and the DuckDB extensions in on disk ([Air-gapped installs](air-gapped.md)).

One machine runs everything. Production adds Postgres, a bucket, a TLS proxy and separate machines for gateways and
GPUs: [Deploy in production](production.md).

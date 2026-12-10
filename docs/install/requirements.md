---
title: Requirements
description: "What a machine needs before you install minibrain: system, Python, GPU, memory, disk and network access."
sidebar:
  order: 1
---

This page lists what a machine needs before you install minibrain, and the ways to install it. A laptop runs it for
trying; production runs on Linux machines with NVIDIA GPUs.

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
| <span class="docs-mark" data-mark="windows" aria-hidden="true"></span>Windows | With pip, not tested yet, CPU only | Docker Desktop, or the installer in WSL |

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

## Memory

A model loads into GPU memory on NVIDIA, AMD and Intel GPUs, into unified memory on Apple silicon, and into RAM
without a GPU.

| For | minibrain counts |
|---|---|
| Serving a model | Its weights × 1.2, plus 0.5 GB. On Apple silicon and a CPU, 16-bit weights load in 32-bit, so they count twice |
| Training a model | A plan that stays under 85% of the memory of the largest GPU, the unified memory, or RAM on a CPU |
| One NVIDIA GPU | 90% of its memory as usable; each engine and job takes a whole GPU unless GPU sharing is on |

**Discover** shows the memory to run and to train each model, and the pools it fits, before anything downloads
([Base models](../build/models.md#browse-the-catalogue)). The Deploy dialog shows each pool's fit, such as
"Runs · 2.2 of 24 GB". Plans: [Memory planning](../build/training-recipes.md#memory-planning).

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

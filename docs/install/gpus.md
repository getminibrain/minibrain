---
title: GPUs
description: Install the PyTorch build for your GPU, and see how minibrain picks a device and shares GPUs between engines and jobs.
sidebar:
  order: 13
---

minibrain trains and serves with PyTorch, so the PyTorch build you install decides which GPU it uses. Production runs
on Linux with NVIDIA GPUs; AMD and Intel GPUs use their own builds, Apple silicon suits development, and a CPU runs the
smallest models.

## What a plain install gets

uv and pip take PyTorch from PyPI:

| Platform | PyTorch from PyPI |
|---|---|
| Linux, x86_64 and aarch64 | The CUDA 13.2 build, about 3 GB. It runs on a CPU when there is no GPU |
| macOS, Apple silicon | The Metal (MPS) build |
| Windows | CPU only |

The [installer](installer.md) sets `UV_TORCH_BACKEND=auto` on Linux, which picks the build from the installed driver.

## Choose another build

Set `UV_TORCH_BACKEND`, or pass `--torch-backend`, to `uvx`, `uv tool install` or `uv pip install`:

```sh
UV_TORCH_BACKEND=auto uv tool install --python 3.12 minibrain
uvx --python 3.12 --torch-backend cpu minibrain serve
```

| Hardware | `UV_TORCH_BACKEND` |
|---|---|
| NVIDIA, picked from the installed driver | `auto` |
| NVIDIA, CUDA 13.2 | `cu132` |
| AMD (ROCm) | `rocm7.2` |
| Intel GPU | `xpu` |
| No GPU, small download | `cpu` |
| Apple silicon | unset |

- `auto` reads the installed GPU driver. On a machine without the GPU, such as a build host, set
  `UV_CUDA_DRIVER_VERSION` (NVIDIA) or `UV_AMD_GPU_ARCHITECTURE` (AMD); otherwise it falls back to the CPU build.
- Each backend has its own PyTorch versions, so ROCm may get an older one than CUDA. uv marks `--torch-backend` as
  experimental.

With pip, install PyTorch from its index first:

```sh
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install minibrain
```

QLoRA, which trains on a 4-bit copy of the base, and 8-bit optimisers need the `qlora` extra, on NVIDIA, AMD and
Intel GPUs ([Add extras](python.md#add-extras)). The Docker images include it.

## How minibrain picks a device

Training and serving use the first device PyTorch has: CUDA (NVIDIA, or AMD through ROCm), Intel XPU, the Apple GPU
(MPS), then the CPU.

| Device | Trains in |
|---|---|
| CUDA, XPU | bf16 where the GPU supports it, fp16 otherwise |
| Apple GPU, CPU | fp32 |

`MINIBRAIN_TRAIN_DEVICE` forces the training device: `cuda`, `xpu`, `mps` or `cpu`, with no fallback.

## Engines and jobs on one machine

On a machine with NVIDIA GPUs, the coordinator gives each engine and each training, scoring, judging or export job its
own GPUs, and the worker starts it on exactly those, so two never load onto the same memory:

- Each takes the first idle GPU its model fits on, counting 90% of each GPU's memory as usable.
- A model larger than one GPU takes the fewest idle GPUs that hold it together, 2, 4 or 8 of them on one machine:
  SGLang and vLLM split an engine with tensor parallelism, and a training run shards its weights across them, in beta
  ([Models larger than one GPU](#models-larger-than-one-gpu)).
- With too few idle GPUs, a job stays queued and an engine waits. Each says how many GPUs it needs, which GPU holds
  what, and starts when they free.
- Engines of live models come first. An engine loaded only to try a model, in the Playground or as a version that is
  not live, stops when a live model on the machine waits for a GPU
  ([Try a base model](../build/playground.md#try-a-base-model)).
- minibrain sets `CUDA_VISIBLE_DEVICES` for each engine and job, so each sees only its own GPUs. A worker that is
  itself started with `CUDA_VISIBLE_DEVICES` or `--gpus device=0,1` hands out only those GPUs
  ([One worker per machine](machines.md#one-worker-per-machine)).
- Every coordinator reads and writes the GPUs it gave out in the database, so coordinators sharing one Postgres never
  give the same GPU twice ([More than one coordinator](production.md#more-than-one-coordinator)).

A deployed model's replicas are placed per GPU, or per group of GPUs when it needs several, so a machine with 8 GPUs
runs up to 8 copies of a busy model ([Replicas](../build/deployments.md#replicas)). Apple silicon, CPUs, and AMD and
Intel GPUs run one copy per machine and do not split engines and jobs this way.

### Models larger than one GPU

A model whose weights × 1.2 + 0.5 GB do not fit 90% of the machine's largest GPU splits across 2, 4 or 8 GPUs of one
machine: each GPU then holds about its share of the weights plus 0.5 GB. Discover, **Add model** and **Deploy** say how
many GPUs it takes and why.

- Serving the split model needs SGLang or vLLM on the machine ([SGLang and vLLM](#sglang-and-vllm)): minibrain starts
  SGLang with `--tp-size N` and vLLM with `--tensor-parallel-size N`. A machine with only `transformers` serves a model
  only if it fits one GPU.
- Scoring, judging and export jobs on a model larger than one GPU spread its layers over the GPUs they are given.
- Training takes several GPUs only when no plan fits one: the memory planner then shards it with FSDP. This is in
  beta: on real GPUs a sharded run used more memory than its plan ([Several
  GPUs](../build/training-recipes.md#several-gpus)).
- A model too large for every machine of its pool, even across all of a machine's GPUs, is refused with what it needs.
  Across several machines is not supported yet.
- A GGUF mixture of experts takes one GPU and keeps the experts that do not fit there in RAM
  ([Experts in RAM](../build/deployments.md#experts-in-ram)).

### RAM on a machine with no GPU

On a machine with no GPU, models load into RAM, so minibrain budgets RAM instead: 85% of it, keeping 15% for the
system and minibrain itself. A Mac budgets its unified memory the same way ([Apple silicon](#apple-silicon)).

- Each engine, and each scoring, judging, general ability, export or training job, counts its model's RAM: the
  weights at the precision they load in (bf16 on a CPU that supports it, 32-bit otherwise) × 1.2, plus 1 GB. Training
  counts the plan's peak instead ([Memory planning](../build/training-recipes.md#memory-planning)).
- A job that fits the machine but not beside what already runs stays queued, and its page says how much it needs,
  how much is free and what holds the rest. An engine waits the same way. Each starts when the RAM frees.
- A job or engine that needs more than the machine's budget, on every machine in its pool, is refused with what it
  needs and what the machine has ([MB-MACH-27](../operate/troubleshooting.md#mb-mach-27)).

### Share GPUs

**Settings › Compute › GPU sharing** lets engines and jobs share an NVIDIA GPU, so the next version trains beside the
live one on a single GPU. An Admin turns it on there. `policy.gpu_sharing: true` in `minibrain.yaml` or
`MINIBRAIN_POLICY_GPU_SHARING=true` turns it on and locks it.

<img class="dark:sl-hidden" src="../assets/screenshots/settings-compute-light.webp" alt="The GPUs panel of Settings › Compute: GPU sharing, off, lets engines and jobs share an NVIDIA GPU">
<img class="light:sl-hidden" src="../assets/screenshots/settings-compute-dark.webp" alt="The GPUs panel of Settings › Compute: GPU sharing, off, lets engines and jobs share an NVIDIA GPU">

- An engine or job takes an idle GPU first; with none, it shares the GPU with the most room, if its model fits there.
  Copies of one deployment never share a GPU: each takes a GPU no other copy holds. A model split across several GPUs
  never shares: it always takes whole idle GPUs.
- An engine takes a share of its GPU, not all of it: what its model needs to serve plus a KV cache, the memory that
  holds the prompts it is answering, of a quarter of its weights, at least 2 GB. SGLang and vLLM start sized to that
  share, so another engine or a training run fits beside it. With sharing off, an engine takes its whole GPU for its
  KV cache.
- A job takes what is left of its GPU, plans its training within it, and is held to it by PyTorch: a job that runs
  over fails itself, not the live model beside it.

## Apple silicon

A native install on a Mac gets the Metal build: use it for development and smaller models.

- Training on the Apple GPU runs one example at a time with gradient accumulation. A run that fails there or stops
  making steps starts again on the CPU, and its job page says why.
- Engines and jobs share the unified memory macOS lets the GPU use, about two thirds to three quarters of the Mac's
  memory (`minibrain check` shows it). Each engine, and each scoring, judging, general ability, export or training
  job, counts its model there: 16-bit weights load in 32-bit, × 1.2, plus 1 GB, or the training plan's peak.
- A job that fits the Mac but not beside what already runs stays queued, and its page says how much it needs, how
  much is free and what holds the rest; an engine waits the same way. One that needs more than that share, on every
  machine in its pool, is refused with what it needs ([MB-MACH-27](../operate/troubleshooting.md#mb-mach-27)).
- GPU jobs on one Mac take turns, across pools too: the next one reads "Waiting for another job to finish on the Metal
  GPU".
- `PYTORCH_ENABLE_MPS_FALLBACK=1` is set, so an operation MPS lacks runs on the CPU.
- The `mlx` extra adds the MLX engine: `uv tool install --python 3.12 'minibrain[mlx]'`.
- Docker on macOS has no GPU access.

## CPU only

With no GPU, minibrain trains and serves on the CPU; training there suits models up to about 0.5B parameters. Install
the CPU build to skip the CUDA download: `UV_TORCH_BACKEND=cpu`, or the CPU Docker image.

To serve faster, add the `llamacpp` extra and deploy a GGUF variant: llama.cpp runs it faster than `transformers` on a
CPU. **Deploy** suggests the variant when the pool has no GPU, or when its GPUs are too small for the base and the
variant fits them ([On a CPU](../build/deployments.md#on-a-cpu)).

## SGLang and vLLM

Engines serve with `transformers` unless you add another. On Linux with NVIDIA or AMD GPUs, SGLang or vLLM can serve
instead. Each pins its own PyTorch, so install it in its own virtual environment and point minibrain at that Python:

| Variable | Engine |
|---|---|
| `MINIBRAIN_SGLANG_PYTHON` | SGLang |
| `MINIBRAIN_VLLM_PYTHON` | vLLM |

minibrain starts vLLM 0.11.1 or later and SGLang 1.0.0 or later. An older one is refused when its engine starts, with
a message that names the minimum; with **Automatic** the engine then serves with `transformers` instead. Older vLLM
releases load `.bin` weights with pickle and can run code a model's `config.json` points to.

Both compile some kernels the first time an engine starts, which adds a minute or two. How engines are chosen and
which have run on real hardware: [How serving works](../reference/how-serving-works.md#engines).

## Troubleshooting

### MB-MACH-24

`nvidia-smi` lists the GPUs, but PyTorch fails with CUDA error 802 and minibrain finds no GPU

```text
system not yet initialized
```

**Fix:** NVSwitch machines (A100 and H100 SXM, HGX) need the NVIDIA Fabric Manager at the driver's version:
`systemctl status nvidia-fabricmanager`. If it stopped on a failed NVLink, set `ACCESS_LINK_FAILURE_MODE`,
`TRUNK_LINK_FAILURE_MODE` and `NVSWITCH_FAILURE_MODE` to `1` in `fabricmanager.cfg` and tell your provider.

### MB-MACH-25

SGLang stops with

```text
CUDA compiler and CUDA toolkit headers are incompatible
```

**Fix:** Its environment's `nvcc` does not match the machine's CUDA toolkit. Point `MINIBRAIN_SGLANG_PYTHON` at the
script below.

```sh
#!/bin/sh
export CUDA_HOME=/usr/local/cuda
export PATH=/usr/local/cuda/bin:$PATH
exec /opt/sglang/bin/python "$@"
```

### MB-MACH-09

The Docker container sees no GPU

**Fix:** The CUDA image needs `--gpus all`, a driver that supports CUDA 13.2 and the NVIDIA Container Toolkit
([Docker](docker.md#run-on-nvidia-gpus)).

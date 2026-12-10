---
title: Docker
description: Run the whole platform in one container, on any machine with Docker or on a Linux host with NVIDIA GPUs.
sidebar:
  order: 4
---

The minibrain image runs the whole platform in one container, with its data in a volume. The CPU image runs wherever
Docker does; the CUDA image runs on Linux hosts with NVIDIA GPUs.

## Run on NVIDIA GPUs

Needs: an NVIDIA driver that supports CUDA 13.2 (`nvidia-smi` shows CUDA Version 13.2 or higher) and the NVIDIA
Container Toolkit.

```sh
docker run -d --name minibrain --restart unless-stopped --stop-timeout 30 \
  --gpus all --shm-size 8g \
  -p 127.0.0.1:8000:8000 \
  -v minibrain-data:/data \
  -v /srv/models:/models:ro \
  ghcr.io/getminibrain/minibrain:0.1.2-cuda
docker logs minibrain | grep setup
```

The second command prints the one-time setup link, `http://127.0.0.1:8000/setup?token=…`: open it to create the
admin account ([First admin](first-admin.md)).

| Flag | Why |
|---|---|
| `--shm-size 8g` | Shared memory for PyTorch data loading; Docker's default of 64 MB is too small |
| `--stop-timeout 30` | Time to finish open requests on `docker stop`; Docker's default kills the container after 10 seconds |
| `-p 127.0.0.1:8000:8000` | Keeps the port on the host's loopback. Before you open it wider: [Network and ports](../security/network.md) |
| `-v /srv/models:/models:ro` | Optional: a folder of model weights, read-only ([Use model weights from a folder](#use-model-weights-from-a-folder)) |

## Try the CPU image

```sh
docker run --name minibrain -p 127.0.0.1:8000:8000 -v minibrain-data:/data ghcr.io/getminibrain/minibrain
```

It runs on Docker Desktop for macOS and Windows too, and suits the smallest models ([CPU only](gpus.md#cpu-only)).
Docker on macOS has no GPU access; a native install there uses the Apple GPU ([Python and uv](python.md)).

## Image tags

Images are built from the release wheel for linux/amd64 and linux/arm64:

| Tag | Image |
|---|---|
| `latest`, `<version>` (`0.1.2`) | CPU: Python 3.12 slim (Debian 13) with CPU PyTorch, about 1.7 GB |
| `cuda`, `<version>-cuda` (`0.1.2-cuda`) | NVIDIA CUDA 13.2 (Ubuntu 24.04), about 7 GB |

`latest` and `cuda` move with each stable release; a pre-release such as `0.2.0rc1` gets only its version tags. Pin a
version in production, or its digest: `docker inspect --format '{{index .RepoDigests 0}}' <image>`. Every image is
signed and carries its SBOM: [Verify a release](verify-release.md#verify-images).

## How the container runs

- It runs as user `minibrain`, uid 1000. A bind mount at `/data` must be writable by that user:
  `sudo chown -R 1000:1000 /srv/minibrain-data`.
- PID 1 is `tini`. The entrypoint is `minibrain` and the default command `serve --host 0.0.0.0 --port 8000`, so
  `docker exec minibrain minibrain extensions` runs a command in the running container and
  `docker run --rm ghcr.io/getminibrain/minibrain --help` runs one in a new container.
- The image checks `GET /healthz` every 30 seconds, after a 60-second start period:
  `docker inspect --format '{{.State.Health.Status}}' minibrain`.
- For a lost setup link, `docker exec minibrain minibrain admin setup-link` prints a new one.

## Environment

The image sets:

| Variable | Value | Effect |
|---|---|---|
| `MINIBRAIN_HOME` | `/data` | Everything minibrain writes goes to the volume |
| `HF_HOME` | `/data/huggingface` | The Hugging Face cache is on the volume |
| `HF_HUB_DISABLE_TELEMETRY` | `1` | Hugging Face libraries send no usage data |
| `MINIBRAIN_DUCKDB_EXTENSION_REPOSITORY` | `/opt/duckdb-extensions` | DuckDB extensions come from the image |

Add other settings with `-e`, such as `-e MINIBRAIN_DATABASE_URL=postgresql+psycopg://user:password@host/db`; the
image has the `postgres` and `qlora` extras. Every variable: [Configuration](configuration.md#environment-variables).
Base models download from Hugging Face as on a native install; to turn off outbound calls:
[Air-gapped installs](air-gapped.md).

## Use model weights from a folder

Mount the folder read-only, as `/srv/models:/models:ro` above. In **Add model**, click **Pick a base model**, open
**Your imports › Server folder** and give the path inside the container, such as `/models/Qwen3-0.6B`. minibrain
copies the files in ([Import a model](../guides/models.md#import-a-model)).

## DuckDB extensions

The image carries the extensions for S3, Postgres, Iceberg and Delta Lake sources (httpfs, postgres_scanner, iceberg,
avro and delta). minibrain installs each into `/data/duckdb/extensions` the first time a source needs it, with no
download. To install them all now and list them:

```sh
docker exec minibrain minibrain extensions install
docker exec minibrain minibrain extensions
```

- delta reads tables from folders on the server only: mount the table's folder and allow it under
  **Settings › Data › Folder sources**.
- `mysql_scanner` is left out: it links the MySQL client library (GPLv2 with the Universal FOSS Exception), whose
  licence review is not done. `--build-arg INCLUDE_MYSQL=true` adds it to an image you build.
- Licences: `THIRD_PARTY_NOTICES.md`, in each [GitHub release](https://github.com/getminibrain/minibrain/releases) and
  inside the image ([Third-party notices](../security/supply-chain.md#third-party-notices)).

## Build your own image

Build from a checkout of the repository. The third-party notices come first: they are not kept in the repository,
and writing them needs PyPI and takes about three minutes.

```sh
pnpm --dir web install --frozen-lockfile
uv run --no-project python -m scripts.third_party_notices
docker build -t minibrain:cuda --build-arg COMMIT=$(git rev-parse HEAD) .
docker build -t minibrain:cpu --build-arg VARIANT=cpu .
```

Without `THIRD_PARTY_NOTICES.md` the build stops and names the command that writes it.

| Build argument | Default | Does |
|---|---|---|
| `VARIANT` | `cuda` | `cuda`: NVIDIA CUDA 13.2 base (Ubuntu 24.04). `cpu`: Python 3.12 slim (Debian 13) |
| `TORCH_BACKEND` | `cu132`, or `cpu` for the CPU variant | The PyTorch build, as in `UV_TORCH_BACKEND` |
| `INCLUDE_MYSQL` | `false` | `true` adds DuckDB's `mysql_scanner` extension |
| `COMMIT` | empty | The commit shown under **Settings › This install › Software › Build** |

- The build needs PyPI, the PyTorch index, the npm registry, GitHub and extensions.duckdb.org; the image needs none
  of them. Build on the architecture you deploy, or use `docker buildx build --platform linux/amd64`.
- To build from a wheel you have, pass a folder that holds only that wheel as the `wheel` build context:
  `docker buildx build --build-context wheel=./release-wheel --build-arg VARIANT=cpu -t minibrain:cpu .`
- The CUDA image adds flash-linear-attention and causal-conv1d (pinned in `deploy/image/cuda-kernels.txt`), the fast
  kernels for the linear-attention layers of Qwen3.5, Qwen3.6, Qwen3.8 and Qwen3 Coder Next. The build compiles
  causal-conv1d, which adds time. These kernels have not run on a GPU yet.
- The image serves with the `transformers` engine. For SGLang, build an image `FROM` this one that installs SGLang in
  its own virtual environment and sets `MINIBRAIN_SGLANG_PYTHON` to its Python; not tested yet
  ([SGLang and vLLM](gpus.md#sglang-and-vllm)).

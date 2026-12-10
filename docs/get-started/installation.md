---
title: Installation
description: Install minibrain on one machine with the installer, uv, pip or Docker, and create the first admin.
sidebar:
  order: 4
---

minibrain is one Python package for Python 3.12 or 3.13, with the UI built in. Each way below runs the whole platform
on one machine at `http://127.0.0.1:8000`.

| Way | For | Details |
|---|---|---|
| [Installer](#installer) | Linux (x86_64, arm64) and macOS on Apple silicon | [Installer](../install/installer.md) |
| [uv](#uv) | Running from PyPI with no setup | [Python and uv](../install/python.md) |
| [pip](#pip) | A virtual environment you manage | [Python and uv](../install/python.md), [GPUs](../install/gpus.md) |
| [Docker](#docker) | Containers, Docker Desktop included | [Docker](../install/docker.md), [Docker Compose](../install/compose.md) |

For several machines, with Postgres, a bucket and GPU workers: [Deploy in production](../install/production.md).

## Installer

The installer installs the latest release with uv and checks the download:

```sh
curl -LsSf https://getminibrain.com/install.sh | sh
minibrain serve
```

`minibrain: command not found` means the shell has not picked up the new `PATH`: open a new terminal, or run the start
command the installer printed.

## uv

Run it from PyPI without installing:

```sh
uvx --python 3.12 minibrain serve
```

Or install a `minibrain` command that stays:

```sh
uv tool install --python 3.12 minibrain
minibrain serve
```

## pip

```sh
python3.12 -m venv ~/.venvs/minibrain
. ~/.venvs/minibrain/bin/activate
pip install minibrain
minibrain serve
```

On Linux this takes the CUDA build of PyTorch, about 3 GB. For AMD, Intel or no GPU: [GPUs](../install/gpus.md).

## Docker

The CPU image:

```sh
docker run --name minibrain -p 127.0.0.1:8000:8000 -v minibrain-data:/data ghcr.io/getminibrain/minibrain
```

The CUDA image, on a Linux host with NVIDIA GPUs, the NVIDIA driver and the NVIDIA Container Toolkit:

```sh
docker run -d --name minibrain --gpus all --shm-size 8g -p 127.0.0.1:8000:8000 -v minibrain-data:/data \
  ghcr.io/getminibrain/minibrain:cuda
```

## Create the admin

On its first start, minibrain prints a one-time setup link:

```text
  minibrain has no admin account yet. Create it with this one-time setup link:

    http://127.0.0.1:8000/setup?token=…
```

Open it, enter an email and a password of at least 12 characters, and click **Create admin account**.

- In Docker with `-d`, the link is in the log: `docker logs minibrain | grep setup`.
- Lost it: `minibrain admin setup-link` prints a new one.
- No terminal, or single sign-on: [First admin](../install/first-admin.md).

## Next

[Your first model](first-model.md): build a model on your own data and call it from Python.

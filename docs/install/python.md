---
title: Python and uv
description: Install minibrain from PyPI or a release wheel with uv, uvx or pip, and start it.
sidebar:
  order: 3
---

minibrain is the `minibrain` package on [PyPI](https://pypi.org/project/minibrain/), for Python 3.12 or 3.13, with the
UI inside; it needs no Node. The commands use Python 3.12, as the Docker image does.

## Install with uv

```sh
uv tool install --python 3.12 minibrain
minibrain serve
```

The first line reads `minibrain v0.2.2 · serve on http://127.0.0.1:8000 · home /home/me/.minibrain`. On the first
start a one-time setup link follows: open it to create the admin account ([First admin](first-admin.md)).

`minibrain: command not found` means uv's tool folder is not on `PATH`: run `uv tool update-shell` and open a new
terminal.

## Try it with uvx

```sh
uvx --python 3.12 minibrain serve
```

Nothing is installed: uvx keeps the environment in its cache, so later starts are fast.

## Install with pip

In a virtual environment, on Linux or macOS:

```sh
python3.12 -m venv ~/.venvs/minibrain
. ~/.venvs/minibrain/bin/activate
pip install minibrain
minibrain serve
```

On Windows, in PowerShell:

```powershell
py -3.12 -m venv $HOME\.venvs\minibrain
& $HOME\.venvs\minibrain\Scripts\Activate.ps1
pip install minibrain
minibrain serve
```

Native Windows gets the CPU build of PyTorch. WSL and Docker Desktop are the other routes.

## Choose the PyTorch build

A plain install takes PyTorch from PyPI: on Linux the CUDA build, about 3 GB, which also runs on a CPU. For AMD,
Intel, CPU only or another CUDA version, set `UV_TORCH_BACKEND` or install torch first: [GPUs](gpus.md).

## Add extras

```sh
uv tool install --python 3.12 'minibrain[postgres,llamacpp]'
uvx --python 3.12 --from 'minibrain[postgres]' minibrain serve
pip install 'minibrain[postgres]'
curl -LsSf https://getminibrain.com/install.sh | sh -s -- --extras postgres,llamacpp
```

| Extra | Adds |
|---|---|
| `postgres` | psycopg, for metadata in Postgres with `MINIBRAIN_DATABASE_URL` ([Configuration](configuration.md)) |
| `mlx` | The MLX engine (`mlx-lm`), Apple silicon only |
| `llamacpp` | The llama.cpp engine, for GGUF models |
| `qlora` | bitsandbytes, for QLoRA (training on a 4-bit copy of the base) and 8-bit optimisers on NVIDIA, AMD and Intel GPUs (Linux and Windows) |
| `hsm` | The PKCS#11 client, for a master key in an HSM ([Key providers](../operate/key-providers.md)) |

The installer and `minibrain upgrade` keep the extras of the install they replace.

## Install the DuckDB extensions

Postgres, S3, Iceberg and Delta Lake sources read through DuckDB extensions. The wheel leaves them out and minibrain
never downloads them while it runs, so install them once, before you add such a source:

```sh
minibrain extensions install
minibrain extensions
```

The first command takes the default set from extensions.duckdb.org; the second lists each extension as `installed` or
`missing`. The Docker image already has them. Without internet access:
[Air-gapped installs](air-gapped.md#carry-the-duckdb-extensions).

## Install a release wheel

Each [GitHub Release](https://github.com/getminibrain/minibrain/releases) carries the wheel, with the UI inside, and
`SHA256SUMS`. Download and check the wheel, then install the local file:

```sh
BASE=https://github.com/getminibrain/minibrain/releases/download/v0.2.2
curl -fsSLO "$BASE/minibrain-0.2.2-py3-none-any.whl" -O "$BASE/SHA256SUMS"
sha256sum --check --ignore-missing SHA256SUMS
uv tool install --python 3.12 ./minibrain-0.2.2-py3-none-any.whl
```

- On macOS, check with `shasum -a 256 --check --ignore-missing SHA256SUMS`.
- `pip install`, `pipx install` and `uvx --from` take the same file. With extras, name the package first:
  `"minibrain[postgres] @ file://$PWD/minibrain-0.2.2-py3-none-any.whl"`.
- To check that the release came from minibrain's release workflow: [Verify a release](verify-release.md).

## Start options

`minibrain serve` runs the whole platform on one machine: the coordinator (the UI and `/api`), a gateway (`/v1`) and
a worker, restarted if one stops. The UI, `/api` and `/v1` share one port.

| Flag | Default | Does |
|---|---|---|
| `--host` | `127.0.0.1` | The interface to listen on; `0.0.0.0` lets other machines in |
| `--port` | `8000` | The port |
| `--no-browser` | off | Never opens the setup link in a browser |

- Data goes to `~/.minibrain`, or the folder `MINIBRAIN_HOME` names ([Where data lives](data-folder.md)).
- Before you listen on anything but loopback, read [Network and ports](../operate/network.md).
- On a machine without GPUs, `minibrain coordinator` runs the coordinator alone and leaves jobs to workers on other
  machines ([Deploy in production](production.md)).

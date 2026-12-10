---
title: Installer
description: Install the latest minibrain release, or pull its Docker image, with one command that checks the download.
sidebar:
  order: 1
---

The installer is a shell script that installs a minibrain release from GitHub Releases with uv, or pulls the Docker
image. It is the quickest native install on Linux (x86_64 or arm64, with glibc) and on macOS with Apple silicon.

## Run it

Needs: `curl`, and internet access for the downloads ([Network access](requirements.md#network-access)).

```sh
curl -LsSf https://getminibrain.com/install.sh | sh
minibrain serve
```

The installer prints `minibrain 0.1.2 is installed.` and the command that starts it. `minibrain serve` prints a
one-time setup link: open it to create the admin account ([First admin](first-admin.md)). The UI is at
http://127.0.0.1:8000.

`minibrain: command not found` means the shell has not picked up the new `PATH`: open a new terminal, or run the start
command the installer printed.

## What it does

1. Installs uv with uv's own installer when it is missing.
2. Downloads `SHA256SUMS` and the wheel of the latest release. With
   [cosign](https://docs.sigstore.dev/cosign/system_config/installation/) installed, it checks the signature on
   `SHA256SUMS` first; it always checks the wheel's SHA-256.
3. Runs `uv tool install --python 3.12` on the wheel. On Linux it sets `UV_TORCH_BACKEND=auto` unless you set it: the
   CUDA build of PyTorch with an NVIDIA driver, otherwise the CPU build. macOS gets the Metal build.
4. When uv's tool folder (`~/.local/bin`) is not on `PATH`, runs `uv tool update-shell`, so new terminals find
   `minibrain`, and prints the full path for this one.

`https://getminibrain.com/install.sh` serves
[`install.sh`](https://github.com/getminibrain/minibrain/blob/main/install.sh) from the `main` branch.

## Options

Flags go after `sh -s --`; environment variables go before `sh`:

```sh
curl -LsSf https://getminibrain.com/install.sh | sh -s -- --docker
curl -LsSf https://getminibrain.com/install.sh | MINIBRAIN_VERSION=0.1.2 sh
```

| Option | Default | Does |
|---|---|---|
| `--version V`, `MINIBRAIN_VERSION=V` | the latest release | Installs release V |
| `--docker` | off | Pulls the Docker image instead ([Pull the Docker image](#pull-the-docker-image)) |
| `--cpu`, `--cuda` | `cuda` when `nvidia-smi` sees a GPU, else `cpu` | The image `--docker` pulls |
| `--no-install-uv` | off | Stops with instructions when uv is missing |
| `--no-modify-path`, `MINIBRAIN_NO_MODIFY_PATH=1` | off | Leaves shell startup files alone |
| `MINIBRAIN_RELEASE_BASE=<url>` | GitHub Releases | A folder that holds one release's files: a mirror, or `file:///path` |
| `MINIBRAIN_IMAGE=<repository>` | `ghcr.io/getminibrain/minibrain` | The repository `--docker` pulls from |
| `UV_TORCH_BACKEND` | `auto` on Linux | Another PyTorch build ([GPUs](gpus.md#choose-another-build)) |
| `--help` | | Prints the options |

## Pull the Docker image

With `--docker`, the installer checks that Docker runs, pulls the CUDA image when `nvidia-smi` sees a GPU and the CPU
image otherwise, and checks the image's signature when cosign is installed. It then prints the `docker run` command
that starts it ([Docker](docker.md)). Docker on macOS has no GPU access, so `--cuda` stops there.

## Read it before it runs

```sh
curl -LsSfO https://getminibrain.com/install.sh
sh install.sh --help
sh install.sh
```

Each release also carries the `install.sh` it was made with, signed like its other files
([Verify a release](verify-release.md)):

```sh
curl -LsSf https://github.com/getminibrain/minibrain/releases/download/v0.1.2/install.sh | MINIBRAIN_VERSION=0.1.2 sh
```

## Upgrade or remove

Run the installer again to upgrade; read the release notes and back up first ([Upgrades](upgrades.md)). To remove
minibrain, run `uv tool uninstall minibrain`. The data stays in `~/.minibrain` ([Where data lives](data-folder.md)).

## Troubleshooting

| Message | Fix |
|---|---|
| `on Windows, run this in WSL, use Docker Desktop, or pip (…)` | Run it in WSL, or see [Python and uv](python.md) |
| `PyTorch has no builds for Intel Macs: use Docker instead (install.sh --docker)` | Add `--docker` |
| `PyTorch has no builds for musl (Alpine): use Docker or a glibc distribution` | Use `--docker`, or a glibc distribution |
| `SHA256SUMS does not carry a valid signature from …` | The download is not the release the workflow signed: do not install it. Check `MINIBRAIN_RELEASE_BASE` |
| `asked for …, but … holds …` | `MINIBRAIN_RELEASE_BASE` points at another release than `MINIBRAIN_VERSION` |
| `cannot reach the Docker daemon (is it running, and may this user use it?)` | Start Docker, or add the user to the `docker` group |

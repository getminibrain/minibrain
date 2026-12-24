---
title: Installer
description: Install the latest minibrain release, or pull its Docker image, with one command that checks the download.
sidebar:
  order: 2
---

The installer is a shell script that installs a minibrain release from GitHub Releases with uv, or pulls the Docker
image. It is the quickest native install on Linux (x86_64 or arm64, with glibc) and on macOS with Apple silicon.

## Run it

Needs: `curl`, and internet access for the downloads ([Network access](requirements.md#network-access)).

```sh
curl -LsSf https://getminibrain.com/install.sh | sh
```

It ends with what it installed, how long it took, the GPU it found and the
[usage statistics](../operate/usage-statistics.md) minibrain sends, then asks to start minibrain:

```text
✓ minibrain 0.2.2 installed in 41 s · Apple silicon: trains and serves on the Metal GPU
It sends anonymous usage counts once a day, never prompts, data or names. MINIBRAIN_TELEMETRY=0 turns them off.

Start minibrain now? [Y/n]
```

Yes starts `minibrain serve` from your home folder, which opens the one-time setup link in your browser: create the
admin account there ([First admin](first-admin.md)). No, or a run with no terminal to ask, such as in CI, prints the
command that works in this terminal and the next steps instead:

```text
  Start:    ~/.local/bin/minibrain serve  (new terminals: minibrain serve)
  Then:     open the setup link it prints, and add the demo model
  Guide:    https://getminibrain.com/docs/get-started/quickstart
  Upgrade:  minibrain upgrade
```

`minibrain: command not found` means this shell has not picked up the new `PATH`: open a new terminal, or run the
full path the installer printed.

## What it does

1. Installs uv with uv's own installer when it is missing.
2. Downloads `SHA256SUMS` and the wheel of the latest release. With
   [cosign](https://docs.sigstore.dev/cosign/system_config/installation/) installed, it checks the signature on
   `SHA256SUMS` first; it always checks the wheel's SHA-256.
3. Runs `uv tool install --python 3.12` on the wheel, with the optional extras of the minibrain it replaces (such as
   `postgres` or `qlora`, read from `uv tool list --show-extras`) or the ones `--extras` names. On Linux it sets
   `UV_TORCH_BACKEND=auto` unless you set it: the CUDA build of PyTorch with an NVIDIA driver, otherwise the CPU build.
   macOS gets the Metal build.
4. When uv's tool folder (`~/.local/bin`) is not on `PATH`, runs `uv tool update-shell`, so new terminals find
   `minibrain`, and prints the full path for this one.

`https://getminibrain.com/install.sh` serves the `install.sh` of the latest release, the copy that release signed
([Read it before it runs](#read-it-before-it-runs)).

## Options

Flags go after `sh -s --`; environment variables go before `sh`:

```sh
curl -LsSf https://getminibrain.com/install.sh | sh -s -- --docker
curl -LsSf https://getminibrain.com/install.sh | MINIBRAIN_VERSION=0.2.2 sh
```

| Option | Default | Does |
|---|---|---|
| `--version V`, `MINIBRAIN_VERSION=V` | the latest release | Installs release V |
| `--extras A,B`, `MINIBRAIN_EXTRAS=A,B` | the extras of the minibrain it replaces | Installs these optional extras ([Add extras](python.md#add-extras)); an empty value installs none |
| `--docker` | off | Pulls the Docker image instead ([Pull the Docker image](#pull-the-docker-image)) |
| `--cpu`, `--cuda` | `cuda` when `nvidia-smi` sees a GPU, else `cpu` | The image `--docker` pulls |
| `--no-install-uv` | off | Stops with instructions when uv is missing |
| `--no-modify-path`, `MINIBRAIN_NO_MODIFY_PATH=1` | off | Leaves shell startup files alone |
| `--start`, `--no-start` | asks when a terminal can answer | Starts minibrain when installed without asking, or never offers to |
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
curl -LsSf https://github.com/getminibrain/minibrain/releases/download/v0.2.2/install.sh | MINIBRAIN_VERSION=0.2.2 sh
```

## Upgrade or remove

Run `minibrain upgrade`: it runs this installer for the latest release, or the one `--version` names, and does
nothing when minibrain is up to date. `minibrain upgrade --check` lists what is new first. Read the release notes and
back up first ([Upgrades](upgrades.md)). To remove minibrain, stop it and run `minibrain uninstall`. It
runs `uv tool uninstall minibrain` and asks before it deletes the data folder, `~/.minibrain` by default
([Where data lives](data-folder.md)); only a typed `yes` deletes it. uv and the PATH line the installer added stay.

## Troubleshooting

### MB-INS-12

```text
on Windows, run this in WSL, use Docker Desktop, or pip (…)
```

**Fix:** Run it in WSL, or see [Python and uv](python.md).

### MB-INS-13

```text
PyTorch has no builds for Intel Macs: use Docker instead (install.sh --docker)
```

**Fix:** Add `--docker`.

### MB-INS-14

```text
PyTorch has no builds for musl (Alpine): use Docker or a glibc distribution
```

**Fix:** Use `--docker`, or a glibc distribution.

### MB-INS-15

```text
SHA256SUMS does not carry a valid signature from …
```

**Fix:** The download is not the release the workflow signed: do not install it. Check `MINIBRAIN_RELEASE_BASE`.

### MB-INS-16

```text
asked for …, but … holds …
```

**Fix:** `MINIBRAIN_RELEASE_BASE` points at another release than `MINIBRAIN_VERSION`.

### MB-INS-17

```text
cannot reach the Docker daemon (is it running, and may this user use it?)
```

**Fix:** Start Docker, or add the user to the `docker` group.

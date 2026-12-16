---
title: Air-gapped installs
description: Run minibrain with no outbound calls, and carry minibrain, model weights and DuckDB extensions into a closed network.
sidebar:
  order: 7
---

By default minibrain downloads base models from Hugging Face when you add them. In a closed network, turn outbound
calls off and carry what it needs across on disk: minibrain and its signatures, model weights and, on a native
install, the DuckDB extensions.

## Turn off outbound calls

Set these in the environment that runs minibrain:

| Variable | Effect |
|---|---|
| `MINIBRAIN_OFFLINE=1` | No outbound calls: the Network policy is locked to Offline, and reference models and usage statistics are off |
| `HF_HUB_OFFLINE=1`, `HF_DATASETS_OFFLINE=1` | Hugging Face libraries read local files only |

```sh title="Docker"
docker run -d --name minibrain --gpus all --shm-size 8g -p 127.0.0.1:8000:8000 -v minibrain-data:/data \
  -e MINIBRAIN_OFFLINE=1 -e HF_HUB_OFFLINE=1 -e HF_DATASETS_OFFLINE=1 \
  ghcr.io/getminibrain/minibrain:0.2.0-cuda
```

`minibrain serve` and `minibrain coordinator` then say at start:

```text
Offline (MINIBRAIN_OFFLINE=1): no outbound calls, so model downloads, catalogue sync, adding from Hugging Face, reference models and usage statistics are off
```

- Compose: set `MINIBRAIN_OFFLINE=1` and `HF_HUB_OFFLINE=1` in `.env`, and add `HF_DATASETS_OFFLINE: "1"` under
  `environment:` in `compose.yaml` ([Docker Compose](compose.md)).
- Kubernetes: `offline: true` sets all three ([Air-gapped clusters](kubernetes.md#air-gapped-clusters)).
- With an internal Hugging Face mirror instead of no network, set `MINIBRAIN_HF_ENDPOINT` and use the Allowlist
  network policy ([Policies](../operate/policies.md)).

## Carry minibrain across

**Docker.** On a connected machine, pull the image, [verify it](verify-release.md#verify-images) and save it; load it
on the target. Pull with `--platform linux/arm64` when the target's architecture differs.

```sh
docker pull ghcr.io/getminibrain/minibrain:0.2.0-cuda
docker save ghcr.io/getminibrain/minibrain:0.2.0-cuda | gzip > minibrain-0.2.0-cuda.tar.gz
docker load -i minibrain-0.2.0-cuda.tar.gz
```

For an internal registry, use `cosign save` and `cosign load` instead, so the signatures come along
([Verify without network access](#verify-without-network-access)).

**Native.** On a connected machine with the target's operating system, CPU architecture and Python 3.12, in a checkout
of the release tag with the release wheel beside it, collect the wheels:

```sh
uv export --frozen --no-dev --no-emit-project --extra postgres --extra qlora -o requirements.txt
python3.12 -m pip download --only-binary=:all: -d wheels -r requirements.txt
cp minibrain-0.2.0-py3-none-any.whl wheels/
```

Carry `wheels/`, the wheel's `.sigstore.json` and a trusted root across. On the target, with Python 3.12 installed:

```sh
uv tool install --offline --no-index --find-links ./wheels --python 3.12 'minibrain[postgres]'
pip install --no-index --find-links ./wheels 'minibrain[postgres]'
```

## Upgrade

Collect the new release's wheels on a connected machine as in [Carry minibrain across](#carry-minibrain-across), and
carry `wheels/` over. On a native install, give the folder to `minibrain upgrade`:

```sh
MINIBRAIN_OFFLINE=1 minibrain upgrade --from ./wheels
```

It runs `uv tool install --offline --no-index --find-links ./wheels` with the extras this install has, such as
`postgres`, and stops when the folder holds no `minibrain-<version>-py3-none-any.whl`. With several minibrain wheels in
the folder it installs the newest; `--version` picks another. Without `--from`, offline, `minibrain upgrade` prints
these steps and installs nothing. In Docker it points to `docker save` and `docker load` above. Then follow
[Upgrades](upgrades.md) from step 5.

## Verify without network access

Each signature bundle carries everything cosign needs except Sigstore's trusted root. Fetch the root on a connected
machine with cosign, which checks it against the root built into cosign:

```sh
cosign initialize
cp ~/.sigstore/root/tuf-repo-cdn.sigstore.dev/targets/trusted_root.json .
```

:::caution
Do not take `trusted_root.json` from where the release files come from: a forged release would bring a forged root.
:::

Carry it across, and add `--trusted-root trusted_root.json` to any command on [Verify a release](verify-release.md):

```sh
cosign verify-blob --bundle SHA256SUMS.sigstore.json --trusted-root trusted_root.json \
  --certificate-identity https://github.com/getminibrain/minibrain/.github/workflows/release.yml@refs/tags/v0.2.0 \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com SHA256SUMS
```

For an image, save it with its signatures and attestations on the connected machine, verify the saved copy on the
other side, then load it into the internal registry:

```sh
cosign save --dir minibrain-0.2.0 ghcr.io/getminibrain/minibrain:0.2.0
cosign verify --local-image --trusted-root trusted_root.json \
  --certificate-identity https://github.com/getminibrain/minibrain/.github/workflows/release.yml@refs/tags/v0.2.0 \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com minibrain-0.2.0
cosign load --dir minibrain-0.2.0 registry.internal/minibrain:0.2.0
```

`docker load` cannot read the saved folder: for a Docker host without a registry, verify on the connected machine and
use `docker save`, as above.

## Carry model weights

Download them on a connected machine, pinned to a commit, and copy the folder across:

```sh
hf download Qwen/Qwen3-0.6B --revision <commit> --local-dir Qwen3-0.6B
```

In Docker, mount the folder, for example at `/models`. In **Add model**, click **Pick a base model**, open
**Your imports › Server folder** and give its path on the server
([Import a model](../build/models.md#import-a-model)).

A model that answers from documents also needs its embedding model, carried and imported the same way:

```sh
hf download ibm-granite/granite-embedding-30m-english --revision 9b5b096411652ec1189c68fcfb90d0a82c5b45af \
  --local-dir granite-embedding-30m-english
```

Files that match the catalogue's pinned revision are recognised as the embedding model
([The embedding model](../build/answer.md#the-embedding-model)).

## Carry the names model

Personal data checks find names and places with a spaCy model ([Personal data](../build/data.md#personal-data)).
Download it under **Settings › Data › Personal data** on a connected install, or from Hugging Face at the revision
minibrain pins:

```sh
hf download spacy/en_core_web_lg --revision 557bf758b8b070251eef3a62dd5442e72e72e2ce \
  --exclude '*.whl' --local-dir en_core_web_lg
```

Copy the folder into `pii/` in the coordinator's home folder (`/data/pii/en_core_web_lg` in Docker).
**Settings › Data** shows it, with no restart. For `en_core_web_sm` the revision is
`8fb6f8155286360bf5486fe399e2738d1df7ded2`.
`MINIBRAIN_PII_MODEL` can name a folder elsewhere.

## Carry the DuckDB extensions

S3, Postgres, Iceberg and Delta Lake sources need DuckDB extensions. The Docker image has them; a native install does
not. On a connected machine with the same minibrain version, download them for the target's platform (`linux_amd64`,
`linux_arm64`, `osx_arm64`, `osx_amd64` or `windows_amd64`):

```sh
minibrain extensions download --to ./duckdb-extensions --platform linux_amd64 httpfs postgres_scanner iceberg avro delta
```

On the target, install them, or point minibrain at the folder so it installs each one on first use:

```sh
minibrain extensions install --from ./duckdb-extensions
export MINIBRAIN_DUCKDB_EXTENSION_REPOSITORY=/path/to/duckdb-extensions
```

DuckDB checks each extension's signature when it loads it. `minibrain extensions` lists what is installed. A release
with a new DuckDB version needs that version's set.

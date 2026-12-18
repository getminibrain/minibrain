---
title: Supply chain
description: SBOMs, vulnerability and licence checks, third-party notices and signatures of each release, and AI-BOMs.
sidebar:
  order: 8
---

Each release says what is in it and proves where it came from: software bills of materials (SBOMs) in CycloneDX
format, known-vulnerability and licence checks on every build, third-party notices, and keyless Sigstore signatures
with SLSA build provenance, the record of which workflow built each file. Each model version gets its own AI bill of
materials.

:::note[At a glance]
- Check a release's signatures: [Verify a release](../install/verify-release.md).
- A build fails on a known high or critical vulnerability that has a fix, and on a licence outside the policy.
:::

## Software bills of materials

Every release carries these files, each signed:

| File | Format | Covers |
|---|---|---|
| `minibrain-python.cdx.json` | CycloneDX 1.5 | The wheel's Python dependencies with every extra (`postgres`, `mlx`, `llamacpp`, `qlora`, `hsm`), no dev tools: version, purl, SHA-256 of every sdist and wheel, platform markers, dependency graph |
| `minibrain-web.cdx.json` | CycloneDX 1.6 | Every package in the web UI's lockfile, by name, version and purl. Build tools such as Vite are listed too, since syft cannot tell pnpm dev dependencies apart; the built UI ships only runtime ones |
| `minibrain-image-{cpu,cuda}-{amd64,arm64}.cdx.json` | CycloneDX 1.6 | One per Docker image, operating system packages included |

- The Python and web SBOMs are made from the lockfiles alone: no install, no registry lookups. uv marks its CycloneDX
  export experimental, so the format can change between uv versions.
- syft runs with remote licence lookups and its update check off.

## Docker image

The release workflow runs syft on each image it pushes and attests that SBOM on the image in GHCR; the Python and web
SBOMs are attested on both image indexes too.

- The image's Python packages are the `postgres` and `qlora` subset of `minibrain-python.cdx.json`, except torch, which
  comes from the PyTorch index as the CUDA or CPU build.
- The CUDA image adds linear-attention kernels pinned by hash in `deploy/image/cuda-kernels.txt`:
  flash-linear-attention, fla-core and einops (MIT), and causal-conv1d (BSD-3-Clause, compiled during the build).
  They are in the image's SBOM and the [third-party notices](#third-party-notices), not in the Python SBOM.

SBOM of an image you built yourself, operating system packages included:

```sh
SYFT_CHECK_FOR_APP_UPDATE=false SYFT_FILE_METADATA_DIGESTS=sha256 \
  syft scan docker:minibrain:cuda --source-name minibrain --source-version "$(git rev-parse HEAD)" \
  -o cyclonedx-json@1.6=minibrain-cuda.cdx.json
```

- `docker:` reads the local Docker daemon; nothing is pulled. Elsewhere, `docker save minibrain:cuda -o
  minibrain-cuda.tar` and scan `docker-archive:minibrain-cuda.tar`.
- `SYFT_FILE_METADATA_DIGESTS=sha256` keeps file digests to SHA-256; syft adds SHA-1 by default.
- The CPU image gives about 4,100 components and 3 MB in under a minute (syft 1.54.1). Two Debian packages carry
  licence IDs newer than CycloneDX 1.6's SPDX list (`SMAIL-GPL`, `Artistic-dist`), which a strict schema check flags.

## Known vulnerabilities

Every build and release fails on a known vulnerability rated high or critical that has a fixed version:

| Checked | When | With |
|---|---|---|
| Python dependencies in `uv.lock`, no dev tools | Every CI build | `uv audit` against [OSV](https://osv.dev); severity is GitHub's advisory rating |
| The web UI's production dependencies | Every CI build | `pnpm audit --prod` against the npm registry's advisories |
| Each of the four Docker images, operating system packages included | Every release, before anything is published | [Grype](https://github.com/anchore/grype), pinned by version and SHA-256 |

- A finding with no fixed version, or rated medium or lower, is listed but does not fail. One with no rating counts as
  high.
- An exception in `scripts/audit_exceptions.toml` names the advisory, package, reason and expiry date. On that date it
  stops covering the finding and fails the check, so each one is looked at again.
- Images take the operating system's security updates when built, so a later fix is in the next release.
- Each release carries `minibrain-image-{cpu,cuda}-{amd64,arm64}.vulns.json` (Grype's JSON), signed.

Check an image you built yourself:

```sh
GRYPE_CHECK_FOR_APP_UPDATE=false grype docker:minibrain:cuda --only-fixed --fail-on high
```

## Dependency licences

minibrain is licensed under Apache-2.0. Every CI build fails on a shipped dependency whose licence is outside this
policy (`scripts/check_licences.py`):

| | Licences |
|---|---|
| Checked | Python dependencies with every extra on every locked platform (from PyPI's metadata), and the web UI's production dependencies. Dev tools are not shipped or checked |
| Allowed | Permissive (MIT, BSD, Apache-2.0, ISC, PSF, Zlib, BSL-1.0, Unlicense, CC0, 0BSD and similar), OFL-1.1 for fonts, CC-BY-4.0 for data, and weak copyleft used as an unmodified library (MPL-2.0, LGPL). `OR` passes when one side does; `AND` needs every part |
| Refused | GPL, AGPL, SSPL, non-commercial, proprietary, and no licence metadata, unless named as an exception |
| Exceptions | NVIDIA's CUDA libraries, which torch pulls in on Linux (NVIDIA's licence allows redistribution). PyKCS11 (GPL-2.0-or-later), in the optional `hsm` extra only: never a requirement of the wheel, never in the image |

The check needs PyPI and runs only in CI; nothing looks up licences at run time. Licences of models you download are a
separate rule: the **Allowed licences** policy ([Policies](policies.md)), and an Admin accepts each model's licence
before its download starts ([Licences and policies](../build/models.md#licences-and-policies)).

## Third-party notices

`THIRD_PARTY_NOTICES.md` lists every Python and web dependency with its version and licence, then each licence text
with its copyright lines as the package ships it. It also covers the CUDA image's kernels, the DuckDB extensions in
the image, the benchmark rows the general ability set is built from and the general instruction mix. `scripts/third_party_notices.py` writes it
from the lockfiles at release; it is not kept in the repository.

| Where | Path |
|---|---|
| Each [GitHub release](https://github.com/getminibrain/minibrain/releases) | `THIRD_PARTY_NOTICES.md`, signed and listed in `SHA256SUMS` |
| The wheel | `minibrain/THIRD_PARTY_NOTICES.md` |
| The Docker image | `/opt/minibrain/lib/python3.12/site-packages/minibrain/THIRD_PARTY_NOTICES.md` |

A wheel built from a checkout, an install from git included, writes the file after it builds the UI, which takes PyPI
access and about 3 minutes. An image built from a checkout needs the file first:

```sh
pnpm --dir web install --frozen-lockfile
uv run --no-project python -m scripts.third_party_notices
```

Without it, `docker build` stops and names that command.

## Package contents

Every CI build fails when the wheel or the sdist holds a file neither ships on purpose (`scripts/check_package.py`).
The wheel holds the Python package, the built UI, the bundled presets, catalogue and changelog, the release
screenshots and the demo data; the sdist holds the repository's tracked folders. Neither may hold a database other
than the demo shop, a key, a certificate, a log, a backup, an `.env` file, a link, or a local data folder such as
`.minibrain`.

## Signed releases

The release workflow signs every release file and image keyless through Sigstore, so no signing key exists to leak.
Each release carries `SHA256SUMS`, a `.sigstore.json` bundle per file and SLSA build provenance. Images carry their
SBOMs and provenance as attestations in GHCR; the wheel and sdist on PyPI carry PyPI attestations from the same
workflow. Check them, online or air-gapped: [Verify a release](../install/verify-release.md).

## AI bill of materials

Every model version has a CycloneDX 1.6 ML-BOM. On the version's model card, click **Download › AI-BOM (CycloneDX)**
(saved as `{name}-v{number}-aibom.cdx.json`), or call `GET /api/models/{name}/versions/{number}/aibom.json`. It is
built from the model card's data without the deployment history, so deploying a version does not change it.

| Part | In the BOM | Holds |
|---|---|---|
| The version | `metadata.component` | Name, number, kind, status, creator; recipe, training and evaluation as properties; a reference to the model card |
| Model card | `metadata.component.modelCard` | Task; architecture (a LoRA adapter on the base, or the base with the task prompt and few-shot examples); dataset version; labels; held-out and test accuracy, macro F1, invalid-answer rate, per-label precision, recall, F1 and support, latency p50 and p95; intended use and every limit |
| Base model | A `machine-learning-model` component | Repository and revision, `pkg:huggingface` purl, licence (SPDX ID, else name and URL), SHA-256 content hash, whether it was recorded at training start, who accepted the licence |
| Adapter | A `file` component, LoRA versions only | The archive's ID (SHA-256 of the tar) and size |
| Merged exports | A `file` component per export | Format, size, files, SHA-256 and the base's content hash |
| Training dataset version | A `data` component | Hash, rows per split, when it was taken, the SQL, every data check and result, personal data findings |
| Sources | A `data` component per table | Table, source kind and fingerprint; uploads also the file's SHA-256 |
| General instruction mix | A `data` component, SFT and full fine-tuning runs that used it | Name and version, SHA-256, licence, source, rows trained on and share ([General instruction mix](../build/training-recipes.md#general-instruction-mix)) |
| Dependencies | `dependencies` | The version on the base, adapter and dataset version; adapter and exports on the base; the dataset version on its sources |

Prompt-only and trained versions are tested against the CycloneDX 1.6 JSON schema.

### Check a download

The output is deterministic: the same version gives the same bytes.

- `metadata.properties` carries `minibrain:aibom:sha256`: the SHA-256 of the BOM without `serialNumber` and
  `metadata.properties`, as JSON with keys sorted, no whitespace and non-ASCII characters kept.
- `serialNumber` is a version 8 UUID made from that digest, so it changes whenever the content does.
- `metadata.timestamp` is the newest of the version's creation, its training and evaluation finish, the base model's
  licence acceptance and the last card edit.

```sh
python3 -c 'import hashlib,json,sys; b=json.load(open(sys.argv[1])); b.pop("serialNumber"); p=b["metadata"].pop("properties"); s=json.dumps(b,sort_keys=True,separators=(",",":"),ensure_ascii=False); print(hashlib.sha256(s.encode()).hexdigest(), p[0]["value"])' support-triage-v1-aibom.cdx.json
```

Both printed values match for an unchanged file.

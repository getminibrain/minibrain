---
title: Verify a release
description: Check that a minibrain wheel, file or image came unchanged from minibrain's release workflow.
sidebar:
  order: 18
---

Every release is signed by minibrain's release workflow. Verify it before you install a release by hand, mirror it, or
carry it into a closed network. The commands use [cosign](https://docs.sigstore.dev/cosign/system_config/installation/)
3, as the release workflow does, and release 0.2.1.

## Verify release files

```sh
BASE=https://github.com/getminibrain/minibrain/releases/download/v0.2.1
curl -fsSL -O "$BASE/SHA256SUMS" -O "$BASE/SHA256SUMS.sigstore.json" -O "$BASE/minibrain-0.2.1-py3-none-any.whl"
cosign verify-blob --bundle SHA256SUMS.sigstore.json \
  --certificate-identity https://github.com/getminibrain/minibrain/.github/workflows/release.yml@refs/tags/v0.2.1 \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com SHA256SUMS
sha256sum --check --ignore-missing SHA256SUMS
```

cosign prints `Verified OK`, and `sha256sum` prints `minibrain-0.2.1-py3-none-any.whl: OK`.

- The signed `SHA256SUMS` covers every file of the release. On macOS, use
  `shasum -a 256 --check --ignore-missing SHA256SUMS`.
- Each file has its own bundle too: `cosign verify-blob --bundle minibrain-0.2.1-py3-none-any.whl.sigstore.json`
  with the same flags and the file.
- `sha256sum --check` alone proves the download matches the release's checksums, not that the release came from the
  workflow.
- The [installer](installer.md) runs the signature check itself when cosign is installed.
- `getminibrain.com/install.sh` serves the latest release's own `install.sh`, which the signed `SHA256SUMS` lists. To
  check the installer before it runs, add `-O "$BASE/install.sh"` to the download above.
- `minibrain upgrade` runs the installer of the release it installs only once it matches that release's `SHA256SUMS`,
  and with cosign installed only once the signature on `SHA256SUMS` checks out
  ([minibrain upgrade](../reference/cli.md#minibrain-upgrade)).

## Verify images

```sh
cosign verify \
  --certificate-identity https://github.com/getminibrain/minibrain/.github/workflows/release.yml@refs/tags/v0.2.1 \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com ghcr.io/getminibrain/minibrain:0.2.1
cosign verify-attestation --type cyclonedx \
  --certificate-identity https://github.com/getminibrain/minibrain/.github/workflows/release.yml@refs/tags/v0.2.1 \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com ghcr.io/getminibrain/minibrain:0.2.1 > /dev/null
```

- Each index (`0.2.1`, `0.2.1-cuda`) and each per-architecture image is signed, so a digest verifies too:
  `ghcr.io/getminibrain/minibrain@sha256:…`.
- `latest` and `cuda` move between releases. To accept any release tag, replace `--certificate-identity` with:

  ```sh
  --certificate-identity-regexp '^https://github\.com/getminibrain/minibrain/\.github/workflows/release\.yml@refs/tags/v'
  ```

- Each index carries the Python and web SBOMs, and each per-architecture image its own SBOM with the operating system
  packages. The same SBOMs are release files ([Supply chain](../operate/supply-chain.md)).

## Verify the wheel from PyPI

The release workflow uploads the wheel and the sdist to PyPI with Trusted Publishing, each with an attestation signed
the same way. [pypi-attestations](https://github.com/trailofbits/pypi-attestations) downloads a file and its
attestation and checks that minibrain's repository published it:

```sh
uvx pypi-attestations verify pypi --repository https://github.com/getminibrain/minibrain \
  pypi:minibrain-0.2.1-py3-none-any.whl
uvx pypi-attestations verify pypi --repository https://github.com/getminibrain/minibrain \
  pypi:minibrain-0.2.1.tar.gz
```

They are the same files as on GitHub Releases, so a wheel from PyPI (`pip download --no-deps minibrain==0.2.1`) also
matches its line in the signed `SHA256SUMS`.

## Check build provenance

GitHub's attestations record the commit and the workflow run that built each file and image (SLSA build provenance):

```sh
gh attestation verify minibrain-0.2.1-py3-none-any.whl --repo getminibrain/minibrain \
  --signer-workflow getminibrain/minibrain/.github/workflows/release.yml
gh attestation verify oci://ghcr.io/getminibrain/minibrain@sha256:<digest> --repo getminibrain/minibrain \
  --signer-workflow getminibrain/minibrain/.github/workflows/release.yml
```

`--signer-workflow` accepts only the release workflow, not any workflow in the repository. Check the image by the
digest `cosign verify` printed (`docker-manifest-digest`), so every check is of the same image even if the tag moves.

## What a release carries

| Where | What |
|---|---|
| [GitHub Releases](https://github.com/getminibrain/minibrain/releases) | The wheel, the sdist, the SBOMs, the image vulnerability reports, the third-party notices, `install.sh`, `SHA256SUMS`, and a Sigstore bundle beside each file (`<file>.sigstore.json`) |
| `ghcr.io/getminibrain/minibrain` | Each image with its signature and SBOM attestations |
| [PyPI](https://pypi.org/project/minibrain/) | The same wheel and sdist, each with a PyPI attestation |

All are signed keyless by the release workflow at the release's tag, with a short-lived certificate recorded in
Sigstore's public transparency log. A valid signature names:

| Flag | Value |
|---|---|
| `--certificate-identity` | `https://github.com/getminibrain/minibrain/.github/workflows/release.yml@refs/tags/v0.2.1`, with the release's tag |
| `--certificate-oidc-issuer` | `https://token.actions.githubusercontent.com` |

## Verify without network access

Each bundle carries the signature, the certificate, the transparency log's inclusion proof and a signed timestamp, so
verifying needs no network once the verifier has Sigstore's trusted root:
[Air-gapped installs](air-gapped.md#verify-without-network-access).

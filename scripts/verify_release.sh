#!/usr/bin/env bash
set -euo pipefail

readonly REPO="getminibrain/minibrain"
readonly IMAGE="ghcr.io/getminibrain/minibrain"
readonly ISSUER="https://token.actions.githubusercontent.com"
readonly WORKFLOW="getminibrain/minibrain/.github/workflows/release.yml"
readonly FILES=(
  "minibrain-python.cdx.json"
  "minibrain-web.cdx.json"
  "minibrain-image-cpu-amd64.cdx.json"
  "minibrain-image-cpu-arm64.cdx.json"
  "minibrain-image-cuda-amd64.cdx.json"
  "minibrain-image-cuda-arm64.cdx.json"
  "THIRD_PARTY_NOTICES.md"
  "install.sh"
)

usage() {
  cat >&2 <<'EOF'
Usage: verify_release.sh <version>

Checks a published release the way a user does, with the commands of docs/install/verify-release.md: the signed
SHA256SUMS and every file's bundle, both images with their SBOM attestations, the build provenance, and the wheel and
sdist on PyPI with their attestations and the same SHA-256 as the release. Needs cosign, gh, uv and curl.
EOF
  exit 2
}

listed_sum() {
  awk -v name="$1" '$2 == name { print $1; exit }' "$2"
}

checksums() {
  if command -v sha256sum >/dev/null; then
    sha256sum "$@"
  else
    shasum -a 256 "$@"
  fi
}

check_files() {
  local version=$1 base=$2 name
  local wheel="minibrain-${version}-py3-none-any.whl" sdist="minibrain-${version}.tar.gz"
  gh release download "v${version}" --repo "${REPO}" --dir files
  cd files
  cosign verify-blob --bundle SHA256SUMS.sigstore.json "${flags[@]}" SHA256SUMS
  checksums --check --strict SHA256SUMS
  for name in "${wheel}" "${sdist}" "${FILES[@]}"; do
    [[ -n "$(listed_sum "${name}" SHA256SUMS)" ]] || { echo "SHA256SUMS does not list ${name}" >&2; return 1; }
  done
  while read -r _ name; do
    cosign verify-blob --bundle "${name}.sigstore.json" "${flags[@]}" "${name}"
    gh attestation verify "${name}" --repo "${REPO}" --signer-workflow "${WORKFLOW}" >/dev/null
  done < SHA256SUMS
  echo "Verified every file of ${base}, its bundle and its provenance"
  cd ..
}

check_images() {
  local version=$1 tag
  local digest pinned
  for tag in "${version}" "${version}-cuda"; do
    digest=$(cosign verify "${flags[@]}" "${IMAGE}:${tag}" | grep -o '"docker-manifest-digest":"sha256:[0-9a-f]*"' | head -n 1 | cut -d'"' -f4)
    [[ -n "${digest}" ]] || { echo "cosign named no digest for ${IMAGE}:${tag}" >&2; return 1; }
    pinned="${IMAGE}@${digest}"
    cosign verify "${flags[@]}" "${pinned}" >/dev/null
    cosign verify-attestation --type cyclonedx "${flags[@]}" "${pinned}" >/dev/null
    gh attestation verify "oci://${pinned}" --repo "${REPO}" --signer-workflow "${WORKFLOW}" >/dev/null
    echo "Verified ${IMAGE}:${tag} (${digest}), its SBOM attestation and its provenance"
  done
}

check_pypi() {
  local version=$1 name sum listing
  listing=$(curl -fsSL "https://pypi.org/pypi/minibrain/${version}/json")
  for name in "minibrain-${version}-py3-none-any.whl" "minibrain-${version}.tar.gz"; do
    uvx pypi-attestations verify pypi --repository "https://github.com/${REPO}" "pypi:${name}"
    sum=$(listed_sum "${name}" files/SHA256SUMS)
    [[ "${sum}" =~ ^[0-9a-f]{64}$ ]] || { echo "SHA256SUMS does not list ${name}" >&2; return 1; }
    grep -q "\"sha256\": *\"${sum}\"" <<<"${listing}" || { echo "PyPI's ${name} is not the release's" >&2; return 1; }
    echo "Verified ${name} on PyPI: attested by the release workflow, the same file as the release's"
  done
}

main() {
  [[ $# -eq 1 ]] || usage
  local version=$1
  local base="https://github.com/${REPO}/releases/tag/v${version}"
  flags=(
    --certificate-identity "https://github.com/${REPO}/.github/workflows/release.yml@refs/tags/v${version}"
    --certificate-oidc-issuer "${ISSUER}"
  )
  work=$(mktemp -d)
  trap 'rm -rf "${work}"' EXIT
  cd "${work}"
  check_files "${version}" "${base}"
  check_images "${version}"
  check_pypi "${version}"
  echo "minibrain ${version}: every file, image and PyPI upload is signed and checks out"
}

flags=()
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi

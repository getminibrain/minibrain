import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "verify_release.sh"
BASH = shutil.which("bash") or "/bin/bash"
DIGEST = "sha256:" + "b" * 64
IMAGE = "ghcr.io/getminibrain/minibrain"
FAKES = (
    'gh() { printf "gh %s\\n" "$*" >&2; }\n'
    'cosign() { printf "cosign %s\\n" "$*" >&2; if [ "$1" = verify ]; then '
    f"printf '%s' '\"docker-manifest-digest\":\"{DIGEST}\"'; fi; }}\n"
)


def sourced(tmp_path: Path, commands: str) -> subprocess.CompletedProcess[str]:
    script = tmp_path / "run.sh"
    script.write_text(f"set -euo pipefail\nsource {SCRIPT}\n{FAKES}{commands}\n")
    return subprocess.run([BASH, str(script)], capture_output=True, text=True, check=False, cwd=tmp_path)


@pytest.mark.skipif(os.name != "posix", reason="the script is bash")
def test_a_name_is_listed_only_when_it_matches_exactly(tmp_path: Path) -> None:
    (tmp_path / "SHA256SUMS").write_text(f"{'a' * 64}  minibrain-1.0.0-py3-none-anyXwhl\n")
    done = sourced(tmp_path, 'printf "[%s]" "$(listed_sum minibrain-1.0.0-py3-none-any.whl SHA256SUMS)"')
    assert done.stdout == "[]", done.stderr


@pytest.mark.skipif(os.name != "posix", reason="the script is bash")
def test_images_are_checked_by_digest_and_their_provenance_by_the_release_workflow(tmp_path: Path) -> None:
    done = sourced(tmp_path, "flags=(--x)\ncheck_images 1.0.0")
    assert done.returncode == 0, done.stderr
    workflow = "--signer-workflow getminibrain/minibrain/.github/workflows/release.yml"
    assert f"gh attestation verify oci://{IMAGE}@{DIGEST} --repo getminibrain/minibrain {workflow}" in done.stderr
    assert f"cosign verify-attestation --type cyclonedx --x {IMAGE}@{DIGEST}" in done.stderr
    assert f"--x {IMAGE}:1.0.0-cuda" in done.stderr

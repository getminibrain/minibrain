from pathlib import Path
from typing import Any

import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"


def steps(workflow: str) -> list[tuple[str, dict[str, Any]]]:
    jobs = yaml.safe_load((WORKFLOWS / workflow).read_text())["jobs"]
    return [(name, step) for name, job in jobs.items() for step in job.get("steps", [])]


def test_the_release_cleans_the_build_cache_once_per_run_for_its_own_owner() -> None:
    cleanups = [(job, step) for job, step in steps("release.yml") if "build cache" in str(step.get("name", ""))]
    assert [job for job, _ in cleanups] == ["image-tags"]
    script = cleanups[0][1]["run"]
    assert "/orgs/getminibrain/" not in script and "${OWNER}" in script


def test_tools_run_as_root_in_ci_are_installed_by_hash() -> None:
    for _, step in steps("ci.yml"):
        script = str(step.get("run", ""))
        if "sudo" in script and "py-spy" in script:
            assert "--require-hashes" in script and "uv tool install" not in script

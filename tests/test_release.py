import datetime
import json
import re
from pathlib import Path

import pytest
import yaml

from scripts.release import EXAMPLES, MIGRATIONS, UPGRADE_TEST, ReleaseError, bump, main, mismatches, upgrade_test
from scripts.release_notes import git
from tests.test_release_notes import IDENTITY

DAY = datetime.date(2026, 12, 4)
OPENAPI = {"openapi": "3.1.0", "info": {"title": "minibrain", "version": "0.2.0rc1"}, "paths": {}}
FILES = {
    "pyproject.toml": '[project]\nname = "minibrain"\nversion = "0.2.0rc1"\n',
    "uv.lock": 'version = 1\n\n[[package]]\nname = "minibrain"\nversion = "0.2.0rc1"\nsource = { editable = "." }\n',
    "deploy/helm/minibrain/Chart.yaml": 'apiVersion: v2\nname: minibrain\nversion: 0.2.0-rc1\nappVersion: "0.2.0rc1"\n',
    "deploy/helm/minibrain/values-airgapped.yaml": "image:\n  registry: registry.internal\n  tag: 0.2.0rc1-cuda\n",
    "deploy/compose/compose.yaml": (
        "x-minibrain: &minibrain\n  image: ${MINIBRAIN_IMAGE:-ghcr.io/getminibrain/minibrain:0.2.0rc1-cuda}\n"
    ),
    "deploy/compose/.env.example": "MINIBRAIN_IMAGE=ghcr.io/getminibrain/minibrain:0.2.0rc1-cuda\n",
    "web/openapi.json": json.dumps(OPENAPI, indent=2) + "\n",
    "CHANGELOG.md": "# Changelog\n\n## Unreleased\n\n- tool calling\n\n## 0.1.2 - 2026-11-20\n\n- fixes\n",
    UPGRADE_TEST: 'PREVIOUS = Release("0.1.2", "0002")\n',
    f"{MIGRATIONS}/0001_baseline.py": "",
    f"{MIGRATIONS}/0002_audit.py": "",
}
EXAMPLE = "minibrain v0.1.2 · main, not 0.1.20, 10.1.2 or 0.1.2rc1\n"


def tag(root: Path, version: str) -> None:
    git("add", "--all", cwd=root)
    git("commit", "--quiet", "-m", f"chore(release): v{version}", cwd=root)
    git("tag", f"v{version}", cwd=root)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name, value in IDENTITY.items():
        monkeypatch.setenv(name, value)
    for path, text in {**FILES, **dict.fromkeys(EXAMPLES, EXAMPLE)}.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    git("init", "--quiet", "--initial-branch", "main", cwd=tmp_path)
    tag(tmp_path, "0.1.2")
    (tmp_path / MIGRATIONS / "0003_jobs.py").write_text("")
    return tmp_path


def test_the_repository_versions_agree() -> None:
    assert mismatches() == []


def test_a_stable_bump_pins_every_place_cuts_the_changelog_and_refreshes_examples(project: Path) -> None:
    assert mismatches(project) == []
    bump(project, "0.2.0", DAY)

    chart = yaml.safe_load((project / "deploy/helm/minibrain/Chart.yaml").read_text())
    assert (chart["version"], chart["appVersion"]) == ("0.2.0", "0.2.0")
    assert yaml.safe_load((project / "deploy/helm/minibrain/values-airgapped.yaml").read_text())["image"] == {
        "registry": "registry.internal",
        "tag": "0.2.0-cuda",
    }
    assert "minibrain:0.2.0-cuda}" in (project / "deploy/compose/compose.yaml").read_text()
    assert (project / "deploy/compose/.env.example").read_text().endswith(":0.2.0-cuda\n")
    assert json.loads((project / "web/openapi.json").read_text())["info"]["version"] == "0.2.0"
    assert (project / "web/openapi.json").read_text() == FILES["web/openapi.json"].replace("0.2.0rc1", "0.2.0")
    assert 'version = "0.2.0"\n' in (project / "uv.lock").read_text()
    changelog = (project / "CHANGELOG.md").read_text()
    assert "## Unreleased" not in changelog
    released = "## [0.2.0](https://github.com/getminibrain/minibrain/releases/tag/v0.2.0) - 2026-12-04"
    assert f"{released}\n\n- tool calling\n\n## 0.1.2" in changelog
    assert upgrade_test(project) == ("0.1.2", "0002")
    assert (project / EXAMPLES[0]).read_text() == "minibrain v0.2.0 · main, not 0.1.20, 10.1.2 or 0.1.2rc1\n"
    assert mismatches(project) == []


def test_a_prerelease_after_a_stable_one_starts_the_upgrade_test_from_it(project: Path) -> None:
    bump(project, "0.2.0", DAY)
    tag(project, "0.2.0")
    changelog = project / "CHANGELOG.md"
    changelog.write_text(changelog.read_text().replace("\n## [0.2.0]", "\n## Unreleased\n\n- labels\n\n## [0.2.0]", 1))
    assert mismatches(project) == []

    (project / MIGRATIONS / "0004_labels.py").write_text("")
    bump(project, "0.3.0rc1", DAY)
    assert yaml.safe_load((project / "deploy/helm/minibrain/Chart.yaml").read_text())["version"] == "0.3.0-rc1"
    assert "## Unreleased\n\n- labels" in changelog.read_text()
    assert upgrade_test(project) == ("0.2.0", "0003")
    assert (project / EXAMPLES[0]).read_text().startswith("minibrain v0.2.0 · main")
    assert mismatches(project) == []


def test_a_release_with_no_new_migration_keeps_the_upgrade_test_on_the_last_older_schema(project: Path) -> None:
    bump(project, "0.2.0", DAY)
    tag(project, "0.2.0")
    changelog = project / "CHANGELOG.md"
    changelog.write_text(changelog.read_text().replace("\n## [0.2.0]", "\n## Unreleased\n\n- labels\n\n## [0.2.0]", 1))

    bump(project, "0.2.1rc1", DAY)
    assert upgrade_test(project) == ("0.1.2", "0002")
    assert mismatches(project) == []

    (project / MIGRATIONS / "0004_labels.py").write_text("")
    stale = f"{UPGRADE_TEST}: PREVIOUS names 0.1.2; start it from 0.2.0 (upgrade-from 0.2.0)"
    assert mismatches(project) == [stale]
    git("tag", "--delete", "v0.2.0", cwd=project)
    assert mismatches(project) == []


def test_a_bump_refuses_what_cannot_be_released(project: Path) -> None:
    with pytest.raises(ReleaseError, match="not a release version"):
        bump(project, "0.3.0.dev1", DAY)
    with pytest.raises(ReleaseError, match=re.escape("older than 0.2.0rc1")):
        bump(project, "0.1.9", DAY)
    with pytest.raises(ReleaseError, match=re.escape("older than 0.1.2, released 2026-11-20")):
        bump(project, "0.2.0", datetime.date(2026, 11, 1))
    (project / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n\n## 0.1.2 - 2026-11-20\n\n- fixes\n")
    with pytest.raises(ReleaseError, match="nothing under '## Unreleased'"):
        bump(project, "0.2.0", DAY)
    with pytest.raises(ReleaseError, match="a pre-release shows it"):
        bump(project, "0.2.0rc2", DAY)


def test_the_check_names_each_place_that_disagrees(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    chart = project / "deploy/helm/minibrain/Chart.yaml"
    chart.write_text(chart.read_text().replace('appVersion: "0.2.0rc1"', 'appVersion: "0.1.2"'))
    (project / UPGRADE_TEST).write_text('PREVIOUS = Release("0.1.1", "0009")\n')
    (project / "pyproject.toml").write_text(FILES["pyproject.toml"].replace("0.2.0rc1", "0.2.0"))
    assert main(["--root", str(project), "check"]) == 1
    told = capsys.readouterr().err.splitlines()
    assert "deploy/helm/minibrain/Chart.yaml: 0.2.0-rc1, expected 0.2.0" in told
    assert "deploy/helm/minibrain/Chart.yaml: 0.1.2, expected 0.2.0" in told
    assert "web/openapi.json: 0.2.0rc1, expected 0.2.0" in told
    assert "CHANGELOG.md has no '## 0.2.0 - YYYY-MM-DD' entry: write one before releasing" in told
    assert f"{UPGRADE_TEST}: PREVIOUS names 0.1.1, which is not a stable release in CHANGELOG.md" in told
    assert f"{UPGRADE_TEST}: PREVIOUS names revision 0009, which is not in {MIGRATIONS}" in told


def test_the_upgrade_test_moves_only_to_a_tagged_stable_release(project: Path) -> None:
    assert main(["--root", str(project), "upgrade-from", "0.1.2"]) == 0
    assert upgrade_test(project) == ("0.1.2", "0002")
    assert main(["--root", str(project), "upgrade-from", "0.2.0rc1"]) == 1
    assert main(["--root", str(project), "upgrade-from", "0.2.0"]) == 1
    assert upgrade_test(project) == ("0.1.2", "0002")

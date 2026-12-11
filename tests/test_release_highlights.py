import datetime
from pathlib import Path
from typing import Any, cast

import pytest

import hatch_build
from minibrain.api import whats_new
from minibrain.changelog import Highlight, Screenshot, release, running_release, screenshot_file
from scripts import release_notes
from scripts.release import ReleaseError, bump
from scripts.release_notes import (
    BREAKING,
    CHANGELOG,
    HIGHLIGHTS,
    Change,
    check,
    draft,
    entry_problems,
    git,
    main,
    releases,
    render,
)
from tests.conftest import Harness
from tests.test_release import project as project
from tests.test_release_notes import IDENTITY

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "changelog_highlights.md"
LINK = "https://github.com/getminibrain/minibrain/releases/tag/v0.3.0"
SCREENSHOTS = "docs/assets/screenshots"
ADDRESS = "/api/system/whats-new/screenshots"
WEBP = b"RIFF....WEBP"


@pytest.fixture
def changelog(tmp_path: Path) -> Path:
    screenshots = tmp_path / SCREENSHOTS
    screenshots.mkdir(parents=True)
    for name in ("index-light.webp", "index-dark.webp"):
        (screenshots / name).write_bytes(WEBP)
    found = tmp_path / "CHANGELOG.md"
    found.write_text(FIXTURE.read_text())
    return found


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name, value in IDENTITY.items():
        monkeypatch.setenv(name, value)
    git("init", "--quiet", "--initial-branch", "main", cwd=tmp_path)
    return tmp_path


def commit(repo: Path, subject: str, body: str = "") -> str:
    git("commit", "--quiet", "--allow-empty", "-m", subject, *(["-m", body] if body else []), cwd=repo)
    return git("rev-parse", "--short", "HEAD", cwd=repo).strip()


def unreleased_changelog(repo: Path, *sections: str) -> Path:
    found = repo / "CHANGELOG.md"
    found.write_text("\n\n".join(["# Changelog", "## Unreleased", *sections]) + "\n")
    return found


def test_highlights_carry_a_title_a_sentence_and_a_screenshot_in_both_themes(changelog: Path) -> None:
    found = release(changelog.read_text(), "0.3.0")
    assert found is not None
    assert found.date == datetime.date(2026, 12, 10)
    assert found.summary is None
    assert found.highlights == [
        Highlight(
            title="Answers from your documents",
            text="An index answers with citations, scored on its sources.",
            screenshot=Screenshot(light="index-light.webp", dark="index-dark.webp", alt="The index page"),
        ),
        Highlight(title="Drive it from your agent", text="The MCP server adds and trains models."),
    ]
    assert found.counts == {"Added": 2, "Fixed": 1, "Breaking changes": 1}
    older = release(changelog.read_text(), "0.2.0")
    assert older is not None
    assert (older.highlights, older.counts) == ([Highlight(title=None, text="Older")], {})


def test_whats_new_sends_highlight_cards_with_screenshot_addresses_and_the_other_counts(
    harness: Harness, changelog: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(whats_new, "library_version", lambda name: "0.3.0")
    monkeypatch.setattr(whats_new, "running_release", lambda version: running_release(version, changelog))
    monkeypatch.setattr(whats_new, "screenshot_file", lambda name: screenshot_file(name, changelog))
    found = harness.person(None, "nobody@example.com").get("/api/system/whats-new")
    assert found.status_code == 200, found.text
    body = found.json()
    assert body["highlights"][0] == {
        "title": "Answers from your documents",
        "text": "An index answers with citations, scored on its sources.",
        "screenshot": {
            "light": f"{ADDRESS}/index-light.webp",
            "dark": f"{ADDRESS}/index-dark.webp",
            "alt": "The index page",
        },
    }
    assert body["highlights"][1]["screenshot"] is None
    assert body["sections"] == [
        {"section": "Added", "count": 2},
        {"section": "Fixed", "count": 1},
        {"section": "Breaking changes", "count": 1},
    ]

    served = harness.client.get(f"{ADDRESS}/index-dark.webp")
    assert (served.status_code, served.content) == (200, WEBP)
    assert harness.client.get(f"{ADDRESS}/missing-light.webp").status_code == 404
    assert harness.client.get(f"{ADDRESS}/..%2Fpyproject.toml").status_code == 404


def test_a_screenshot_is_served_only_by_a_plain_name(changelog: Path) -> None:
    assert screenshot_file("index-light.webp", changelog) == changelog.parent / SCREENSHOTS / "index-light.webp"
    for name in ("../CHANGELOG.md", "index-light.svg", "Index-light.webp", ".hidden.webp", "missing-light.webp"):
        assert screenshot_file(name, changelog) is None


def test_a_draft_groups_the_commits_since_the_last_stable_tag_with_linked_hashes(repo: Path) -> None:
    commit(repo, "feat: first")
    git("tag", "v0.1.0", cwd=repo)
    commit(repo, "feat: in the pre-release")
    git("tag", "v0.2.0rc1", cwd=repo)
    feature = commit(repo, "feat(index): citations name the page")
    fix = commit(repo, "fix(data): a scrub keeps nothing it did not read")
    breaking = commit(repo, "refactor(api)!: drop GET /api/settings")
    hardening = commit(repo, "fix(security): engines stay inside their paths")
    commit(repo, "fix(e2e): the browser test waits for the dialog")
    commit(repo, "docs: a guide")

    since = release_notes.previous_tag("HEAD", repo, stable=True)
    assert since == "v0.1.0"
    text = draft(release_notes.changes("HEAD", since, repo), since, "o/m")
    sections = [line for line in text.splitlines() if line.startswith("### ")]
    assert sections == [f"### {HIGHLIGHTS}", "### Added", "### Fixed", f"### {BREAKING}", "### Security"]
    assert f"- **index:** citations name the page ([{feature}](https://github.com/o/m/commit/{feature}))" in text
    assert f"- **data:** a scrub keeps nothing it did not read ([{fix}](https://github.com/o/m/commit/{fix}))" in text
    assert f"([{breaking}](https://github.com/o/m/commit/{breaking}))" in text.split(f"### {BREAKING}")[1]
    assert f"([{hardening}](https://github.com/o/m/commit/{hardening}))" in text.split("### Security")[1]
    assert "in the pre-release" in text
    assert "the browser test waits for the dialog" not in text
    assert text.rstrip().endswith("7 commits since v0.1.0; the 2 that users do not see are left out.")


def test_a_stable_release_needs_added_fixed_and_breaking_changes_when_commits_bring_them(repo: Path) -> None:
    changelog = unreleased_changelog(repo, f"### {HIGHLIGHTS}", "- **A.** a\n- **B.** b")
    commit(repo, "feat: first")
    git("tag", "v0.1.0", cwd=repo)
    commit(repo, "feat(index): citations")
    commit(repo, "fix(api)!: one name for every route", "BREAKING CHANGE: routes renamed")
    problems = check("0.2.0", "HEAD", changelog, cwd=repo)
    assert len(problems) == 2
    assert problems[0].startswith("1 commits since v0.1.0 belong under '### Added', missing: ")
    assert problems[1].startswith(f"1 commits since v0.1.0 belong under '### {BREAKING}', missing: ")
    assert check("0.2.0rc1", "HEAD", changelog, cwd=repo) == []

    highlights = [f"### {HIGHLIGHTS}", "- **A.** a\n- **B.** b"]
    unreleased_changelog(repo, *highlights, "### Added", "- **I.** a", f"### {BREAKING}", "- **R.** b")
    assert check("0.2.0", "HEAD", changelog, cwd=repo) == []


def test_the_check_command_fails_a_stable_release_and_passes_a_prerelease(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    changelog = str(unreleased_changelog(repo, "- a fix"))
    monkeypatch.setattr(release_notes, "previous_tag", lambda ref, cwd, stable=False: None)
    monkeypatch.setattr(release_notes, "changes", lambda ref, since, cwd: [Change("a1", "Fixes", None, "a fix")])
    assert main(["check", "--version", "0.2.0", "--changelog", changelog]) == 1
    assert "belong under '### Fixed'" in capsys.readouterr().err
    assert main(["check", "--version", "0.2.0rc1", "--changelog", changelog]) == 0
    assert "pre-release" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["check"])


def test_an_entry_names_its_github_release_and_holds_two_to_five_highlights_with_both_screenshots(
    changelog: Path,
) -> None:
    assert entry_problems("0.3.0", changelog.read_text(), changelog.parent) == []
    unlinked = changelog.read_text().replace(f"## [0.3.0]({LINK})", "## 0.3.0")
    assert entry_problems("0.3.0", unlinked, changelog.parent) == [
        f"'## 0.3.0' should link its GitHub release: ## [0.3.0]({LINK}) - 2026-12-10"
    ]
    (changelog.parent / SCREENSHOTS / "index-dark.webp").unlink()
    crowded = changelog.read_text().replace("### Added", "### Data")
    crowded = crowded.replace("- **Drive it", "- **C.** c\n- **D.** d\n- **E.** e\n- **F.** f\n- **Drive it")
    assert entry_problems("0.3.0", crowded, changelog.parent) == [
        "'## 0.3.0' has '### Data': use Highlights, Added, Changed, Fixed, Breaking changes, Security",
        "'## 0.3.0' has 6 highlights: write 2 to 5",
        f"{SCREENSHOTS}/index-dark.webp is not in the repository",
    ]


def test_release_notes_point_screenshots_at_the_tag_and_headings_link_their_release() -> None:
    found = releases(FIXTURE.read_text())
    assert [(entry.version, entry.link) for entry in found] == [("0.3.0", LINK), ("0.2.0", None)]
    notes = render([], version="0.3.0", since="v0.2.0", repo="o/m", image="i", notes=found[0].notes)
    raw = f"https://raw.githubusercontent.com/o/m/v0.3.0/{SCREENSHOTS}"
    assert f'srcset="{raw}/index-dark.webp"' in notes
    assert f'src="{raw}/index-light.webp"' in notes
    assert 'src="docs/' not in notes


def test_a_stable_bump_refuses_a_changelog_that_misses_a_kind_of_change(project: Path) -> None:
    git("commit", "--quiet", "--allow-empty", "-m", "fix(web): wrap header actions", cwd=project)
    with pytest.raises(ReleaseError, match=r"belong under '### Fixed'"):
        bump(project, "0.2.0", datetime.date(2026, 12, 4))
    assert "## Unreleased" in (project / "CHANGELOG.md").read_text()


def test_the_wheel_carries_the_screenshots_the_changelog_shows(tmp_path: Path) -> None:
    (tmp_path / "PKG-INFO").write_text("Name: minibrain\n")
    (tmp_path / "web" / "dist").mkdir(parents=True)
    (tmp_path / "web" / "dist" / "index.html").write_text("<html></html>")
    (tmp_path / "THIRD_PARTY_NOTICES.md").write_text("# Third-party notices\n")
    (tmp_path / "CHANGELOG.md").write_text(FIXTURE.read_text())
    hook = hatch_build.CustomBuildHook(
        str(tmp_path), {}, cast(Any, None), cast(Any, None), str(tmp_path / "dist"), "wheel"
    )
    with pytest.raises(RuntimeError, match="not in the repository"):
        hook.initialize("standard", {"force_include": {}})
    screenshots = tmp_path / SCREENSHOTS
    screenshots.mkdir(parents=True)
    for name in ("index-light.webp", "index-dark.webp", "unused-light.webp"):
        (screenshots / name).write_bytes(WEBP)
    build_data: dict[str, Any] = {"force_include": {}}
    hook.initialize("standard", build_data)
    packaged = {target for target in build_data["force_include"].values() if "screenshots" in target}
    assert packaged == {f"minibrain/{SCREENSHOTS}/index-dark.webp", f"minibrain/{SCREENSHOTS}/index-light.webp"}


def test_the_repository_changelog_is_ready_for_its_next_stable_release() -> None:
    assert entry_problems("0.2.0", CHANGELOG.read_text(), CHANGELOG.parent) == []
    upcoming = running_release("0.2.0rc1", CHANGELOG)
    assert upcoming is not None
    assert 2 <= len(upcoming.highlights) <= 5
    assert all(highlight.title for highlight in upcoming.highlights)
    pictured = [highlight.screenshot for highlight in upcoming.highlights if highlight.screenshot is not None]
    assert pictured
    for picture in pictured:
        assert screenshot_file(picture.light, CHANGELOG) is not None
        assert screenshot_file(picture.dark, CHANGELOG) is not None

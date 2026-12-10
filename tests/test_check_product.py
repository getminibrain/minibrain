from pathlib import Path

from scripts.check_product import (
    AREAS,
    DOCS,
    INVENTORY,
    ROOT,
    Surface,
    anchors,
    check,
    cli_commands,
    frontmatter_problems,
    link_problems,
    suite_files,
    surface,
    website_problems,
)

SURFACE = Surface(
    routes=frozenset({"GET /api/datasets", "POST /api/datasets/{slug}/versions", "POST /v1/chat/completions"}),
    commands=frozenset({"minibrain serve", "minibrain keys rotate"}),
    sections=frozenset({"data", "auth"}),
    policies=frozenset({"network"}),
    roadmap=frozenset({"Recipes", "Retrieval"}),
    docs={
        "build/data.md": frozenset({"dataset-versions", "splits"}),
        "api/overview.md": frozenset({"base-url"}),
        "internal.md": frozenset({"database"}),
    },
    tests={
        "tests/test_datasets.py": frozenset({"test_versions_are_saved", "test_splits"}),
        "tests/test_gateway.py": frozenset({"test_chat"}),
        "web/e2e/core-journey.spec.ts": frozenset(),
    },
)

DATA = """\
- **Dataset versions** · shipped · product, ml
  Train on exactly the rows you checked.
  API: GET /api/datasets, POST /api/datasets/{slug}/versions · Config: data.row_limit · Docs: build/data.md#splits \
· Tests: tests/test_datasets.py::test_versions_are_saved, tests/test_datasets.py::test_splits
- **Recipes** · planned · product
  Start a model from a worked use case.
  Roadmap: Recipes
"""
SERVING = (
    "- **Gateway** · shipped · engineer\n"
    "  Call any model through one OpenAI-compatible endpoint.\n"
    "  API: POST /v1/chat/completions · CLI: minibrain serve, minibrain keys rotate · Config: auth.oidc"
    " · Policy: network · Docs: api/overview.md · Tests: tests/test_gateway.py\n"
)
USE_CASES = "- **Ticket routing** · planned · uses: Dataset versions, Recipes\n"


def inventory(sections: dict[str, str] | None = None) -> str:
    bodies = {"Data": DATA, "Serving": SERVING, "Use cases": USE_CASES} | (sections or {})
    areas = "\n".join(f"## {area}\n{bodies.get(area, '')}" for area in AREAS)
    return f"# Product\n\nUsers: product, engineer, ml\nPrinciples: any size\n\n{areas}"


def test_the_inventory_covers_the_product() -> None:
    assert check((ROOT / INVENTORY).read_text(), surface(ROOT)) == []


def test_docs_holds_only_the_website() -> None:
    assert website_problems(ROOT / DOCS) == []


def test_docs_pages_have_a_title_and_description() -> None:
    assert frontmatter_problems(ROOT / DOCS) == []


def test_docs_links_reach_a_page_and_its_heading() -> None:
    assert link_problems(ROOT) == []


LINKING_PAGE = [
    "# Data",
    "",
    "## Splits",
    "",
    "[ok](../api/overview.md#base-url) [here](#splits) [gone](#nope)",
    "[missing](missing.md) [repo](../../compose.yaml) [site](https://getminibrain.com/docs/api/overview#base-url)",
    "[site gone](https://getminibrain.com/docs/api/nothing) [reference](https://getminibrain.com/docs/api-reference)",
    "`[code](nowhere.md)` [web](https://example.com/x) [mail](mailto:hello@example.com)",
    "",
    "```md",
    "[fenced](nowhere.md)",
    "```",
    '<img src="../diagrams/none.svg">',
    '<a class="docs-card" href="../api/gone.md">Gone</a>',
]


def test_broken_links_and_headings_fail(tmp_path: Path) -> None:
    files = {
        "docs/build/data.md": "\n".join(LINKING_PAGE),
        "docs/api/overview.md": "\n".join(["# API", "", "## Base URL"]),
        "README.md": "[Docs](https://getminibrain.com/docs) [API](https://getminibrain.com/docs/api/overview#errors)",
        "compose.yaml": "services: {}",
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    assert link_problems(tmp_path) == [
        "docs/build/data.md:5: #nope: build/data.md has no heading for #nope",
        "docs/build/data.md:6: missing.md: no such file",
        "docs/build/data.md:7: https://getminibrain.com/docs/api/nothing: no docs page api/nothing.md",
        "docs/build/data.md:13: ../diagrams/none.svg: no such file",
        "docs/build/data.md:14: ../api/gone.md: no such file",
        "README.md:1: https://getminibrain.com/docs/api/overview#errors: api/overview.md has no heading for #errors",
    ]


def test_frontmatter_the_site_cannot_read_fails(tmp_path: Path) -> None:
    pages = {
        "build/ok.md": '---\ntitle: Data\ndescription: "Sources: files, buckets and databases."\n---\n\n# Data\n',
        "build/colon.md": "---\ntitle: Data\ndescription: Sources: files, buckets and databases.\n---\n",
        "build/bare.md": "# Data\n",
        "build/untitled.md": "---\ndescription: Sources.\n---\n",
        "build/blank.md": '---\ntitle: Data\ndescription: ""\n---\n',
    }
    for name, text in pages.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    assert frontmatter_problems(tmp_path) == [
        "docs/build/bare.md: no frontmatter: open the page with --- title and description ---",
        "docs/build/blank.md: frontmatter needs description",
        "docs/build/colon.md: frontmatter is not YAML (mapping values are not allowed here): "
        "quote a value that holds ': '",
        "docs/build/untitled.md: frontmatter needs title",
    ]


def test_pages_outside_the_published_groups_fail(tmp_path: Path) -> None:
    files = (
        "build/data.md",
        "build/data.webp",
        "assets/evaluation.webp",
        "diagrams/one-machine.svg",
        "grafana/minibrain.json",
        ".DS_Store",
        "product.md",
        "notes/api.md",
        "assets/readme.md",
        "topology.html",
        "drafts/plan.txt",
    )
    for name in files:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x")
    page = "docs/ is the website; put the page under get-started, install, build, api, operate, reference, "
    other = "docs/ is the website; keep files other than pages in assets, diagrams, grafana"
    assert website_problems(tmp_path) == [
        f"docs/assets/readme.md: {page}or in handbook/",
        f"docs/drafts/plan.txt: {other}",
        f"docs/notes/api.md: {page}or in handbook/",
        f"docs/product.md: {page}or in handbook/",
        f"docs/topology.html: {other}",
    ]


def test_a_complete_inventory_passes() -> None:
    assert check(inventory(), SURFACE) == []


def test_every_route_command_section_and_policy_needs_a_feature() -> None:
    serving = (
        "- **Gateway** · shipped · engineer\n  Call any model.\n"
        "  CLI: minibrain serve · Docs: api/overview.md · Tests: tests/test_gateway.py\n"
    )
    assert check(inventory({"Serving": serving}), SURFACE) == [
        "route POST /v1/chat/completions is in no feature",
        "command minibrain keys rotate is in no feature",
        "config section auth is in no feature",
        "policy network is in no feature",
    ]


def test_names_are_unique_and_use_cases_name_features() -> None:
    cases = """\
- **Ticket routing** · planned · uses: Dataset versions, Retrieval index
- **Recipes** · planned · uses: Recipes
"""
    assert check(inventory({"Use cases": cases}), SURFACE) == [
        "37: Recipes is listed twice",
        "36: Ticket routing: uses Retrieval index, which is not a feature",
    ]


def test_features_keep_the_shape() -> None:
    data = """\
- **Dataset versions** · done · admin
  Train on exactly the rows you checked, every time, on every model, in every pool.
  API: GET /api/datasets, POST /api/datasets/{slug}/versions, GET /api/gone · Config: data, nowhere.key
- **Recipes** · planned · product
  Start a model from a worked use case.
  UI: Models
- **Index** · partial · product
  Answer from documents.
  Docs: build/data.md#splits · Tests: tests/test_gateway.py · Roadmap: Indexing
"""
    assert check(inventory({"Data": data}), SURFACE) == [
        "7: Dataset versions: status done is not one of shipped, partial, planned",
        "7: Dataset versions: users admin must come from the Users line",
        "7: Dataset versions: the value line has more than 12 words",
        "10: Recipes: planned features end the where line with Roadmap: <section>",
        "13: Index: Roadmap Indexing is not a ROADMAP.md section",
    ]


def test_shipped_features_name_only_what_exists() -> None:
    data = DATA.replace("GET /api/datasets, ", "GET /api/datasets, GET /api/gone, ").replace("data.row_limit", "nope.x")
    assert check(inventory({"Data": data}), SURFACE) == [
        "7: Dataset versions: API GET /api/gone: no such route",
        "7: Dataset versions: Config nope.x: no such config section",
        "config section data is in no feature",
    ]


def test_shipped_and_partial_features_name_their_docs() -> None:
    data = """\
- **Dataset versions** · shipped · product, ml
  Train on exactly the rows you checked.
  UI: Data · API: GET /api/datasets, POST /api/datasets/{slug}/versions · Config: data.row_limit \
· Tests: tests/test_datasets.py::test_splits
- **Recipes** · partial · product
  Start a model from a worked use case.
  Tests: none (a docs page) · Roadmap: Recipes
- **Splits** · planned · ml
  Hold rows out for scoring.
  Roadmap: Recipes
"""
    hint = "Docs: <page>#<anchor>, or Docs: none (<reason>)"
    assert check(inventory({"Data": data}), SURFACE) == [
        f"7: Dataset versions: shipped features name their docs: {hint}",
        f"10: Recipes: partial features name their docs: {hint}",
    ]


def test_docs_name_a_user_page_and_one_of_its_headings() -> None:
    lines = [
        "build/data.md#splits",
        "api/overview.md",
        "none (internal plumbing)",
        "none",
        "build/gone.md#splits",
        "internal.md#database",
        "build/data.md#gone",
    ]
    data = "".join(
        f"- **Feature {index}** · shipped · ml\n  Hold rows out for scoring.\n"
        f"  Docs: {docs} · Tests: tests/test_gateway.py\n"
        for index, docs in enumerate(lines)
    )
    found = [problem for problem in check(inventory({"Data": data}), SURFACE) if "Docs" in problem]
    assert found == [
        "16: Feature 3: Docs: none needs a reason, as in Docs: none (<reason>)",
        "19: Feature 4: Docs build/gone.md: no such page under docs/",
        "22: Feature 5: Docs internal.md: not a user docs page; name one under "
        "get-started, install, build, api, operate, reference",
        "25: Feature 6: Docs build/data.md#gone: no heading in build/data.md has the anchor #gone",
    ]


def test_anchors_are_github_slugs_of_the_headings() -> None:
    page = """\
# Train a version
## Pause, cancel and retry
### `minibrain serve` options
## PKCS#11 HSM
## Read the [API reference](../api/overview.md)
## Errors
## Errors
```sh
# not a heading
```
"""
    assert anchors(page) == {
        "train-a-version",
        "pause-cancel-and-retry",
        "minibrain-serve-options",
        "pkcs11-hsm",
        "read-the-api-reference",
        "errors",
        "errors-1",
    }


def test_areas_come_in_order() -> None:
    swapped = inventory().replace("## Models", "## Modelz")
    assert check(swapped, SURFACE)[0] == f"areas must be, in order: {', '.join(AREAS)}"


def test_cli_commands_are_the_leaf_subcommands() -> None:
    source = """
import argparse

def main():
    parser = argparse.ArgumentParser(prog="minibrain")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve")
    keys = commands.add_parser("keys")
    actions = keys.add_subparsers(dest="action")
    actions.add_parser("status")
    rotate = actions.add_parser("rotate")
    rotate.add_argument("--retire-now")
"""
    assert cli_commands(source) == {"minibrain serve", "minibrain keys status", "minibrain keys rotate"}


def test_shipped_and_partial_features_name_their_tests() -> None:
    data = """\
- **Dataset versions** · shipped · product, ml
  Train on exactly the rows you checked.
  API: GET /api/datasets, POST /api/datasets/{slug}/versions · Config: data.row_limit · Docs: build/data.md#splits
- **Recipes** · partial · product
  Start a model from a worked use case.
  Docs: build/data.md · Roadmap: Recipes
- **Splits** · planned · ml
  Hold rows out for scoring.
  Roadmap: Recipes
"""
    hint = "Tests: tests/<file>.py::<test>, or Tests: none (<reason>)"
    assert check(inventory({"Data": data}), SURFACE) == [
        f"7: Dataset versions: shipped features name the tests that cover them: {hint}",
        f"10: Recipes: partial features name the tests that cover them: {hint}",
    ]


def test_tests_name_an_existing_file_and_test_function() -> None:
    lines = [
        "tests/test_datasets.py::test_splits, tests/test_gateway.py::test_chat",
        "tests/test_gateway.py",
        "web/e2e/core-journey.spec.ts",
        "none (a docs page, with nothing to run)",
        "none",
        "tests/test_gone.py::test_splits",
        "tests/test_datasets.py::test_gone",
        "tests/test_datasets.py::test_splits, docs/build/data.md",
        "web/e2e/core-journey.spec.ts::test_chat",
    ]
    data = "".join(
        f"- **Feature {index}** · shipped · ml\n  Hold rows out for scoring.\n"
        f"  Docs: build/data.md#splits · Tests: {tests}\n"
        for index, tests in enumerate(lines)
    )
    found = [problem for problem in check(inventory({"Data": data}), SURFACE) if "Tests" in problem]
    assert found == [
        "19: Feature 4: Tests: none needs a reason, as in Tests: none (<reason>)",
        "22: Feature 5: Tests tests/test_gone.py: no such test file; name a file under tests/ or web/e2e/",
        "25: Feature 6: Tests tests/test_datasets.py::test_gone: tests/test_datasets.py has no def test_gone(; "
        "name a test function in that file",
        "28: Feature 7: Tests docs/build/data.md: no such test file; name a file under tests/ or web/e2e/",
        "31: Feature 8: Tests web/e2e/core-journey.spec.ts::test_chat: web/e2e/core-journey.spec.ts has no "
        "def test_chat(; name a test function in that file",
    ]


def test_test_files_list_their_test_functions(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_flow.py").write_text(
        "def helper():\n    pass\n\n\ndef test_one() -> None:\n    pass\n\n\nasync def test_two():\n    pass\n"
    )
    (tmp_path / "tests" / "conftest.py").write_text("def test_not_a_test_file():\n    pass\n")
    (tmp_path / "web" / "e2e").mkdir(parents=True)
    (tmp_path / "web" / "e2e" / "journey.spec.ts").write_text('test("journey", async () => {});\n')
    assert suite_files(tmp_path) == {
        "tests/test_flow.py": frozenset({"test_one", "test_two"}),
        "web/e2e/journey.spec.ts": frozenset(),
    }

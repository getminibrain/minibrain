import ast
import os
import re
import sys
import tempfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parent.parent
INVENTORY = Path("handbook/product.md")
AREAS = (
    "Data",
    "Models",
    "Training",
    "Evaluation",
    "Serving",
    "Improve",
    "Infrastructure",
    "Security",
    "Operations",
    "Settings",
    "Use cases",
)
USE_CASES = "Use cases"
STATUSES = ("shipped", "partial", "planned")
WHERE_KEYS = ("UI", "API", "CLI", "Config", "Policy", "Docs", "Tests", "Roadmap")
ONE_VALUE_KEYS = ("Docs", "Roadmap")
DOCS = Path("docs")
DOC_GROUPS = ("get-started", "install", "guides", "api", "security", "observability", "reference")
DOC_ASSETS = ("assets", "diagrams", "grafana")
MAX_VALUE_WORDS = 12
PUBLIC_PREFIXES = ("/api/", "/v1/")
TEST_FILES = ("tests/**/test_*.py", "web/e2e/*.spec.ts")

BULLET = re.compile(r"^- \*\*(?P<name>[^*]+)\*\* · (?P<status>\S+) · (?P<rest>.+)$")
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")
NO_DOCS = re.compile(r"^none \(.+\)$")
TEST_DEF = re.compile(r"^\s*(?:async\s+)?def (?P<name>test_\w+)\(", re.MULTILINE)
HEADING = re.compile(r"^#{1,6} (?P<title>.+?)(?: #+)?\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
LINK = re.compile(r"\[(?P<text>[^\]]*)\]\([^)]*\)")
NOT_IN_SLUG = re.compile(r"[^\w\- ]")
DOC_LINK = re.compile(r"\]\((?P<target>[^)\s]+)\)|\bsrc=\"(?P<src>[^\"]+)\"")
INLINE_CODE = re.compile(r"`[^`]*`")
URL_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:")
SITE_DOCS = "https://getminibrain.com/docs"
GENERATED_PAGES = ("api-reference", "changelog")
LINKING_FILES = ("README.md", "CONTRIBUTING.md", "SECURITY.md")
PAGE_FIELDS = ("title", "description")
FRONTMATTER = re.compile(r"\A---\n(?P<fields>.*?)\n---\n", re.DOTALL)


@dataclass(frozen=True)
class Surface:
    routes: frozenset[str]
    commands: frozenset[str]
    sections: frozenset[str]
    policies: frozenset[str]
    roadmap: frozenset[str]
    docs: Mapping[str, frozenset[str]]
    tests: Mapping[str, frozenset[str]]


@dataclass
class Feature:
    name: str
    status: str
    rest: str
    area: str
    line: int
    value: str = ""
    where: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Inventory:
    users: list[str] = field(default_factory=list)
    areas: list[str] = field(default_factory=list)
    features: list[Feature] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def items(text: str) -> list[str]:
    return [item.strip() for item in text.split(",") if item.strip()]


def where_of(text: str) -> dict[str, list[str]] | None:
    found: dict[str, list[str]] = {}
    for part in text.split(" · "):
        key, colon, value = part.partition(": ")
        if not colon or key not in WHERE_KEYS or key in found:
            return None
        one = key in ONE_VALUE_KEYS or (key == "Tests" and value.startswith("none"))
        found[key] = [value.strip()] if one else items(value)
    return found


def detail(feature: Feature, text: str, number: int) -> str | None:
    where = where_of(text)
    if not feature.value and where is None:
        feature.value = text
    elif feature.value and not feature.where and where is not None:
        feature.where = where
    else:
        return f"{number}: {feature.name} takes one value line, then one where line"
    return None


def parse(text: str) -> Inventory:
    found = Inventory()
    current: Feature | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        if line.startswith("Users: "):
            found.users = items(line.removeprefix("Users: "))
        elif line.startswith("## "):
            found.areas.append(line.removeprefix("## ").strip())
            current = None
        elif bullet := BULLET.match(line):
            area = found.areas[-1] if found.areas else ""
            current = Feature(bullet["name"].strip(), bullet["status"], bullet["rest"].strip(), area, number)
            found.features.append(current)
        elif line.startswith("  ") and line.strip() and current is not None:
            problem = detail(current, line.strip(), number)
            if problem:
                found.problems.append(problem)
        elif line.strip() and not line.startswith(("# ", "Principles: ")):
            found.problems.append(f"{number}: not a heading, feature, value or where line: {line.strip()}")
    return found


def known_command(entry: str, commands: frozenset[str]) -> bool:
    return any(entry == command or entry.startswith(f"{command} ") for command in commands)


def known_config(entry: str, sections: frozenset[str]) -> bool:
    return entry.split(".")[0] in sections or bool(ENV_NAME.match(entry))


def stale(feature: Feature, surface: Surface) -> Iterator[str]:
    checks = (
        ("API", lambda entry: entry in surface.routes, "no such route"),
        ("CLI", lambda entry: known_command(entry, surface.commands), "no such command"),
        ("Config", lambda entry: known_config(entry, surface.sections), "no such config section"),
        ("Policy", lambda entry: entry in surface.policies, "no such policy"),
    )
    for key, exists, reason in checks:
        for entry in feature.where.get(key, []):
            if not exists(entry):
                yield f"{feature.line}: {feature.name}: {key} {entry}: {reason}"


def docs_problem(entry: str, pages: Mapping[str, frozenset[str]]) -> str | None:
    if entry.partition(" ")[0] == "none":
        return None if NO_DOCS.match(entry) else "Docs: none needs a reason, as in Docs: none (<reason>)"
    page, _, anchor = entry.partition("#")
    if page not in pages:
        return f"Docs {page}: no such page under {DOCS}/"
    if page.split("/")[0] not in DOC_GROUPS:
        return f"Docs {page}: not a user docs page; name one under {', '.join(DOC_GROUPS)}"
    if anchor and anchor not in pages[page]:
        return f"Docs {entry}: no heading in {page} has the anchor #{anchor}"
    return None


def docs_problems(feature: Feature, surface: Surface) -> Iterator[str]:
    where = f"{feature.line}: {feature.name}"
    if feature.status in ("shipped", "partial") and "Docs" not in feature.where:
        yield f"{where}: {feature.status} features name their docs: Docs: <page>#<anchor>, or Docs: none (<reason>)"
    for entry in feature.where.get("Docs", []):
        if problem := docs_problem(entry, surface.docs):
            yield f"{where}: {problem}"


def suite_problem(entry: str, files: Mapping[str, frozenset[str]]) -> str | None:
    if entry.partition(" ")[0] == "none":
        return None if NO_DOCS.match(entry) else "Tests: none needs a reason, as in Tests: none (<reason>)"
    path, _, name = entry.partition("::")
    if path not in files:
        return f"Tests {path}: no such test file; name a file under tests/ or web/e2e/"
    if name and name not in files[path]:
        return f"Tests {entry}: {path} has no def {name}(; name a test function in that file"
    return None


def suite_problems(feature: Feature, surface: Surface) -> Iterator[str]:
    where = f"{feature.line}: {feature.name}"
    entries = feature.where.get("Tests", [])
    if feature.status in ("shipped", "partial") and not entries:
        yield (
            f"{where}: {feature.status} features name the tests that cover them: "
            "Tests: tests/<file>.py::<test>, or Tests: none (<reason>)"
        )
    for entry in entries:
        if problem := suite_problem(entry, surface.tests):
            yield f"{where}: {problem}"


def feature_problems(feature: Feature, users: list[str], surface: Surface) -> Iterator[str]:
    where = f"{feature.line}: {feature.name}"
    if feature.status not in STATUSES:
        yield f"{where}: status {feature.status} is not one of {', '.join(STATUSES)}"
    unknown = [user for user in items(feature.rest) if user not in users]
    if unknown or not items(feature.rest):
        yield f"{where}: users {feature.rest} must come from the Users line"
    if not feature.value:
        yield f"{where}: needs a value line"
    elif len(feature.value.split()) > MAX_VALUE_WORDS:
        yield f"{where}: the value line has more than {MAX_VALUE_WORDS} words"
    roadmap = feature.where.get("Roadmap")
    if feature.status == "shipped" and roadmap:
        yield f"{where}: shipped features take no Roadmap"
    if feature.status in ("partial", "planned"):
        if not roadmap or list(feature.where)[-1] != "Roadmap":
            yield f"{where}: {feature.status} features end the where line with Roadmap: <section>"
        elif roadmap[0] not in surface.roadmap:
            yield f"{where}: Roadmap {roadmap[0]} is not a ROADMAP.md section"
    if feature.status in ("shipped", "partial"):
        yield from stale(feature, surface)
    yield from docs_problems(feature, surface)
    yield from suite_problems(feature, surface)


def use_case_problems(case: Feature, names: set[str]) -> Iterator[str]:
    where = f"{case.line}: {case.name}"
    if case.status not in STATUSES:
        yield f"{where}: status {case.status} is not one of {', '.join(STATUSES)}"
    if not case.rest.startswith("uses: "):
        yield f"{where}: a use case ends with uses: <feature>, <feature>"
    for name in items(case.rest.removeprefix("uses: ")):
        if name not in names:
            yield f"{where}: uses {name}, which is not a feature"
    if case.value or case.where:
        yield f"{where}: a use case is one line"


def entries(features: list[Feature], key: str) -> set[str]:
    return {entry for feature in features for entry in feature.where.get(key, [])}


def coverage(features: list[Feature], surface: Surface) -> Iterator[str]:
    listed = entries(features, "API")
    for route in sorted(surface.routes):
        if route.split(" ", 1)[1].startswith(PUBLIC_PREFIXES) and route not in listed:
            yield f"route {route} is in no feature"
    commands = entries(features, "CLI")
    for command in sorted(surface.commands):
        if not any(known_command(entry, frozenset({command})) for entry in commands):
            yield f"command {command} is in no feature"
    config = entries(features, "Config")
    for section in sorted(surface.sections):
        if not any(entry.split(".")[0] == section for entry in config):
            yield f"config section {section} is in no feature"
    for policy in sorted(surface.policies - entries(features, "Policy")):
        yield f"policy {policy} is in no feature"


def check(text: str, surface: Surface) -> list[str]:
    inventory = parse(text)
    found = list(inventory.problems)
    if inventory.areas != list(AREAS):
        found.append(f"areas must be, in order: {', '.join(AREAS)}")
    features = [item for item in inventory.features if item.area != USE_CASES]
    cases = [item for item in inventory.features if item.area == USE_CASES]
    seen: set[str] = set()
    for item in inventory.features:
        if item.name in seen:
            found.append(f"{item.line}: {item.name} is listed twice")
        seen.add(item.name)
    for feature in features:
        found += feature_problems(feature, inventory.users, surface)
    names = {feature.name for feature in features}
    for case in cases:
        found += use_case_problems(case, names)
    found += coverage(features, surface)
    return found


def cli_commands(source: str) -> frozenset[str]:
    parsers: dict[str, tuple[str, ...]] = {}
    groups: dict[str, tuple[str, ...]] = {}
    paths: list[tuple[str, ...]] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Assign | ast.Expr) or not isinstance(node.value, ast.Call):
            continue
        call, func = node.value, node.value.func
        target = node.targets[0] if isinstance(node, ast.Assign) else None
        name = target.id if isinstance(target, ast.Name) else None
        if not isinstance(func, ast.Attribute) or not isinstance(func.value, ast.Name):
            continue
        owner = func.value.id
        if func.attr == "ArgumentParser" and name:
            parsers[name] = ()
        elif func.attr == "add_subparsers" and owner in parsers and name:
            groups[name] = parsers[owner]
        elif func.attr == "add_parser" and owner in groups and call.args and isinstance(call.args[0], ast.Constant):
            path = (*groups[owner], str(call.args[0].value))
            paths.append(path)
            if name:
                parsers[name] = path
    leaves = [path for path in paths if not any(other != path and other[: len(path)] == path for other in paths)]
    return frozenset(" ".join(("minibrain", *path)) for path in leaves)


def walk(routes: list[Any]) -> Iterator[Any]:
    for route in routes:
        included = getattr(route, "original_router", None)
        if included is None:
            yield route
        else:
            yield from walk(included.routes)


def app_routes() -> frozenset[str]:
    from fastapi.routing import APIRoute

    from minibrain.app import create_app
    from minibrain.gateway import routes as gateway
    from minibrain.settings import Settings

    with tempfile.TemporaryDirectory() as home:
        scratch = {"MINIBRAIN_HOME": home, "MINIBRAIN_CONFIG": str(Path(home) / "minibrain.yaml")}
        with mock.patch.dict(os.environ, scratch):
            app = create_app(Settings(home=Path(home), web_dist=Path(home)), background=False)
        served = [*app.routes, *gateway.router.routes]
        routes = [route for route in walk(served) if isinstance(route, APIRoute)]
        return frozenset(f"{method} {route.path}" for route in routes for method in (route.methods or set()) - {"HEAD"})


def slug(title: str) -> str:
    text = LINK.sub(lambda link: link["text"], title).strip().lower()
    return NOT_IN_SLUG.sub("", text).replace(" ", "-")


def unique(name: str, seen: set[str]) -> str:
    candidate, count = name, 0
    while candidate in seen:
        count += 1
        candidate = f"{name}-{count}"
    return candidate


def anchors(text: str) -> frozenset[str]:
    seen: set[str] = set()
    fenced = False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
        elif not fenced and (heading := HEADING.match(line)):
            seen.add(unique(slug(heading["title"]), seen))
    return frozenset(seen)


def doc_pages(docs: Path) -> dict[str, frozenset[str]]:
    return {page.relative_to(docs).as_posix(): anchors(page.read_text()) for page in sorted(docs.rglob("*.md"))}


def website_problems(docs: Path) -> list[str]:
    found: list[str] = []
    for path in sorted(docs.rglob("*")):
        relative = path.relative_to(docs)
        if not path.is_file() or any(part.startswith(".") for part in relative.parts):
            continue
        folder = relative.parts[0] if len(relative.parts) > 1 else ""
        where = (DOCS / relative).as_posix()
        if path.suffix == ".md" and folder not in DOC_GROUPS:
            found.append(f"{where}: docs/ is the website; put the page under {', '.join(DOC_GROUPS)}, or in handbook/")
        elif path.suffix != ".md" and folder not in DOC_GROUPS + DOC_ASSETS:
            found.append(f"{where}: docs/ is the website; keep files other than pages in {', '.join(DOC_ASSETS)}")
    return found


def frontmatter_problem(text: str) -> str | None:
    found = FRONTMATTER.match(text)
    if not found:
        return "no frontmatter: open the page with --- title and description ---"
    try:
        fields = yaml.safe_load(found["fields"])
    except yaml.YAMLError as error:
        return f"frontmatter is not YAML ({str(error).splitlines()[0]}): quote a value that holds ': '"
    given = fields if isinstance(fields, dict) else {}
    missing = [name for name in PAGE_FIELDS if not isinstance(given.get(name), str) or not given[name].strip()]
    return f"frontmatter needs {' and '.join(missing)}" if missing else None


def frontmatter_problems(docs: Path) -> list[str]:
    return [
        f"{(DOCS / page.relative_to(docs)).as_posix()}: {problem}"
        for page in sorted(docs.rglob("*.md"))
        if (problem := frontmatter_problem(page.read_text()))
    ]


def link_targets(text: str) -> Iterator[tuple[int, str]]:
    fenced = False
    for number, line in enumerate(text.splitlines(), start=1):
        if FENCE.match(line):
            fenced = not fenced
        elif not fenced:
            for found in DOC_LINK.finditer(INLINE_CODE.sub("", line)):
                yield number, found["target"] or found["src"]


def linked_page(root: Path, source: Path, target: str) -> tuple[str, str] | str | None:
    if target.startswith(SITE_DOCS):
        page, _, anchor = target.removeprefix(SITE_DOCS).partition("#")
        page = page.strip("/")
        return None if not page or page in GENERATED_PAGES else (f"{page}.md", anchor)
    if URL_SCHEME.match(target):
        return None
    path, _, anchor = target.partition("#")
    resolved = (source.parent / path).resolve() if path else source.resolve()
    if not resolved.exists():
        return "no such file"
    docs = (root / DOCS).resolve()
    if resolved.suffix != ".md" or not resolved.is_relative_to(docs):
        return None
    return resolved.relative_to(docs).as_posix(), anchor


def link_problem(root: Path, source: Path, target: str, pages: Mapping[str, frozenset[str]]) -> str | None:
    found = linked_page(root, source, target)
    if found is None or isinstance(found, str):
        return None if found is None else f"{target}: {found}"
    page, anchor = found
    if page not in pages:
        return f"{target}: no docs page {page}"
    if anchor and anchor not in pages[page]:
        return f"{target}: {page} has no heading for #{anchor}"
    return None


def link_problems(root: Path) -> list[str]:
    pages = doc_pages(root / DOCS)
    linking = [root / name for name in LINKING_FILES if (root / name).is_file()]
    found: list[str] = []
    for source in sorted((root / DOCS).rglob("*.md")) + linking:
        for number, target in link_targets(source.read_text()):
            if problem := link_problem(root, source, target, pages):
                found.append(f"{source.relative_to(root).as_posix()}:{number}: {problem}")
    return found


def suite_files(root: Path) -> dict[str, frozenset[str]]:
    found = (path for pattern in TEST_FILES for path in sorted(root.glob(pattern)))
    return {
        path.relative_to(root).as_posix(): frozenset(match["name"] for match in TEST_DEF.finditer(path.read_text()))
        for path in found
    }


def surface(root: Path) -> Surface:
    from minibrain.policy import FIELDS
    from minibrain.provision import SECTIONS

    roadmap = re.findall(r"^#+ (.+)$", (root / "ROADMAP.md").read_text(), re.MULTILINE)
    return Surface(
        routes=app_routes(),
        commands=cli_commands((root / "minibrain" / "cli.py").read_text()),
        sections=frozenset(SECTIONS),
        policies=frozenset(item.name for item in FIELDS),
        roadmap=frozenset(title.strip() for title in roadmap),
        docs=doc_pages(root / DOCS),
        tests=suite_files(root),
    )


def main(argv: list[str]) -> int:
    root = Path(argv[1]).resolve() if len(argv) > 1 else ROOT
    inventory = [f"{INVENTORY}: {problem}" for problem in check((root / INVENTORY).read_text(), surface(root))]
    found = inventory + website_problems(root / DOCS) + frontmatter_problems(root / DOCS) + link_problems(root)
    for problem in found:
        print(problem)
    print(
        f"{len(found)} problems"
        if found
        else "Product inventory covers the product, docs/ is the website, every page has its title and description, "
        "and every docs link has its page and heading"
    )
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

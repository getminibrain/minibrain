import re
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

from minibrain.api.problems import KIND_ORDER
from minibrain.models.machine_metrics import MachineSample
from minibrain.telemetry.prometheus import load_metrics_access
from tests.conftest import Harness
from tests.test_gateway import CHAT, servable
from tests.test_observability import TOKEN, scraped

ROOT = Path(__file__).resolve().parent.parent
RULES = ROOT / "deploy" / "prometheus" / "minibrain-alerts.yaml"
CHART = ROOT / "deploy" / "helm" / "minibrain"
COMPOSE = ROOT / "deploy" / "compose"
RUNBOOK = ROOT / "docs" / "observability" / "alerts.md"
RUNBOOK_URL = "https://getminibrain.com/docs/observability/alerts#"
METRIC = re.compile(r"\b((?:minibrain|gen_ai)_[a-z0-9_]+)")
KIND = re.compile(r'minibrain_problem_kind="([a-z_]+)"')
LABEL_PARTS = re.compile(r"\{[^}]*\}|\b(?:by|on|without|ignoring)\s*\([^)]*\)")
HISTOGRAM_PARTS = ("_bucket", "_count", "_sum")
PRERELEASE = re.compile(r"(\d)((?:a|b|rc)\d+)$")


def version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


def rules() -> list[dict[str, Any]]:
    return [rule for group in yaml.safe_load(RULES.read_text())["groups"] for rule in group["rules"]]


def slug(heading: str) -> str:
    return re.sub(r"[^a-z0-9 -]", "", heading.strip().lower()).replace(" ", "-")


def semver(found: str) -> str:
    return PRERELEASE.sub(r"\1-\2", found)


def test_the_chart_and_compose_pin_this_release() -> None:
    chart = yaml.safe_load((CHART / "Chart.yaml").read_text())
    assert (chart["version"], chart["appVersion"]) == (semver(version()), version())
    image = f"ghcr.io/getminibrain/minibrain:{version()}-cuda"
    assert f"${{MINIBRAIN_IMAGE:-{image}}}" in (COMPOSE / "compose.yaml").read_text()
    assert f"MINIBRAIN_IMAGE={image}\n" in (COMPOSE / ".env.example").read_text()
    airgapped = yaml.safe_load((CHART / "values-airgapped.yaml").read_text())
    assert airgapped["image"]["tag"] == f"{version()}-cuda"


def test_the_chart_ships_the_same_alert_rules() -> None:
    copy = CHART / "files" / "minibrain-alerts.yaml"
    assert copy.read_text() == RULES.read_text(), f"copy {RULES.relative_to(ROOT)} to {copy.relative_to(ROOT)}"


def test_every_alert_has_a_runbook_section() -> None:
    headings = {slug(line[3:]) for line in RUNBOOK.read_text().splitlines() if line.startswith("## ")}
    for rule in rules():
        url = rule["annotations"]["runbook_url"]
        assert url == RUNBOOK_URL + rule["alert"].lower()
        assert url.removeprefix(RUNBOOK_URL) in headings, f"{RUNBOOK.name} has no section for {rule['alert']}"
        assert rule["labels"]["severity"] in ("critical", "warning")


def test_alerts_use_only_problem_kinds_health_reports() -> None:
    kinds = {kind for rule in rules() for kind in KIND.findall(rule["expr"])}
    assert kinds and kinds <= set(KIND_ORDER)


def test_alerts_use_only_metrics_minibrain_exports(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIBRAIN_METRICS_TOKEN", TOKEN)
    scraped(harness, load_metrics_access())
    harness.app.state.machine_metrics.record(
        harness.app.state.pressure.node, MachineSample(cpu_percent=12.0, ram_used_bytes=1, ram_total_bytes=4)
    )
    assert harness.client.get("/api/notifications").status_code == 200
    assert harness.client.post("/v1/chat/completions", headers=servable(harness), json=CHAT).status_code == 200
    reply = harness.client.get("/metrics", headers={"Authorization": f"Bearer {TOKEN}"})
    exported = {line.split()[2] for line in reply.text.splitlines() if line.startswith("# TYPE ")}
    for rule in rules():
        for name in METRIC.findall(LABEL_PARTS.sub("", rule["expr"])):
            family = next((name.removesuffix(part) for part in HISTOGRAM_PARTS if name.endswith(part)), name)
            assert family in exported, f"{rule['alert']} uses {name}, which /metrics does not export"

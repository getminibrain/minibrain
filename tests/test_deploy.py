import re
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
RUNBOOK = ROOT / "docs" / "observability" / "alerts.md"
RUNBOOK_URL = "https://getminibrain.com/docs/observability/alerts#"
METRIC = re.compile(r"\b((?:minibrain|gen_ai)_[a-z0-9_]+)")
KIND = re.compile(r'minibrain_problem_kind="([a-z_]+)"')
LABEL_PARTS = re.compile(r"\{[^}]*\}|\b(?:by|on|without|ignoring)\s*\([^)]*\)")
HISTOGRAM_PARTS = ("_bucket", "_count", "_sum")


def rules() -> list[dict[str, Any]]:
    return [rule for group in yaml.safe_load(RULES.read_text())["groups"] for rule in group["rules"]]


def slug(heading: str) -> str:
    return re.sub(r"[^a-z0-9 -]", "", heading.strip().lower()).replace(" ", "-")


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
    gateway = harness.watch_gateway()
    harness.app.state.machine_metrics.record(
        harness.app.state.pressure.node, MachineSample(cpu_percent=12.0, ram_used_bytes=1, ram_total_bytes=4)
    )
    assert harness.client.get("/api/notifications").status_code == 200
    assert harness.client.post("/v1/chat/completions", headers=servable(harness), json=CHAT).status_code == 200
    bearer = {"Authorization": f"Bearer {TOKEN}"}
    replies = [
        harness.client.get("/metrics", headers=bearer),
        gateway.get("/metrics", headers=bearer),
    ]
    lines = [line for reply in replies for line in reply.text.splitlines()]
    exported = {line.split()[2] for line in lines if line.startswith("# TYPE ")}
    for rule in rules():
        for name in METRIC.findall(LABEL_PARTS.sub("", rule["expr"])):
            family = next((name.removesuffix(part) for part in HISTOGRAM_PARTS if name.endswith(part)), name)
            assert family in exported, f"{rule['alert']} uses {name}, which no /metrics exports"

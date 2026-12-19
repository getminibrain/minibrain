import re
import shutil
import subprocess
from pathlib import Path, PurePosixPath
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
RUNBOOK = ROOT / "docs" / "operate" / "alerts.md"
RUNBOOK_URL = "https://getminibrain.com/docs/operate/alerts#"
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


def test_alerts_keep_each_namespace_apart() -> None:
    for rule in rules():
        expression = rule["expr"]
        assert not re.search(r"\b(max|sum|min|avg|count)\s*\(", expression), rule["alert"]
        assert "on ()" not in expression, rule["alert"]
        for grouping in re.findall(r"\b(?:by|on)\s*\(([^)]*)\)", expression):
            assert "namespace" in grouping, rule["alert"]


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


HELM = shutil.which("helm")
needs_helm = pytest.mark.skipif(HELM is None, reason="helm is not on the PATH")
HA = {
    "coordinator.replicas": "2",
    "database.url": "postgresql://minibrain@db/minibrain",
    "storage.s3.enabled": "true",
    "storage.s3.endpoint": "https://s3.internal",
    "storage.s3.bucket": "artifacts",
    "storage.s3.accessKey": "key",
    "storage.s3.existingSecret": "s3",
}


def rendered(values: dict[str, str]) -> subprocess.CompletedProcess[str]:
    sets = [item for key, value in values.items() for item in ("--set", f"{key}={value}")]
    return subprocess.run([str(HELM), "template", "t", str(CHART), *sets], capture_output=True, text=True, check=False)


def documents(values: dict[str, str]) -> list[dict[str, Any]]:
    found = rendered(values)
    assert found.returncode == 0, found.stderr
    return [item for item in yaml.safe_load_all(found.stdout) if item]


@needs_helm
def test_coordinators_above_one_need_one_master_key() -> None:
    refused = rendered(HA)
    assert refused.returncode != 0 and "masterKey.existingSecret" in refused.stderr
    assert rendered(HA | {"masterKey.existingSecret": "master"}).returncode == 0
    assert rendered(HA | {"config.policy.encryption": "vault"}).returncode == 0


@needs_helm
def test_monitoring_sees_pods_that_are_not_ready_and_a_gateway_outage() -> None:
    metrics = {"metrics.enabled": "true", "metrics.serviceMonitor.enabled": "true"}
    found = documents(metrics | {"metrics.prometheusRule.enabled": "true"})
    monitors = {item["metadata"]["name"]: item for item in found if item["kind"] == "ServiceMonitor"}
    services = {item["metadata"]["name"]: item for item in found if item["kind"] == "Service"}
    for component in ("coordinator", "gateway"):
        selected = monitors[f"t-minibrain-{component}"]["spec"]["selector"]["matchLabels"]
        [service] = [
            item
            for item in services.values()
            if item["metadata"]["labels"]["app.kubernetes.io/component"] == selected["app.kubernetes.io/component"]
        ]
        assert service["spec"]["publishNotReadyAddresses"] is True
    [rule] = [item for item in found if item["kind"] == "PrometheusRule"]
    exprs = [rule["expr"] for group in rule["spec"]["groups"] for rule in group["rules"]]
    assert 'absent(up{job="minibrain-gateways", namespace="default"})' in exprs


@needs_helm
def test_pool_names_must_make_valid_and_distinct_kubernetes_names() -> None:
    for bad in (".bad_", "gpu__", "-gpu"):
        assert rendered({"pools[0].name": bad}).returncode != 0, bad
    clash = rendered({"pools[0].name": "a_b", "pools[1].name": "a.b"})
    assert clash.returncode != 0 and "same" in clash.stderr
    names = [item["metadata"]["name"] for item in documents({"pools[0].name": "gpu_a.b"})]
    assert all(not name.endswith("-") for name in names) and "t-minibrain-worker-gpu-a-b" in names


@needs_helm
def test_a_tls_ingress_needs_the_controllers_addresses() -> None:
    ingress = {
        "coordinator.ingress.enabled": "true",
        "coordinator.ingress.host": "minibrain.example.com",
        "coordinator.ingress.tls[0].secretName": "minibrain-tls",
    }
    refused = rendered(ingress)
    assert refused.returncode != 0 and "coordinator.ingress.trustedProxies" in refused.stderr
    assert rendered(ingress | {"coordinator.ingress.trustedProxies[0]": "10.244.0.0/16"}).returncode == 0


def workloads(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [item for item in found if item["kind"] in ("StatefulSet", "Deployment")]


@needs_helm
@pytest.mark.parametrize("values", [{}, {"coordinator.persistence.enabled": "false", "tmp.medium": "Memory"}])
def test_every_container_has_a_read_only_root_and_writes_only_to_its_volumes(values: dict[str, str]) -> None:
    found = workloads(documents(values | {"config.logging.format": "json"}))
    assert {item["spec"]["template"]["metadata"]["labels"]["app.kubernetes.io/component"] for item in found} == {
        "coordinator",
        "gateway",
        "worker",
    }
    for item in found:
        pod = item["spec"]["template"]["spec"]
        volumes = {volume["name"]: volume for volume in pod["volumes"]}
        assert volumes["tmp"]["emptyDir"] == ({"medium": "Memory"} if values else {})
        [container] = pod["containers"]
        assert container["securityContext"]["readOnlyRootFilesystem"] is True
        mounts = {mount["name"]: mount for mount in container["volumeMounts"]}
        assert PurePosixPath(mounts["tmp"]["mountPath"]).parts == ("/", "tmp")
        assert PurePosixPath(mounts["data"]["mountPath"]).parts == ("/", "data")
        assert all(mount.get("readOnly") for name, mount in mounts.items() if name not in ("data", "tmp", "shm"))
        env = {entry["name"]: entry.get("value") for entry in container["env"]}
        assert env["HOME"] == "/data/home" and env["PYTHONDONTWRITEBYTECODE"] == "1"
        assert all(env[name].startswith("/data/home/") for name in ("XDG_CACHE_HOME", "TORCHINDUCTOR_CACHE_DIR"))


def policies(values: dict[str, str]) -> dict[str, dict[str, Any]]:
    found = documents(values)
    return {item["metadata"]["name"]: item["spec"] for item in found if item["kind"] == "NetworkPolicy"}


def peers(rule: dict[str, Any], key: str) -> list[str]:
    return [
        peer["podSelector"]["matchLabels"]["app.kubernetes.io/component"] if "podSelector" in peer else "listed"
        for peer in rule.get(key, [])
    ]


def ports(rule: dict[str, Any]) -> list[tuple[int, int]]:
    return [(port["port"], port.get("endPort", port["port"])) for port in rule.get("ports", [])]


@needs_helm
def test_the_network_policy_is_off_by_default_and_allows_only_the_documented_flows() -> None:
    assert policies({}) == {}
    found = policies(
        {
            "networkPolicy.enabled": "true",
            "networkPolicy.clients[0].namespaceSelector.matchLabels.ingress": "true",
            "networkPolicy.egress.coordinator[0].to[0].ipBlock.cidr": "10.20.0.0/16",
            "networkPolicy.egress.coordinator[0].ports[0].port": "5432",
            "networkPolicy.egress.workers[0].to[0].ipBlock.cidr": "10.30.0.5/32",
            "networkPolicy.egress.workers[0].ports[0].port": "9000",
        }
    )
    assert set(found) == {"t-minibrain-coordinator", "t-minibrain-gateway", "t-minibrain-worker"}
    engines = (8300, 8399)
    flows = {
        name.removeprefix("t-minibrain-"): (
            [(peers(rule, "from"), ports(rule)) for rule in spec["ingress"]],
            [(peers(rule, "to"), ports(rule)) for rule in spec["egress"]],
        )
        for name, spec in found.items()
    }
    dns = ([], [(53, 53), (53, 53)])
    assert flows["coordinator"] == (
        [(["gateway", "worker", "listed"], [(8000, 8000)])],
        [dns, (["gateway"], [(8100, 8100)]), (["listed"], [(5432, 5432)])],
    )
    assert flows["gateway"] == (
        [(["coordinator", "listed"], [(8100, 8100)])],
        [dns, (["coordinator"], [(8000, 8000)]), (["worker"], [engines])],
    )
    assert flows["worker"] == (
        [(["gateway"], [engines])],
        [dns, (["coordinator"], [(8000, 8000)]), (["listed"], [(9000, 9000)])],
    )
    assert all(spec["policyTypes"] == ["Ingress", "Egress"] for spec in found.values())

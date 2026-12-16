import io
import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.metrics import CallbackOptions
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from minibrain.api.problems import open_problems
from minibrain.notifications.pressure import Readings
from minibrain.recent_logs import capture
from minibrain.telemetry.call import CURRENT, Call
from minibrain.telemetry.context import RequestContext, finish
from minibrain.telemetry.instruments import Gauges, Outcome
from minibrain.telemetry.logs import UVICORN_LOGGERS, JsonFormatter, LogFormatError, configure_logging, log_format
from minibrain.telemetry.prometheus import (
    MetricsAccess,
    MetricsConfigError,
    label_value,
    load_metrics_access,
    metric_name,
    networks_of,
)
from minibrain.telemetry.runtime import Exporting, Telemetry
from minibrain.telemetry.setup import coordinator_telemetry
from minibrain.telemetry.target import OtlpTarget
from tests.conftest import Harness
from tests.test_flow import SLUG, add_version
from tests.test_gateway import CHAT, servable

TOKEN = "scrape-" + "x" * 32
DASHBOARD = Path(__file__).resolve().parent.parent / "docs" / "grafana" / "minibrain.json"
SERIES_SUFFIX = re.compile(r"_(bucket|sum|count)$")


def scraped(harness: Harness, access: MetricsAccess) -> None:
    harness.app.state.metrics_access = access
    problems = open_problems(harness.app)
    coordinator = harness.app.state.pressure.readings
    harness.app.state.telemetry = coordinator_telemetry(
        harness.sessions, harness.settings, access, problems, coordinator
    )


def test_metrics_is_off_by_default(harness: Harness) -> None:
    assert harness.app.state.metrics_access.enabled is False
    anonymous = TestClient(harness.app)
    assert anonymous.get("/metrics").status_code == 404
    assert harness.client.get("/api/system/install").json()["observability"]["metrics"] is False


def test_a_scrape_needs_the_token_and_no_session(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIBRAIN_METRICS_TOKEN", TOKEN)
    scraped(harness, load_metrics_access())
    gateway = harness.watch_gateway()
    headers = servable(harness)
    assert harness.client.post("/v1/chat/completions", headers=headers, json=CHAT).status_code == 200
    assert harness.client.post("/v1/chat/completions", json=CHAT).status_code == 401
    bearer = {"Authorization": f"Bearer {TOKEN}"}
    for anonymous in (TestClient(harness.app), gateway):
        refused = anonymous.get("/metrics")
        assert refused.status_code == 401 and refused.headers["www-authenticate"] == "Bearer"
        assert anonymous.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
        reply = anonymous.get("/metrics", headers=bearer)
        assert reply.status_code == 200 and reply.headers["content-type"].startswith("text/plain; version=0.0.4")
    text = gateway.get("/metrics", headers=bearer).text
    assert "# TYPE gen_ai_client_operation_duration_seconds histogram" in text
    assert "# TYPE gen_ai_client_token_usage histogram" in text
    assert "# TYPE minibrain_gateway_requests_total counter" in text
    route = 'http_route="/v1/chat/completions"'
    assert f'requests_total{{gen_ai_request_model="{SLUG}",http_response_status_code="200",{route}}} 1' in text
    assert 'gen_ai_request_model="_unknown",http_response_status_code="401"' in text
    assert 'gen_ai_token_type="output",le="+Inf"} 1' in text
    text = TestClient(harness.app).get("/metrics", headers=bearer).text
    assert "gen_ai_client" not in text
    assert re.search(r"^minibrain_jobs_queued_oldest_age_seconds \d+(\.\d+)?$", text, re.MULTILINE)
    assert 'minibrain_workers_online{minibrain_pool="local"} 1' in text
    assert "charged twice" not in text
    install = harness.client.get("/api/system/install").json()["observability"]
    assert install["metrics"] is True and install["metrics_token"] is True


def test_requests_to_unknown_v1_paths_share_one_route_label(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIBRAIN_METRICS_TOKEN", TOKEN)
    gateway = harness.watch_gateway()
    for index in range(3):
        assert harness.client.get(f"/v1/no-such-route-{index}").status_code == 404
    text = gateway.get("/metrics", headers={"Authorization": f"Bearer {TOKEN}"}).text
    assert "no-such-route" not in text
    assert 'http_response_status_code="404",http_route="_unmatched"} 3' in text


def dashboard_queries() -> list[str]:
    found = json.loads(DASHBOARD.read_text())
    return [target["expr"] for panel in found["panels"] for target in panel.get("targets", [])]


def test_the_grafana_dashboard_reads_only_metrics_and_labels_a_scrape_returns(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MINIBRAIN_METRICS_TOKEN", TOKEN)
    scraped(harness, load_metrics_access())
    gateway = harness.watch_gateway()
    headers = servable(harness)
    assert harness.client.post("/v1/chat/completions", headers=headers, json=CHAT).status_code == 200
    add_version(harness, "lora")
    bearer = {"Authorization": f"Bearer {TOKEN}"}
    text = TestClient(harness.app).get("/metrics", headers=bearer).text + gateway.get("/metrics", headers=bearer).text
    families = set(re.findall(r"^# TYPE (\S+) ", text, re.MULTILINE))
    queries = dashboard_queries()
    assert queries
    for query in queries:
        for name in re.findall(r"([a-zA-Z_:][a-zA-Z0-9_:]*)\{", query):
            assert name in families or SERIES_SUFFIX.sub("", name) in families, (name, query)
        for grouped in re.findall(r"\bby \(([^)]*)\)", query):
            for label in grouped.replace(" ", "").split(","):
                assert f'{label}="' in text, (label, query)


def test_a_scrape_can_be_limited_to_addresses(harness: Harness) -> None:
    scraped(harness, MetricsAccess(networks=networks_of(["10.0.0.0/8", "fd00::/8"])))
    assert TestClient(harness.app, client=("10.1.2.3", 9100)).get("/metrics").status_code == 200
    assert TestClient(harness.app, client=("fd00::5", 9100)).get("/metrics").status_code == 200
    assert TestClient(harness.app, client=("192.168.1.9", 9100)).get("/metrics").status_code == 403
    assert TestClient(harness.app).get("/metrics").status_code == 403
    both = MetricsAccess(token=TOKEN, networks=networks_of("10.0.0.0/8"))
    scraped(harness, both)
    near = TestClient(harness.app, client=("10.1.2.3", 9100))
    assert near.get("/metrics").status_code == 401
    assert near.get("/metrics", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200


def test_scrape_settings_come_from_the_config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / "minibrain.yaml"
    secret = tmp_path / "metrics-token"
    secret.write_text(TOKEN + "\n")
    monkeypatch.setenv("MINIBRAIN_CONFIG", str(config))
    config.write_text(f"metrics:\n  addresses: [10.0.0.10/32]\n  token_file: {secret}\n")
    access = load_metrics_access()
    assert access.token == TOKEN and [str(item) for item in access.networks] == ["10.0.0.10/32"]
    monkeypatch.setenv("MINIBRAIN_METRICS_ADDRESSES", "127.0.0.1, 10.1.0.0/16")
    assert [str(item) for item in load_metrics_access().networks] == ["127.0.0.1/32", "10.1.0.0/16"]
    config.write_text("metrics:\n  token: plain-text-in-the-file\n")
    with pytest.raises(MetricsConfigError, match="token_file"):
        load_metrics_access()
    config.write_text("metrics:\n  addresses: [nowhere]\n")
    monkeypatch.delenv("MINIBRAIN_METRICS_ADDRESSES")
    with pytest.raises(MetricsConfigError, match="nowhere"):
        load_metrics_access()
    monkeypatch.setenv("MINIBRAIN_METRICS_TOKEN", "short")
    config.write_text("")
    with pytest.raises(MetricsConfigError, match="16 characters"):
        load_metrics_access()


def test_one_scrape_reads_the_coordinator_once_for_all_its_gauges(harness: Harness) -> None:
    calls: list[int] = []

    def coordinator() -> Readings:
        calls.append(1)
        return Readings(cpu=50.0, memory=25.0, disk_free=10, api_p95=0.2)

    gauges = Gauges(harness.sessions, coordinator=coordinator)
    scraped = [
        list(read(CallbackOptions()))
        for read in (gauges.coordinator_cpu, gauges.coordinator_memory, gauges.coordinator_disk, gauges.coordinator_api)
    ]
    assert [[found.value for found in observed] for observed in scraped] == [[0.5], [0.25], [10], [0.2]]
    assert calls == [1]


def test_a_crashed_request_span_names_the_exception_but_not_its_message() -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    prompt = "I was charged twice"
    try:
        raise ValueError(prompt)
    except ValueError as error:
        failure = error
    finish(
        provider.get_tracer("test").start_span("crash"),
        Call(request_id="r"),
        Outcome("/v1", "POST", 500, 0.1, None),
        failure,
    )
    [span] = exporter.get_finished_spans()
    [event] = span.events
    assert event.name == "exception" and event.attributes is not None
    assert event.attributes["exception.type"] == "ValueError"
    assert "charged twice" not in json.dumps(dict(event.attributes))


def test_prometheus_names_follow_the_otel_conventions() -> None:
    assert metric_name("gen_ai.client.operation.duration", "s", False) == "gen_ai_client_operation_duration_seconds"
    assert metric_name("gen_ai.client.token.usage", "{token}", False) == "gen_ai_client_token_usage"
    assert metric_name("minibrain.gateway.requests", "{request}", True) == "minibrain_gateway_requests_total"
    assert metric_name("minibrain.jobs.queued.oldest_age", "s", False) == "minibrain_jobs_queued_oldest_age_seconds"
    assert label_value('a "quoted"\\path\nnext') == 'a \\"quoted\\"\\\\path\\nnext'


@pytest.fixture
def restored_logging() -> Iterator[None]:
    names = ["", *UVICORN_LOGGERS]
    saved = {name: (logging.getLogger(name).handlers[:], logging.getLogger(name).propagate) for name in names}
    level = logging.getLogger().level
    yield
    for name, (handlers, propagate) in saved.items():
        logging.getLogger(name).handlers = handlers
        logging.getLogger(name).propagate = propagate
    logging.getLogger().setLevel(level)


def test_log_format_is_text_unless_asked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIBRAIN_CONFIG", str(tmp_path / "minibrain.yaml"))
    assert log_format() == "text"
    (tmp_path / "minibrain.yaml").write_text("logging:\n  format: json\n")
    assert log_format() == "json"
    monkeypatch.setenv("MINIBRAIN_LOG_FORMAT", "text")
    assert log_format() == "text"
    monkeypatch.setenv("MINIBRAIN_LOG_FORMAT", "xml")
    with pytest.raises(LogFormatError):
        log_format()


def test_json_lines_carry_the_request_and_response_ids(restored_logging: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIBRAIN_LOG_FORMAT", "json")
    root_before = logging.getLogger().handlers[:]
    configure_logging()
    assert logging.getLogger().handlers != root_before
    assert all(isinstance(handler.formatter, JsonFormatter) for handler in logging.getLogger("uvicorn").handlers)
    formatter = JsonFormatter()
    token = CURRENT.set(Call(request_id="req-1", response_id="chatcmpl-" + "ab" * 16))
    try:
        record = logging.LogRecord("minibrain.gateway", logging.WARNING, __file__, 1, "slow %s", ("engine",), None)
        line = json.loads(formatter.format(record))
        args = ("10.0.0.5:5000", "POST", "/v1/chat/completions", "1.1", 200)
        access = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d', args, None)
        entry = json.loads(formatter.format(access))
    finally:
        CURRENT.reset(token)
    assert line["level"] == "warning" and line["logger"] == "minibrain.gateway" and line["message"] == "slow engine"
    assert line["request_id"] == "req-1" and line["response_id"].startswith("chatcmpl-")
    assert line["time"].endswith("Z")
    assert entry["method"] == "POST" and entry["status"] == 200 and entry["path"] == "/v1/chat/completions"
    plain = json.loads(formatter.format(record))
    assert "request_id" not in plain


def test_text_logs_stay_untouched(restored_logging: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MINIBRAIN_LOG_FORMAT", raising=False)
    before = logging.getLogger("uvicorn").handlers[:]
    configure_logging()
    assert logging.getLogger("uvicorn").handlers == before


def test_every_response_carries_a_request_id(harness: Harness) -> None:
    generated = harness.client.get("/healthz").headers["x-request-id"]
    assert len(generated) == 32 and int(generated, 16) >= 0
    assert harness.client.get("/healthz", headers={"X-Request-ID": "edge-42"}).headers["x-request-id"] == "edge-42"
    assert harness.client.get("/healthz", headers={"X-Request-ID": "bad id!"}).headers["x-request-id"] != "bad id!"


def test_api_errors_carry_a_request_id(harness: Harness) -> None:
    missing = harness.client.get("/api/models/no-such-model", headers={"X-Request-ID": "lookup-1"})
    invalid = harness.client.post("/api/models", json={}, headers={"X-Request-ID": "form-1"})
    assert missing.status_code == 404 and missing.headers["x-request-id"] == "lookup-1"
    assert invalid.status_code == 422 and invalid.headers["x-request-id"] == "form-1"


def test_logs_inside_a_request_know_its_id() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("minibrain.test.request")
    logger.addHandler(handler)
    app = FastAPI()

    @app.get("/work")
    def work() -> dict[str, str]:
        logger.warning("working")
        return {"ok": "yes"}

    app.add_middleware(RequestContext)
    try:
        reply = TestClient(app).get("/work", headers={"X-Request-ID": "trace-me"})
    finally:
        logger.removeHandler(handler)
    assert reply.headers["x-request-id"] == "trace-me"
    assert json.loads(stream.getvalue())["request_id"] == "trace-me"


def test_a_crash_answers_500_with_its_request_id() -> None:
    app = FastAPI()

    @app.get("/crash")
    def crash() -> None:
        raise RuntimeError("boom")

    app.add_middleware(RequestContext)
    reply = TestClient(app, raise_server_exceptions=False).get("/crash", headers={"X-Request-ID": "crash-1"})
    assert reply.status_code == 500 and reply.headers["x-request-id"] == "crash-1"
    with pytest.raises(RuntimeError):
        TestClient(app).get("/crash")


def test_text_logs_still_reach_the_console_once_captured(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    capture()
    monkeypatch.setattr(logging.getLogger(), "handlers", [])
    logging.getLogger("minibrain").error("audit chain seal failed")
    logging.getLogger("minibrain").info("quiet")
    assert capsys.readouterr().err == "ERROR: audit chain seal failed\n"
    monkeypatch.setattr(logging.getLogger(), "handlers", [logging.NullHandler()])
    logging.getLogger("minibrain").error("handled by root")
    assert capsys.readouterr().err == ""


def test_an_export_that_fails_to_start_is_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    target = OtlpTarget("http://collector:4318/v1/traces", None, (), "minibrain", "")
    telemetry = Telemetry(lambda: target)
    attempts: list[OtlpTarget] = []

    def failing(found: OtlpTarget, _gauges: object) -> Exporting:
        attempts.append(found)
        if len(attempts) == 1:
            raise ValueError("bad certificate file")
        return Exporting(found, None, None, None, None)

    monkeypatch.setattr(Exporting, "create", staticmethod(failing))
    with pytest.raises(ValueError):
        telemetry.refresh()
    assert telemetry.refresh() and telemetry.exporting is not None and len(attempts) == 2

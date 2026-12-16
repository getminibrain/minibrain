import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import update

from minibrain.auth.roles import Role
from minibrain.models.trials import NO_SERVING_MACHINE
from minibrain.registry.models import AuditEvent, BaseModel, RequestLog, Worker, now
from minibrain.serve.backend import EngineUnavailableError
from tests.conftest import Harness
from tests.test_compute import RACK
from tests.test_deploy_pools import BIG_LAPTOP, join, on_coordinator
from tests.test_flow import SLUG, add_version, create_on_data, create_with_dataset, deploy, finish
from tests.test_local_engines import ask_engine
from tests.test_safety import ASK, GUARD, guarded, import_base
from tests.test_tools import ASK as WEATHER_ASK
from tests.test_tools import CLOCK, QWEN_CALLS, QWEN_TEMPLATE, WEATHER, tool_base

CHAT = "/api/playground/chat/completions"
STATUS = "/api/playground/status"
PRESETS = "/api/playground/presets"
HELLO = [{"role": "user", "content": "Hello"}]


def test_targets_list_versions_live_names_and_installed_bases(harness: Harness, tmp_path: Path) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    create_on_data(harness)
    finish(harness, "eval", accuracy=0.4)
    deploy(harness)
    tool_base(harness, tmp_path, QWEN_TEMPLATE)
    import_base(harness, tmp_path, "Spare Base", "spare-base")
    import_base(harness, tmp_path, "Llama Guard 3 1B", GUARD)
    with harness.sessions() as session:
        base = session.get(BaseModel, "spare-base")
        assert base is not None
        base.repo = "Qwen/Spare-Base"
        session.commit()
    found = harness.client.get("/api/playground/models").json()
    targets = {item["name"]: item for item in found["targets"]}
    assert {SLUG, f"{SLUG}@0", "tool-base", "spare-base"} <= set(targets) and GUARD not in targets
    assert targets[SLUG]["live"] and targets[SLUG]["contract"] == "labels" and targets[SLUG]["labels"]
    assert targets[f"{SLUG}@0"]["version"] == 0 and not targets[f"{SLUG}@0"]["live"]
    assert targets["tool-base"]["tools"] == "hermes" and targets["tool-base"]["deployed"]
    assert targets["spare-base"]["deployed"] is False and targets["spare-base"]["tools"] is None
    assert targets["spare-base"]["publisher"] == "Qwen" and targets[SLUG]["publisher"] is None
    assert [guard["key"] for guard in found["guards"]] == [GUARD]
    assert targets[SLUG]["standing"]["kept"] and targets[SLUG]["standing"]["pool"] is not None
    spare = targets["spare-base"]["standing"]
    assert (spare["state"], spare["pool"], spare["kept"]) == ("loads", "local", False) and spare["size_bytes"]


def status(harness: Harness, model: str) -> dict[str, Any]:
    response = harness.client.get(STATUS, params={"model": model})
    assert response.status_code == 200, response.text
    return response.json()


def announce(harness: Harness, state: str) -> None:
    body = {"id": "e-spare", "host": RACK.host, "url": "http://gpu-01:9100", "base_model": "spare-base"}
    body |= {"engine": "sglang", "state": state, "pool": "rack", "managed": True}
    harness.client.post("/internal/gateway/engines", json=body, headers=harness.gateway_headers).raise_for_status()


def test_the_status_says_where_a_model_loads_and_why_it_waits_or_cannot(harness: Harness, tmp_path: Path) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    import_base(harness, tmp_path, "Spare Base", "spare-base")
    viewer = harness.person(Role.VIEWER)
    assert viewer.get(STATUS, params={"model": "nope"}).status_code == 404
    assert status(harness, "spare-base") | {"size_bytes": None} == {
        "state": "unavailable",
        "pool": None,
        "reason": NO_SERVING_MACHINE,
        "waiting_for": None,
        "fetching": False,
        "kept": False,
        "size_bytes": None,
        "idle_minutes": 15,
    }
    join(harness, "rack")
    found = status(harness, "spare-base")
    assert (found["state"], found["pool"], found["idle_minutes"]) == ("loads", "rack", 15) and found["size_bytes"]
    assert ask_engine(harness, "spare-base")["starts"]
    assert (status(harness, "spare-base")["state"], status(harness, "spare-base")["pool"]) == ("loading", "rack")
    with harness.sessions() as session:
        session.execute(update(Worker).values(seen_at=now() - timedelta(minutes=5)))
        session.commit()
    found = status(harness, "spare-base")
    assert (found["state"], found["waiting_for"], found["pool"]) == ("waiting", "machine", "rack")
    refused = ask_engine(harness, "spare-base")
    assert refused == {"starts": False, "reason": "no machine in pool rack is online to start spare-base"}
    join(harness, "rack")
    announce(harness, "fetching")
    found = status(harness, "spare-base")
    assert (found["state"], found["fetching"]) == ("loading", True)
    announce(harness, "ready")
    found = viewer.get(STATUS, params={"model": "spare-base"}).json()
    assert (found["state"], found["pool"], found["kept"]) == ("ready", "rack", False)


def test_viewers_chat_with_bases_that_are_not_deployed_and_streams_work(harness: Harness, tmp_path: Path) -> None:
    import_base(harness, tmp_path, "Spare Base", "spare-base")
    viewer = harness.person(Role.VIEWER)
    harness.backend.output = "Hi there"
    reply = viewer.post(CHAT, json={"model": "spare-base", "messages": HELLO, "temperature": 0.5})
    assert reply.status_code == 200, reply.text
    assert reply.json()["choices"][0]["message"]["content"] == "Hi there"
    assert harness.backend.requests[-1].sampling.temperature == 0.5
    streamed = viewer.post(CHAT, json={"model": "spare-base", "messages": HELLO, "stream": True})
    events = [json.loads(part.removeprefix("data: ")) for part in streamed.text.strip().split("\n\n")[:-1]]
    assert events[0]["choices"][0]["delta"]["content"] == "Hi there"
    assert events[-1]["choices"] == [] and events[-1]["usage"]["prompt_tokens"] == 12
    assert viewer.post(CHAT, json={"model": "nope", "messages": HELLO}).status_code == 404
    bad = viewer.post(CHAT, json={"model": "spare-base", "messages": HELLO, "temperature": 9})
    assert bad.status_code == 400 and bad.json()["error"]["param"] == "temperature"
    harness.flush_logs()
    with harness.sessions() as session:
        assert session.query(RequestLog).count() == 0


def test_blocks_in_the_playground_are_audited_with_the_person(harness: Harness, tmp_path: Path) -> None:
    guarded(harness, tmp_path)
    reply = harness.client.post(CHAT, json={"model": "chat-base", "messages": ASK})
    assert reply.json()["choices"][0]["finish_reason"] == "content_filter"
    with harness.sessions() as session:
        [event] = session.query(AuditEvent).filter(AuditEvent.action == "safety.block").all()
        assert event.actor == "admin@example.com" and event.detail["playground"] is True


def test_presets_are_per_person_with_one_default(harness: Harness) -> None:
    first = harness.client.post(PRESETS, json={"name": "Precise", "settings": {"temperature": 0.1}})
    assert first.status_code == 201, first.text
    second = harness.client.post(
        PRESETS, json={"name": "Creative", "settings": {"temperature": 1.2}, "is_default": True}
    )
    assert second.json()["is_default"] is True
    assert harness.client.post(PRESETS, json={"name": "precise"}).status_code == 409
    preset_id = first.json()["id"]
    renamed = harness.client.put(f"{PRESETS}/{preset_id}", json={"name": "Exact", "is_default": True}).json()
    assert renamed["name"] == "Exact" and renamed["is_default"] is True
    listed = harness.client.get(PRESETS).json()
    assert [(item["name"], item["is_default"]) for item in listed] == [("Creative", False), ("Exact", True)]
    other = harness.person(Role.VIEWER)
    assert other.get(PRESETS).json() == []
    assert other.put(f"{PRESETS}/{preset_id}", json={"name": "Mine"}).status_code == 404
    assert other.delete(f"{PRESETS}/{preset_id}").status_code == 404
    saved = harness.client.put(f"{PRESETS}/{preset_id}", json={"settings": {"temperature": 0.3, "seed": 7}}).json()
    assert saved["settings"] == {"temperature": 0.3, "seed": 7}
    assert harness.client.delete(f"{PRESETS}/{preset_id}").status_code == 204
    assert [item["name"] for item in harness.client.get(PRESETS).json()] == ["Creative"]


def test_functions_in_the_playground_return_tool_calls_and_take_their_results(harness: Harness, tmp_path: Path) -> None:
    tool_base(harness, tmp_path, QWEN_TEMPLATE)
    harness.backend.output = QWEN_CALLS
    asked = {"model": "tool-base", "messages": WEATHER_ASK, "tools": [WEATHER, CLOCK]}
    reply = harness.client.post(CHAT, json=asked)
    assert reply.status_code == 200, reply.text
    choice = reply.json()["choices"][0]
    assert choice["finish_reason"] == "tool_calls" and choice["message"]["content"] == "Let me check.\n"
    calls = choice["message"]["tool_calls"]
    assert [call["function"]["name"] for call in calls] == ["get_weather", "get_time"]
    assert json.loads(calls[0]["function"]["arguments"]) == {"city": "Paris"}
    streamed = harness.client.post(CHAT, json=asked | {"stream": True})
    events = [json.loads(part.removeprefix("data: ")) for part in streamed.text.strip().split("\n\n")[:-1]]
    deltas = [event["choices"][0] for event in events if event["choices"]]
    names = [call["function"].get("name") for delta in deltas for call in delta["delta"].get("tool_calls") or []]
    assert [name for name in names if name] == ["get_weather", "get_time"]
    assert deltas[-1]["finish_reason"] == "tool_calls"
    harness.backend.output = "It is sunny in Paris."
    called = {"role": "assistant", "content": None, "tool_calls": [calls[0]]}
    result = {"role": "tool", "tool_call_id": calls[0]["id"], "content": '{"sky": "sunny"}'}
    follow = harness.client.post(CHAT, json=asked | {"messages": [*WEATHER_ASK, called, result]})
    assert follow.json()["choices"][0]["message"]["content"] == "It is sunny in Paris."
    assert [message["role"] for message in harness.backend.requests[-1].messages] == ["user", "assistant", "tool"]
    import_base(harness, tmp_path, "Spare Base", "spare-base")
    refused = harness.client.post(CHAT, json=asked | {"model": "spare-base"})
    assert refused.status_code == 400 and "no tool-call format" in refused.json()["error"]["message"]


def test_a_playground_call_no_engine_answers_names_no_internal_address(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_with_dataset(harness)
    add_version(harness, "prompt")
    finish(harness, "eval", accuracy=0.4)
    deploy(harness)

    def down(_request: object) -> None:
        raise EngineUnavailableError("https://10.1.2.3:8443/v1: certificate verify failed")

    monkeypatch.setattr(harness.backend, "complete", down)
    ask = {"model": SLUG, "messages": [{"role": "user", "content": "charged twice"}]}
    answered = harness.client.post(CHAT, json=ask)
    assert answered.status_code == 503 and "10.1.2.3" not in answered.text and "certificate" not in answered.text

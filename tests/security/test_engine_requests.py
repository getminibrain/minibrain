import stat
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from minibrain.base_models import QWEN3_0_6B
from minibrain.gateway.config import GatewayConfig, RemoteConfig
from minibrain.serve import sglang_backend, vllm_backend
from minibrain.serve.engines import EngineBackend
from tests.conftest import Harness
from tests.test_teardown import BASE, add_base

SMUGGLED = {
    "chat_template": "{{ cycler.__init__.__globals__ }}",
    "chat_template_kwargs": {"enable_thinking": True},
    "logits_processors": ["os.system"],
    "prompt_embeds": "AAAA",
    "guided_regex": "(a+)+$",
    "lora_request": {"lora_path": "/etc"},
    "mm_processor_kwargs": {"fps": 1},
    "lora_name": "other@1",
    "template_extra": {"add_generation_prompt": False},
}
ENGINE_FIELDS = {
    "messages",
    "adapter",
    "max_tokens",
    "route",
    "sampling",
    "tools",
    "tool_choice",
    "parallel_tool_calls",
    "reasoning",
    "template_extra",
}


def key_for_base(harness: Harness) -> dict[str, str]:
    add_base(harness)
    assert harness.client.post(f"/api/models/{BASE}/deploy", json={"deployed": True}).status_code == 200
    secret = harness.client.post("/api/keys", json={"name": "app", "all_models": True}).json()["secret"]
    return {"Authorization": f"Bearer {secret}"}


def test_engines_get_only_what_the_gateway_rebuilt_from_a_request(harness: Harness) -> None:
    auth = key_for_base(harness)
    message = {"role": "user", "content": "hi", "image_url": "http://169.254.169.254/", "chat_template": "x"}
    body = {"model": BASE, "messages": [message], **SMUGGLED}
    found = harness.client.post("/v1/chat/completions", json=body, headers=auth)
    assert found.status_code == 200, found.text
    [request] = harness.backend.requests
    assert request.messages == [{"role": "user", "content": "hi"}]
    assert request.template_extra == {} and request.adapter is None and request.constraint is None
    sent = EngineBackend(dict, "token").body_of(request)
    assert set(sent) == ENGINE_FIELDS and sent["template_extra"] == {} and sent["adapter"] is None


@pytest.mark.parametrize(
    "part",
    [
        {"type": "image_url", "image_url": {"url": "http://169.254.169.254/latest/meta-data"}},
        {"type": "image_url", "image_url": {"url": "file:///etc/passwd"}},
        {"type": "input_audio", "input_audio": {"data": "AAAA", "format": "wav"}},
        {"type": "video_url", "video_url": {"url": "http://127.0.0.1:8000/"}},
        {"type": "file", "file": {"file_data": "AAAA"}},
        {"type": "text", "text": 3},
    ],
)
def test_parts_that_are_not_text_are_refused_before_any_engine_is_called(harness: Harness, part: Any) -> None:
    auth = key_for_base(harness)
    content = [{"type": "text", "text": "what is this?"}, part]
    found = harness.client.post(
        "/v1/chat/completions", json={"model": BASE, "messages": [{"role": "user", "content": content}]}, headers=auth
    )
    assert found.status_code == 400 and found.json()["error"]["param"] == "messages[0].content[1]"
    assert harness.backend.requests == []


@pytest.mark.parametrize("module", [vllm_backend, sglang_backend], ids=["vllm", "sglang"])
def test_engine_servers_listen_only_on_this_machine_and_load_no_code_from_a_model(module: Any, tmp_path: Path) -> None:
    (tmp_path / "config.json").write_text("{}")
    spec = replace(QWEN3_0_6B, path=str(tmp_path))
    if module is vllm_backend:
        command = module.launch_command(spec, tmp_path / "vllm.sock")
        assert command[command.index("--uds") + 1] == str(tmp_path / "vllm.sock")
        assert "--host" not in command and "--port" not in command
    else:
        command = module.launch_command(spec, 18690)
        assert command[command.index("--host") + 1] == "127.0.0.1"
    flags = {part for part in command if part.startswith("--")}
    refused = {"--trust-remote-code", "--chat-template", "--allowed-local-media-path", "--allow-credentials"}
    assert not flags & refused


def test_a_saved_gateway_configuration_is_readable_by_its_owner_only(tmp_path: Path) -> None:
    cache = tmp_path / "gateway" / "gateway-config.json"
    source = RemoteConfig(lambda _version, _wait: GatewayConfig(version="v1"), cache, "http://coordinator")
    assert source.poll(0)
    assert stat.S_IMODE(cache.stat().st_mode) == 0o600
    assert stat.S_IMODE(cache.parent.stat().st_mode) == 0o700

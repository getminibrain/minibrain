import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from transformers.utils.chat_template_utils import render_jinja_template

from minibrain.base_models import QWEN3_0_6B
from minibrain.serve.backend import CompletionRequest, streamed
from minibrain.serve.dialects import (
    GLM,
    OPEN,
    QWEN_XML,
    TOGGLE_OPEN,
    ToolUse,
    detect_reasoning,
    detect_tools,
    prefill,
    read_all,
    reader_for,
    think_mode,
)
from minibrain.serve.sglang_backend import launch_command
from minibrain.serve.vllm_backend import launch_command as vllm_command
from tests.conftest import Harness, drained
from tests.test_streaming import raw_chunks
from tests.test_tools import ASK, loose, sdk, tool_base

TEMPLATES = Path(__file__).parent / "fixtures" / "templates"
FORECAST = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "The weather in a city",
        "parameters": {
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "days": {"type": "integer"},
                "metric": {"type": "boolean"},
                "note": {"type": "string"},
            },
            "required": ["city"],
        },
    },
}
ARGUMENTS = {"city": "Paris", "days": 3, "metric": True, "note": "42"}
XML_TEMPLATES = ("qwen3.5-4b", "qwen3.8-27b", "qwen3-coder-30b-a3b-instruct", "granite-4.2-8b")
GLM_TEMPLATES = ("glm-5.2", "glm-4.6")
SAID = "Let me check."
THOUGHT = "The user wants the weather.\n</think>\n\n"


def template(name: str) -> str:
    return (TEMPLATES / f"{name}.jinja").read_text()


def rendered_turn(name: str) -> str:
    call = {"id": "c1", "type": "function", "function": {"name": "get_weather", "arguments": ARGUMENTS}}
    messages = [*ASK, {"role": "assistant", "content": SAID, "tool_calls": [call]}]
    rendered, _ = render_jinja_template(conversations=[messages], tools=[FORECAST], chat_template=template(name))
    text = rendered[0]
    return text[text.index(SAID) : text.rindex("</tool_call>") + len("</tool_call>")]


def calls(found: Any) -> list[tuple[str, Any]]:
    return [(call.name, json.loads(call.arguments)) for call in found.tool_calls]


def chunked(fmt: str, text: str, size: int, use: ToolUse, think: str | None = None) -> Any:
    reader = reader_for(fmt, use, think)
    found = reader.feed(text[:size])
    for start in range(size, len(text), size):
        found += reader.feed(text[start : start + size])
    return found + reader.finish()


@pytest.mark.parametrize(
    ("name", "fmt"), [*((name, QWEN_XML) for name in XML_TEMPLATES), *((name, GLM) for name in GLM_TEMPLATES)]
)
def test_calls_rendered_by_real_templates_are_read_back(name: str, fmt: str) -> None:
    assert detect_tools(template(name)) == fmt
    turn = rendered_turn(name)
    use = ToolUse((FORECAST,))
    whole = read_all(reader_for(fmt, use), turn)
    assert whole.content.strip() == SAID
    assert calls(whole) == [("get_weather", ARGUMENTS)]
    assert whole.tool_calls[0].id.startswith("call_")
    for size in (1, 4, 13):
        part = chunked(fmt, turn, size, use)
        assert (part.content.strip(), calls(part)) == (SAID, [("get_weather", ARGUMENTS)])


def test_xml_values_follow_the_tool_schema_and_bad_calls_stay_text() -> None:
    use = ToolUse((FORECAST,))
    text = (
        "<tool_call>\n<function=get_weather>\n<parameter=city>\n123\n</parameter>\n<parameter=days>\n2\n"
        '</parameter>\n<parameter=extra>\n{"a": [1]}\n</parameter>\n<parameter=note>\nline one\nline two\n'
        "</parameter>\n</function>\n</tool_call>"
    )
    found = read_all(reader_for(QWEN_XML, use), text)
    assert calls(found) == [
        ("get_weather", {"city": "123", "days": 2, "extra": {"a": [1]}, "note": "line one\nline two"})
    ]
    two = read_all(reader_for(QWEN_XML, use), text + "\n" + text.replace("get_weather", "get_time"))
    assert [call.name for call in two.tool_calls] == ["get_weather", "get_time"]
    assert len(read_all(reader_for(QWEN_XML, ToolUse((FORECAST,), parallel=False)), text + text).tool_calls) == 1
    broken = "<tool_call>\nget_weather(city=Paris)\n</tool_call>"
    assert read_all(reader_for(QWEN_XML, use), broken).content == broken
    cut = read_all(reader_for(QWEN_XML, use), "<tool_call>\n<function=get_weather>\n<parameter=city>\nOslo")
    assert calls(cut) == [("get_weather", {"city": "Oslo"})]
    glm = read_all(reader_for(GLM, use), "<tool_call>get_time</tool_call>")
    assert calls(glm) == [("get_time", {})]
    assert read_all(reader_for(GLM, use), "<tool_call>a b<arg_key>x</arg_key></tool_call>").tool_calls == ()


def test_a_forced_call_is_prefilled_and_closes_an_opened_thought() -> None:
    named = ToolUse((FORECAST,), {"type": "function", "function": {"name": "get_weather"}})
    required = ToolUse((FORECAST,), "required")
    assert prefill(QWEN_XML, named) == "<tool_call>\n<function=get_weather>\n"
    assert prefill(QWEN_XML, required) == "<tool_call>\n<function="
    assert prefill(GLM, named) == "<tool_call>get_weather" and prefill(GLM, required) == "<tool_call>"
    assert prefill(QWEN_XML, named, OPEN) == "</think>\n\n<tool_call>\n<function=get_weather>\n"
    assert prefill(QWEN_XML, ToolUse((FORECAST,)), OPEN) == ""
    rest = "<parameter=city>\nRome\n</parameter>\n</function>\n</tool_call>"
    found = read_all(reader_for(QWEN_XML, named, OPEN), prefill(QWEN_XML, named, OPEN) + rest)
    assert (found.reasoning, found.content, calls(found)) == ("", "", [("get_weather", {"city": "Rome"})])


@pytest.mark.parametrize("name", ["qwen3.5-4b", "qwen3.8-27b", "granite-4.2-8b", "glm-5.2"])
def test_reasoning_before_a_call_is_kept_apart_when_the_template_opens_it(name: str) -> None:
    text = template(name)
    fmt, style = detect_tools(text), detect_reasoning(text)
    assert style == TOGGLE_OPEN
    think = think_mode(style, {})
    spec = replace(QWEN3_0_6B, tools=fmt, reasoning=style, template_kwargs={})
    request = CompletionRequest(spec, ASK, None, 64, tools=ToolUse((FORECAST,)), reasoning="low")
    raw = THOUGHT + rendered_turn(name)
    final = drained(streamed(request, raw_chunks([raw[index : index + 5] for index in range(0, len(raw), 5)])))
    assert think == OPEN and final.reasoning == "The user wants the weather."
    assert final.text.strip() == SAID and [call.name for call in final.tool_calls] == ["get_weather"]
    assert request.template_kwargs() == {"enable_thinking": True, "reasoning_effort": "low"}


def test_sglang_and_vllm_parse_xml_calls_natively(tmp_path: Path) -> None:
    (tmp_path / "config.json").write_text("{}")
    spec = replace(QWEN3_0_6B, path=str(tmp_path), tools=QWEN_XML)
    assert launch_command(spec, 1)[-4:] == ["--tool-call-parser", "qwen3_coder", "--reasoning-parser", "qwen3"]
    glm = replace(spec, tools=GLM, reasoning=TOGGLE_OPEN)
    assert vllm_command(glm, tmp_path / "vllm.sock")[-5:] == [
        "--enable-auto-tool-choice",
        "--tool-call-parser",
        "glm47",
        "--reasoning-parser",
        "qwen3",
    ]


def test_qwen35_bases_call_tools_and_reason_through_the_gateway(harness: Harness, tmp_path: Path) -> None:
    auth = tool_base(harness, tmp_path, template("qwen3.5-4b"), key="qwen-xml")
    config = harness.client.get("/internal/gateway/config", headers=harness.gateway_headers).json()
    assert (config["bases"]["qwen-xml"]["tools"], config["bases"]["qwen-xml"]["reasoning"]) == (QWEN_XML, TOGGLE_OPEN)
    harness.backend.output = THOUGHT + rendered_turn("qwen3.5-4b")
    client = sdk(harness, auth)
    reply = client.chat.completions.create(
        model="qwen-xml", messages=loose(ASK), tools=loose([FORECAST]), reasoning_effort="medium"
    )
    message = reply.choices[0].message
    assert reply.choices[0].finish_reason == "tool_calls" and (message.content or "").strip() == SAID
    assert loose(message).reasoning_content == "The user wants the weather."
    assert [json.loads(call.function.arguments) for call in loose(message.tool_calls)] == [ARGUMENTS]
    sent = harness.backend.requests[-1]
    assert sent.template_kwargs() == {"enable_thinking": True, "reasoning_effort": "medium"}
    stream = client.chat.completions.create(
        model="qwen-xml", messages=loose(ASK), tools=loose([FORECAST]), reasoning_effort="high", stream=True
    )
    deltas = [chunk.choices[0] for chunk in stream if chunk.choices]
    streamed_calls = [call for delta in deltas for call in delta.delta.tool_calls or []]
    assert [call.function.name for call in streamed_calls if call.function] == ["get_weather"]
    assert deltas[-1].finish_reason == "tool_calls"
    assert harness.backend.requests[-1].template_kwargs() == {"enable_thinking": True}

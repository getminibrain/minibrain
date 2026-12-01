from typing import Any

from minibrain.ml.context import JobSpec, emit, run_child, write_result
from minibrain.ml.devices import cap_to_grant, pick_device
from minibrain.ml.metal import take_metal_turn
from minibrain.ml.runtime import Runtime
from minibrain.serve.dialects import answer_text
from minibrain.tasks.judge import Item, grade_value, messages_for, name_of, naming_messages, reason_of

BATCH_SIZE = 8
VERDICT_TOKENS = 64
NAME_TOKENS = 24


def named(runtime: Runtime, groups: list[dict[str, Any]]) -> dict[str, str]:
    names: dict[str, str] = {}
    for index, group in enumerate(groups, start=1):
        prompt = runtime.render(naming_messages(group.get("examples") or []))
        completion = runtime.generate([prompt], None, NAME_TOKENS)[0]
        found = name_of(answer_text(runtime.spec, completion.text))
        if found:
            names[str(group["mode"])] = found
        emit(
            "naming.progress",
            f"Named {index} of {len(groups)} failure modes",
            progress=index / max(len(groups), 1),
            done=index,
            total=len(groups),
        )
    return names


def main(spec: JobSpec) -> None:
    items = [Item.from_dict(item) for item in spec.raw["items"]]
    rubric = str(spec.raw["rubric"])
    instructions = str(spec.raw.get("instructions") or "")
    take_metal_turn(pick_device())
    runtime = Runtime(spec.base)
    groups = list(spec.raw.get("naming") or [])
    if groups:
        write_result(spec, {"names": named(runtime, groups)})
        emit("judge.done", f"Named {len(groups)} failure modes", progress=1.0, device=runtime.device)
        return
    scores: dict[str, float] = {}
    reasons: dict[str, str] = {}
    for start in range(0, len(items), BATCH_SIZE):
        batch = items[start : start + BATCH_SIZE]
        prompts = [runtime.render(messages_for(rubric, item, instructions)) for item in batch]
        for item, completion in zip(batch, runtime.generate(prompts, None, VERDICT_TOKENS), strict=True):
            text = answer_text(runtime.spec, completion.text)
            value = grade_value(text)
            if value is None:
                continue
            scores[item.key] = value
            reason = reason_of(text)
            if reason:
                reasons[item.key] = reason
        done = start + len(batch)
        emit(
            "judge.progress",
            f"Judged {done} of {len(items)} answers",
            progress=done / max(len(items), 1),
            done=done,
            total=len(items),
        )
    write_result(spec, {"scores": scores, "reasons": reasons})
    emit(
        "judge.done",
        f"Scored {len(scores)} of {len(items)} answers",
        progress=1.0,
        scored=len(scores),
        total=len(items),
        device=runtime.device,
    )


if __name__ == "__main__":
    cap_to_grant()
    run_child(main)

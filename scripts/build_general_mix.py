import gzip
import hashlib
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from minibrain.tasks.general_ability import SUITES, suite_rows
from minibrain.tasks.general_mix import MIX

SOURCE = (
    "https://huggingface.co/datasets/OpenAssistant/oasst2/resolve/179dd21fc55192153d94adb0e0ce8f69e222bf75/"
    "2023-11-05_oasst2_ready.trees.jsonl.gz"
)
LANGUAGE = "en"
PROMPT_CHARS = (10, 600)
ANSWER_CHARS = (40, 2000)
LEAST_QUALITY = 0.5
MOST_FAILS_TASK = 0.3
MOST_FLAGGED = 0.2
MOST_TOXICITY = 0.2
LEFT_OUT = re.compile(
    r"open ?assistant|laion|chatgpt|gpt-?[34]|as an ai|i am an ai|i'm an ai|language model|https?://", re.IGNORECASE
)
NEVER_FLAGGED = ("spam", "pii", "hate_speech", "sexual_content")
USAGE = "usage: python -m scripts.build_general_mix <2023-11-05_oasst2_ready.trees.jsonl.gz>"


def label(message: dict[str, Any], name: str) -> float:
    return float(((message.get("labels") or {}).get(name) or {}).get("value", 0.0))


def clean(message: dict[str, Any]) -> bool:
    return (
        bool(message.get("review_result"))
        and not message.get("deleted")
        and not message.get("synthetic")
        and message.get("lang") == LANGUAGE
        and all(label(message, name) == 0 for name in NEVER_FLAGGED)
        and label(message, "not_appropriate") < MOST_FLAGGED
        and label(message, "lang_mismatch") < MOST_FLAGGED
        and float((message.get("detoxify") or {}).get("toxicity", 0.0)) < MOST_TOXICITY
    )


def within(text: str, bounds: tuple[int, int]) -> bool:
    return bounds[0] <= len(text) <= bounds[1]


def best_reply(prompt: dict[str, Any]) -> dict[str, Any] | None:
    found = [reply for reply in prompt.get("replies") or [] if reply.get("rank") == 0 and clean(reply)]
    if not found:
        return None
    reply = found[0]
    if label(reply, "quality") < LEAST_QUALITY or label(reply, "fails_task") >= MOST_FAILS_TASK:
        return None
    return reply


def normalised(text: str) -> str:
    return " ".join(text.lower().split())


def scored_prompts() -> set[str]:
    return {normalised(str(row["prompt"])) for suite in SUITES for row in suite_rows(suite.key)}


def pairs(trees: Path) -> Iterator[dict[str, str]]:
    scored = scored_prompts()
    with gzip.open(trees, "rt", encoding="utf-8") as lines:
        for line in lines:
            tree = json.loads(line)
            prompt = tree["prompt"]
            if tree.get("tree_state") != "ready_for_export" or not clean(prompt):
                continue
            reply = best_reply(prompt)
            if reply is None:
                continue
            question, answer = prompt["text"].strip(), reply["text"].strip()
            if not within(question, PROMPT_CHARS) or not within(answer, ANSWER_CHARS):
                continue
            if LEFT_OUT.search(question) or LEFT_OUT.search(answer) or normalised(question) in scored:
                continue
            yield {"id": f"oasst2-{reply['message_id']}", "prompt": question, "answer": answer}


def order(row: dict[str, str]) -> str:
    return hashlib.sha256(row["id"].encode()).hexdigest()


def main(arguments: list[str]) -> int:
    if len(arguments) != 1:
        print(USAGE, file=sys.stderr)
        return 2
    rows = sorted(pairs(Path(arguments[0])), key=order)
    lines = [json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows]
    MIX.path.parent.mkdir(parents=True, exist_ok=True)
    MIX.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    digest = hashlib.sha256(MIX.path.read_bytes()).hexdigest()
    print(f"{MIX.name} v{MIX.version}: {len(rows)} rows from {SOURCE}, sha256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

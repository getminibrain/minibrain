import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as parquet

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "minibrain" / "tasks" / "general"
ROWS = 200
LETTERS = "ABCD"
LONGEST_WORDS = 300
SOURCES = {
    "instructions": "https://huggingface.co/datasets/google/IFEval/resolve/main/ifeval_input_data.jsonl",
    "maths": "https://huggingface.co/datasets/openai/gsm8k/resolve/main/main/test-00000-of-00001.parquet",
    "knowledge": "https://huggingface.co/datasets/cais/mmlu/resolve/main/all/test-00000-of-00001.parquet",
}
UNSUPPORTED = {"language:response_language"}
USAGE = "usage: build_general_suite.py <ifeval_input_data.jsonl> <gsm8k test.parquet> <mmlu all test.parquet>"


def order(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def short_enough(row: dict) -> bool:
    return not any(
        name == "length_constraints:number_words"
        and kwargs.get("relation") == "at least"
        and int(kwargs["num_words"]) > LONGEST_WORDS
        for name, kwargs in zip(row["instruction_id_list"], row["kwargs"], strict=True)
    )


def instructions(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    kept = [row for row in rows if not UNSUPPORTED.intersection(row["instruction_id_list"]) and short_enough(row)]
    chosen = sorted(kept, key=lambda row: order(str(row["key"])))[:ROWS]
    return [
        {
            "id": f"ifeval-{row['key']}",
            "prompt": row["prompt"],
            "checks": [
                {"id": name, "kwargs": {key: value for key, value in kwargs.items() if value is not None}}
                for name, kwargs in zip(row["instruction_id_list"], row["kwargs"], strict=True)
            ],
        }
        for row in sorted(chosen, key=lambda row: row["key"])
    ]


def final_number(solution: str) -> str:
    return solution.rsplit("####", 1)[1].strip().replace(",", "")


def maths(path: Path) -> list[dict]:
    rows = parquet.read_table(path).to_pylist()
    indexed = list(enumerate(rows))
    chosen = sorted(indexed, key=lambda item: order(item[1]["question"]))[:ROWS]
    return [
        {"id": f"gsm8k-test-{index}", "prompt": row["question"], "answer": final_number(row["answer"])}
        for index, row in sorted(chosen, key=lambda item: item[0])
    ]


def knowledge(path: Path) -> list[dict]:
    rows = parquet.read_table(path).to_pylist()
    by_subject: dict[str, list[tuple[int, dict]]] = defaultdict(list)
    for index, row in enumerate(rows):
        by_subject[row["subject"]].append((index, row))
    queues = {
        subject: sorted(items, key=lambda item: order(item[1]["question"])) for subject, items in by_subject.items()
    }
    chosen: list[tuple[int, dict]] = []
    while len(chosen) < ROWS:
        for subject in sorted(queues):
            if queues[subject] and len(chosen) < ROWS:
                chosen.append(queues[subject].pop(0))
    return [
        {
            "id": f"mmlu-test-{index}",
            "subject": row["subject"],
            "prompt": row["question"],
            "choices": list(row["choices"]),
            "answer": LETTERS[int(row["answer"])],
        }
        for index, row in sorted(chosen, key=lambda item: item[0])
    ]


def write(name: str, rows: list[dict]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows]
    (OUT / f"{name}.jsonl").write_text("\n".join(lines) + "\n")
    print(f"{name}: {len(rows)} rows from {SOURCES[name]}")


def main(arguments: list[str]) -> int:
    if len(arguments) != 3:
        print(USAGE, file=sys.stderr)
        return 2
    ifeval, gsm8k, mmlu = (Path(item) for item in arguments)
    write("instructions", instructions(ifeval))
    write("maths", maths(gsm8k))
    write("knowledge", knowledge(mmlu))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

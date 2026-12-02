import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from minibrain.data.mapping import ColumnMap, mapping_sql
from minibrain.data.splits import read_split
from minibrain.ml import train
from minibrain.ml.context import JobSpec
from minibrain.registry.files import dataset_version_location
from minibrain.registry.models import JobKind, Version
from minibrain.tasks.examples import Example, Turn, with_passages
from minibrain.tasks.graders import Citations
from minibrain.tasks.judge import conversation_of
from minibrain.tasks.layout import QUESTION, placeholder
from minibrain.tasks.prompting import Prompting
from minibrain.tasks.service import grounded
from minibrain.tasks.sources import Source, passages_in, with_sources
from tests.conftest import Harness, fake_adapter
from tests.test_answer import key
from tests.test_flow import TIMING, create_on_data

SLUG = "handbook"
TOPICS = [
    ("annual leave", "Leave policy", "Staff get 25 days of paid annual leave each year."),
    ("parental leave", "Parental leave", "Parents get 26 weeks of paid parental leave."),
    ("sick pay", "Sick pay", "Sick pay covers 10 days at full pay each year."),
    ("remote work", "Remote work", "Staff may work remotely three days each week."),
]
MAPPING = {"inputs": ["question"], "context": ["passages"], "answers": ["answer"], "skip_empty": True}


def topic(index: int) -> tuple[str, str, str]:
    return TOPICS[index % len(TOPICS)]


def question(index: int) -> str:
    return f"What is the rule on {topic(index)[0]} for team {index}?"


def rag_rows(count: int = 60) -> bytes:
    found = [
        {
            "question": question(index),
            "passages": [
                {"title": topic(index)[1], "text": topic(index)[2]},
                {"title": topic(index + 1)[1], "text": topic(index + 1)[2]},
            ],
            "answer": f"{topic(index)[2].rstrip('.')} [1].",
        }
        for index in range(count)
    ]
    return "\n".join(json.dumps(row) for row in found).encode() + b"\n"


def create_handbook(harness: Harness) -> dict[str, Any]:
    files = {"file": ("handbook.jsonl", rag_rows(), "application/octet-stream")}
    source = harness.client.post("/api/sources", files=files)
    assert source.status_code == 201, source.text
    body = {"name": "Handbook questions", "source_id": source.json()["id"], "mapping": MAPPING}
    dataset = harness.client.post("/api/datasets", json=body)
    assert dataset.status_code == 201, dataset.text
    assert dataset.json()["dataset_version"]["rows"] == 60
    created = harness.client.post(
        "/api/models", json={"name": "Handbook", "preset": "answer", "dataset": dataset.json()["slug"]}
    )
    assert created.status_code == 201, created.text
    return created.json()


def splits_of(harness: Harness, number: int) -> tuple[str, dict[str, list[Example]]]:
    with harness.sessions() as session:
        version = session.query(Version).filter(Version.number == number).one()
        assert version.dataset_version is not None
        location = dataset_version_location(session, harness.app.state.store, version.dataset_version)
    return location, {name: read_split(location, name) for name in ("golden", "eval", "train")}


def answer_eval(harness: Harness, answers: dict[str, list[str]]) -> dict[str, Any]:
    claim = harness.claim([JobKind.EVAL])
    assert claim is not None, "no eval job queued"
    body = {"token": claim["token"], "result": {"metrics": TIMING, "answers": answers}, "outputs": {}}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204
    return claim


def expected_answers(splits: dict[str, list[Example]]) -> dict[str, list[str]]:
    return {name: [example.expected for example in splits[name]] for name in ("golden", "eval")}


def held_out_scores(harness: Harness, number: int) -> dict[str, float]:
    found = next(item for item in harness.client.get(f"/api/models/{SLUG}/versions").json() if item["number"] == number)
    return {item["metric"]: item["value"] for item in found["held_out"]["scores"]}


def layout(harness: Harness, number: int) -> dict[str, Any]:
    found = harness.client.get(f"/api/models/{SLUG}/versions/{number}/prompt-layout")
    assert found.status_code == 200, found.text
    return found.json()


def test_context_columns_lay_their_passages_out_as_numbered_sources() -> None:
    with duckdb.connect() as connection:
        connection.execute(
            "CREATE TABLE rag AS SELECT * FROM (VALUES "
            "('Q1?', 'plain text', ['first', 'second'], '[\"x\", {\"title\": \"Own\", \"text\": \"y\"}]', 'A1'), "
            "('Q2?', NULL, [], 'not json', 'A2'), "
            "('Q3?', '   ', NULL, NULL, 'A3')"
            ") v(question, note, chunks, found, answer)"
        )
        mapping = ColumnMap(inputs=("question",), context=("note", "chunks", "found"), answers=("answer",))
        rows = connection.execute(f"SELECT input FROM ({mapping_sql(mapping, ['rag'])}) ORDER BY input").fetchall()
    first, second, third = (str(row[0]) for row in rows)
    passages = [
        Source(1, "note", "", 0, "plain text"),
        Source(2, "chunks", "", 0, "first"),
        Source(3, "chunks", "", 0, "second"),
        Source(4, "found", "", 0, "x"),
        Source(5, "Own", "", 0, "y"),
    ]
    assert first == with_sources("Q1?", passages)
    assert passages_in(first) == ("Q1?", tuple(passages))
    assert second == with_sources("Q2?", [Source(1, "found", "", 0, "not json")])
    assert third == "Q3?" and passages_in(third) == ("Q3?", ())
    assert first.startswith("Q1?\n\nSources:\n\n[1] note\nplain text\n\n[2] chunks\nfirst\n\n")


def test_a_message_without_numbered_sources_carries_no_passages() -> None:
    for text in (
        "How do I reset my password?",
        "Sources:\n\n[1] t\nx",
        "Q\n\nSources:\n\n[2] t\nx",
        "Q\n\nSources:\n\n[1] t",
    ):
        assert passages_in(text) == (text, ())
    plain = with_passages(Example(turns=(Turn("user", "How do I reset my password?"),), expected="Reset it."))
    assert plain.sources == ()


def test_the_page_shows_the_layout_the_trainer_used(harness: Harness, tmp_path: Path) -> None:
    create_handbook(harness)
    _, splits = splits_of(harness, 0)
    answer_eval(harness, expected_answers(splits))
    trained = harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "lora", "max_rows": 100})
    assert trained.status_code == 201, trained.text
    claim = harness.claim([JobKind.TRAIN])
    assert claim is not None
    spec = JobSpec(raw=claim["params"], result_path=tmp_path / "result.json")
    prompting = Prompting.from_dict(spec.raw["prompting"])
    shown = layout(harness, 1)
    assert shown["passages"] is True and (shown["fewest"], shown["most"]) == (2, 2)
    for example in splits["train"]:
        prompt = train.example_rows(spec, prompting, example)[-1]["prompt"]
        assert prompt[0] == {"role": "system", "content": shown["system"]}
        asked, passages = passages_in(prompt[-1]["content"])
        assert asked.startswith("What is the rule on") and [source.number for source in passages] == [1, 2]
        assert prompt[-1]["content"] == with_sources(asked, passages)
    assert shown["message"] == with_sources(QUESTION, [placeholder(1), placeholder(2)])
    assert shown["message"] == "<question>\n\nSources:\n\n[1] <title 1>\n<passage 1>\n\n[2] <title 2>\n<passage 2>"
    assert shown["request"] == {"model": f"{SLUG}@1", "messages": [{"role": "user", "content": shown["message"]}]}
    assert {item["title"] for item in shown["titles"]} <= {title for _, title, _ in TOPICS}
    assert shown["changed"] == {"number": 0, "parts": ["system"]}
    assert layout(harness, 0)["changed"] is None
    adapter = harness.upload(fake_adapter(), "adapter", "tar", "adapter")
    body = {"token": claim["token"], "result": {"summary": {"epochs": 1}}, "outputs": {"adapter": adapter}}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204
    eval_claim = harness.claim([JobKind.EVAL])
    assert eval_claim is not None and all(not rows for rows in eval_claim["params"]["sources"]["eval"])


def test_a_version_without_passages_shows_no_layout(harness: Harness) -> None:
    created = create_on_data(harness)
    found = harness.client.get(f"/api/models/{created['slug']}/versions/0/prompt-layout")
    assert found.status_code == 200 and found.json()["passages"] is False and found.json()["request"] is None


def test_citations_are_scored_on_the_passages_from_the_data(harness: Harness) -> None:
    create_handbook(harness)
    _, splits = splits_of(harness, 0)
    answers = expected_answers(splits)
    rows = splits["eval"]
    answers["eval"][0] = passages_in(rows[0].question)[1][0].text.rstrip(".") + " [1]."
    answers["eval"][1] = "The documents do not say."
    answers["eval"][2] = "Interns are paid weekly in gold coins [2]."
    claim = answer_eval(harness, answers)
    assert all(not rows for rows in claim["params"]["sources"]["eval"])
    scores = held_out_scores(harness, 0)
    total = len(rows)
    assert scores["cited"] == pytest.approx((total - 1) / total)
    assert scores["citation_support"] == pytest.approx((total - 2) / total)
    shown = harness.client.get(f"/api/models/{SLUG}/versions/0/answers").json()["examples"]
    by_answer = {row["version"]["answer"]: row["version"] for row in shown}
    wrong = by_answer["Interns are paid weekly in gold coins [2]."]
    assert [(item["number"], item["cited"], item["supports"]) for item in wrong["sources"]] == [
        (1, False, None),
        (2, True, False),
    ]
    assert wrong["scores"] == {
        "text_similarity": wrong["scores"]["text_similarity"],
        "citation_support": 0.0,
        "cited": 1.0,
    }
    assert all("Sources:" not in row["messages"][-1]["content"] for row in shown)
    right = by_answer[answers["eval"][0]]
    assert right["sources"][0]["title"] == passages_in(rows[0].question)[1][0].title and right["sources"][0]["supports"]


def test_index_chunk_scoring_is_unchanged() -> None:
    chunks = (
        Source(1, "Leave policy", "policies/leave.md", 412, "Staff get 25 days of paid annual leave each year.", 1.0),
        Source(2, "Sick pay", "policies/sick.md", 7, "Sick pay covers 10 days at full pay each year.", 0.5),
    )
    asked = Example(turns=(Turn("user", "How much leave do staff get?"),), expected="25 days [1].")
    from_index = grounded({"eval": [asked]}, {"eval": [[source.as_dict() for source in chunks]]})["eval"][0]
    assert from_index.sources == chunks
    grader = Citations()
    assert grader.score("Staff get 25 days of paid annual leave each year [1].", from_index) == {
        "citation_support": 1.0,
        "cited": 1.0,
    }
    assert grader.score("Staff get 25 days [2].", from_index) == {"citation_support": 0.0, "cited": 1.0}
    assert grader.score("25 days.", from_index) == {"citation_support": 0.0, "cited": 0.0}
    assert grader.score("25 days.", asked) == {}
    assert conversation_of(from_index).startswith("Sources:\n\n[1] Leave policy\n")
    carried = with_passages(
        Example(turns=(Turn("user", with_sources("How much leave do staff get?", chunks)),), expected="25 days [1].")
    )
    kept = grounded({"eval": [carried]}, {"eval": [[]]})["eval"][0]
    assert [(source.number, source.title, source.text) for source in kept.sources] == [
        (source.number, source.title, source.text) for source in chunks
    ]
    answer = "Staff get 25 days of paid annual leave each year [1]."
    assert grader.score(answer, kept) == grader.score(answer, from_index)
    assert conversation_of(kept) == carried.input


def test_the_gateway_cites_the_passages_a_message_carries(harness: Harness) -> None:
    create_handbook(harness)
    _, splits = splits_of(harness, 0)
    answer_eval(harness, expected_answers(splits))
    passages = [Source(1, "Leave policy", "", 0, TOPICS[0][2]), Source(2, "Sick pay", "", 0, TOPICS[2][2])]
    message = with_sources("How much leave do staff get?", passages)
    harness.backend.output = "Staff get 25 days of paid annual leave each year [1]."
    body = {"model": f"{SLUG}@0", "messages": [{"role": "user", "content": message}]}
    found = harness.client.post("/v1/chat/completions", headers=key(harness), json=body)
    assert found.status_code == 200, found.text
    citations = found.json()["citations"]
    assert [(item["index"], item["title"], item["cited"]) for item in citations] == [
        (1, "Leave policy", True),
        (2, "Sick pay", False),
    ]
    sent = harness.backend.requests[-1].messages
    assert "Sources:" not in sent[0]["content"] and sent[-1] == {"role": "user", "content": message}
    plain = harness.client.post(
        "/v1/chat/completions",
        headers=key(harness),
        json={"model": f"{SLUG}@0", "messages": [{"role": "user", "content": "How much leave do staff get?"}]},
    )
    assert plain.status_code == 200 and plain.json()["citations"] == []


def test_a_passages_column_is_proposed_as_context(harness: Harness) -> None:
    files = {"file": ("handbook.jsonl", rag_rows(), "application/octet-stream")}
    source = harness.client.post("/api/sources", files=files).json()
    found = harness.client.post("/api/data/mappings/proposal", json={"source_ids": [source["id"]], "preset": "answer"})
    assert found.status_code == 200, found.text
    mapping = found.json()["mapping"]
    assert (mapping["inputs"], mapping["context"], mapping["answers"]) == (["question"], ["passages"], ["answer"])

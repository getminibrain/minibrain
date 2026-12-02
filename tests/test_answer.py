import json
import secrets
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from minibrain.auth.roles import Role
from minibrain.gateway.grounding import NOT_COVERED
from minibrain.gateway.standalone import create_gateway_app
from minibrain.models.hardware import GIB
from minibrain.policy import PREFIX
from minibrain.presets import preset
from minibrain.registry.models import Artifact, IndexChunk, IndexDocument, JobKind, ModelIndex, User
from minibrain.registry.settings_store import write
from minibrain.storage import Space
from minibrain.tasks.contracts import FREE_TEXT
from minibrain.tasks.examples import single
from minibrain.tasks.graders import Citations, Scored, supports
from minibrain.tasks.prompting import Prompting
from minibrain.tasks.sources import Source
from tests.conftest import FakeBackend, Harness
from tests.fake_embedder import FakeEmbedder, fake_embedder
from tests.test_extract import answer_all, dataset_of
from tests.test_gateway import Down
from tests.test_general import judge, versions
from tests.test_retrieval import DOCUMENTS, SALARIES, SLUG, create_answerer, questions_csv, sync, upload

MODEL = f"{SLUG}@0"
LEAVE = "How many days of annual leave do staff get?"
BANDS = "What does engineer band 3 pay in pounds?"
JUDGE = "qwen3-0.6b"


@pytest.fixture
def embedder() -> Iterator[FakeEmbedder]:
    with fake_embedder() as found:
        yield found


def indexed(harness: Harness) -> None:
    create_answerer(harness)
    upload(harness, DOCUMENTS)
    upload(harness, {"salaries.md": SALARIES}, labels="hr")
    sync(harness)
    answer_all(harness)


def key(harness: Harness, labels: list[str] | None = None, everything: bool = False) -> dict[str, str]:
    body = {
        "name": f"app-{secrets.token_hex(4)}",
        "models": [{"kind": "custom", "key": SLUG}],
        "document_labels": labels or [],
        "all_documents": everything,
    }
    created = harness.client.post("/api/keys", json=body)
    assert created.status_code == 201, created.text
    return {"Authorization": f"Bearer {created.json()['secret']}"}


def ask(harness: Harness, headers: dict[str, str], question: str, **extra: Any) -> dict[str, Any]:
    body = {"model": MODEL, "messages": [{"role": "user", "content": question}]} | extra
    found = harness.client.post("/v1/chat/completions", headers=headers, json=body)
    assert found.status_code == 200, found.text
    return found.json()


def system_prompt(harness: Harness) -> str:
    return str(harness.backend.requests[-1].messages[0]["content"])


def test_the_gateway_adds_the_top_chunks_and_returns_citations(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    harness.backend.output = "Staff get 25 days of paid annual leave each year [1]."
    found = ask(harness, key(harness), LEAVE)
    citations = found["citations"]
    assert citations[0]["title"] == "Leave policy" and citations[0]["cited"]
    assert citations[0]["index"] == 1 and citations[0]["document"] == "leave.md" and citations[0]["score"] == 1.0
    assert not any(item["cited"] for item in citations[1:])
    assert "Salary bands" not in {item["title"] for item in citations}
    prompt = system_prompt(harness)
    assert "cite the sources" in prompt and "Sources:\n\n[1] Leave policy\n" in prompt
    assert harness.backend.requests[-1].messages[-1] == {"role": "user", "content": LEAVE}


def test_key_labels_and_request_groups_decide_which_chunks_a_call_sees(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    indexed(harness)
    titles = {item["title"] for item in ask(harness, key(harness), BANDS)["citations"]}
    assert "Salary bands" not in titles
    hr = key(harness, ["hr"])
    assert ask(harness, hr, BANDS)["citations"][0]["title"] == "Salary bands"
    narrowed = ask(harness, hr, BANDS, retrieval={"groups": ["sales"]})
    assert "Salary bands" not in {item["title"] for item in narrowed["citations"]}
    everything = key(harness, everything=True)
    assert ask(harness, everything, BANDS)["citations"][0]["title"] == "Salary bands"
    builder = harness.person(Role.BUILDER)
    body = {"name": "wide", "models": [{"kind": "custom", "key": SLUG}], "all_documents": True}
    assert builder.post("/api/keys", json=body).status_code == 403
    keys = harness.client.get("/api/keys").json()
    labelled = next(item for item in keys if item["document_labels"] == ["hr"])
    changed = harness.client.put(f"/api/keys/{labelled['id']}/documents", json={"document_labels": ["it", "it"]})
    assert changed.status_code == 200 and changed.json()["document_labels"] == ["it"]
    assert "Salary bands" not in {item["title"] for item in ask(harness, hr, BANDS)["citations"]}
    events = harness.client.get("/api/audit").json()["events"]
    assert any(event["action"] == "key.documents" for event in events)


def test_the_token_budget_and_top_k_bound_the_context(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    assert harness.client.put(f"/api/models/{SLUG}/index", json={"top_k": 1}).status_code == 200
    assert len(ask(harness, key(harness), LEAVE)["citations"]) == 1
    long = "Annual leave rules. " + "Leave requests need two weeks of notice from every staff member. " * 15
    upload(harness, {"long.md": long})
    sync(harness)
    budget = harness.client.put(f"/api/models/{SLUG}/index", json={"top_k": 5, "context_tokens": 100})
    assert budget.status_code == 200
    found = ask(harness, key(harness), "leave requests notice")["citations"]
    assert found and all(len(item["text"]) // 4 < 100 for item in found)
    assert sum(len(item["text"]) for item in found) // 4 <= 100
    assert "two weeks of notice" not in system_prompt(harness)


def test_required_retrieval_does_not_call_the_model_without_supporting_chunks(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    indexed(harness)
    assert harness.client.put(f"/api/models/{SLUG}/index", json={"retrieval": "required"}).status_code == 200
    calls = len(harness.backend.requests)
    found = ask(harness, key(harness), "quantum chromodynamics lattice")
    assert found["choices"][0]["message"]["content"] == NOT_COVERED
    assert found["citations"] == [] and len(harness.backend.requests) == calls
    assert ask(harness, key(harness), LEAVE)["citations"][0]["title"] == "Leave policy"
    assert len(harness.backend.requests) == calls + 1
    off = harness.client.put(f"/api/models/{SLUG}/index", json={"retrieval": "off"})
    assert off.status_code == 200
    plain = ask(harness, key(harness), LEAVE)
    assert "citations" not in plain and "Sources:" not in system_prompt(harness)


def test_a_streamed_answer_carries_citations_on_its_last_chunk(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    harness.backend.output = "25 days [1]."
    body = {"model": MODEL, "messages": [{"role": "user", "content": LEAVE}], "stream": True}
    with harness.client.stream("POST", "/v1/chat/completions", headers=key(harness), json=body) as reply:
        lines = [line for line in reply.iter_lines() if line.startswith("data: {")]
    chunks = [json.loads(line.removeprefix("data: ")) for line in lines]
    ending = next(chunk for chunk in chunks if chunk["choices"] and chunk["choices"][0]["finish_reason"])
    assert ending["citations"][0]["title"] == "Leave policy" and ending["citations"][0]["cited"]
    assert all("citations" not in chunk for chunk in chunks if chunk is not ending)


def test_the_playground_searches_as_the_signed_in_person(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    body = {"model": MODEL, "messages": [{"role": "user", "content": BANDS}]}
    admin = harness.client.post("/api/playground/chat/completions", json=body).json()
    assert admin["citations"][0]["title"] == "Salary bands"
    viewer = harness.person(Role.VIEWER, "reader@example.com")
    titles = {item["title"] for item in viewer.post("/api/playground/chat/completions", json=body).json()["citations"]}
    assert "Salary bands" not in titles
    with harness.sessions() as session:
        user = session.query(User).filter(User.email == "reader@example.com").one()
        user.groups = ["hr"]
        session.commit()
    grouped = viewer.post("/api/playground/chat/completions", json=body).json()
    assert grouped["citations"][0]["title"] == "Salary bands"


def test_a_standalone_gateway_asks_main_for_chunks(harness: Harness, embedder: FakeEmbedder, tmp_path: Path) -> None:
    indexed(harness)
    headers = key(harness)
    token = harness.settings.secret("gateway_token")
    backend = FakeBackend(output="25 days [1].")
    app = create_gateway_app(
        "http://main", token, tmp_path / "gw", http=harness.client, backend=backend, background=False
    )
    assert app.state.gateway_config.poll(0)
    body = {"model": MODEL, "messages": [{"role": "user", "content": LEAVE}]}
    with TestClient(app) as gateway:
        found = gateway.post("/v1/chat/completions", headers=headers, json=body).json()
    assert found["citations"][0]["title"] == "Leave policy"
    assert "[1] Leave policy" in str(backend.requests[-1].messages[0]["content"])
    offline = create_gateway_app("http://main", token, tmp_path / "gw", http=Down(), backend=backend, background=False)
    with TestClient(offline) as gateway:
        answered = gateway.post("/v1/chat/completions", headers=headers, json=body)
        assert answered.status_code == 200 and answered.json()["citations"] == []
    assert harness.client.put(f"/api/models/{SLUG}/index", json={"retrieval": "required"}).status_code == 200
    assert app.state.gateway_config.poll(0)
    required = create_gateway_app("http://main", token, tmp_path / "gw", http=Down(), backend=backend, background=False)
    with TestClient(required) as gateway:
        refused = gateway.post("/v1/chat/completions", headers=headers, json=body)
    assert refused.status_code == 503 and "cannot be searched" in refused.text


def test_the_answer_preset_grounds_its_prompt_and_grades_citations() -> None:
    answer = preset("answer")
    assert (answer.label, answer.contract, answer.view, answer.retrieval, answer.shots) == (
        "Answer",
        "text",
        "answer",
        "on",
        False,
    )
    assert [item["name"] for item in answer.default_graders(FREE_TEXT)] == ["text_similarity", "citations"]
    judged = answer.default_graders(FREE_TEXT, judged=True)
    assert judged[0]["name"] == "judge" and "Grounded" in judged[0]["rubric"]
    sources = (
        Source(1, "Leave policy", "leave.md", 4, "Staff get 25 days of paid annual leave each year."),
        Source(2, "Expenses", "expenses.md", 5, "Claim travel expenses within 30 days."),
    )
    example = replace(single(LEAVE, "25 days [1]."), sources=sources)
    grader = Citations()
    right = grader.score("Staff get 25 days of paid annual leave [1].", example)
    wrong = grader.score("Staff get 25 days of paid annual leave [2].", example)
    missing = grader.score("Staff get 25 days.", example)
    assert (right, wrong, missing) == (
        {"citation_support": 1.0, "cited": 1.0},
        {"citation_support": 0.0, "cited": 1.0},
        {"citation_support": 0.0, "cited": 0.0},
    )
    assert grader.score("anything [1]", single(LEAVE, "x")) == {}
    rows = [Scored(example, "a", right), Scored(example, "b", missing), Scored(single("q", "a"), "c", {})]
    summary = grader.summarize(rows)
    assert summary.metrics == {"citation_support": 0.5, "cited": 0.5}
    assert summary.report == {"checked": 2, "without_sources": 1}
    assert supports("Staff get 25 days of paid annual leave [1].", sources[0])
    messages = Prompting("Answer from the sources.", FREE_TEXT).messages([{"role": "user", "content": LEAVE}], sources)
    assert messages[0]["content"].startswith("Answer from the sources.\n\nSources:\n\n[1] Leave policy\n")


def test_an_answer_model_is_judged_on_its_sources_and_shows_them_beside_each_answer(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    assert harness.client.put("/api/settings/judge", json={"model": JUDGE}).status_code == 200
    created = create_answerer(harness)
    assert [item["name"] for item in created["graders"]] == ["judge", "text_similarity", "citations"]
    upload(harness, DOCUMENTS)
    sync(harness)
    answer_all(harness)
    claim = judge(harness, 0.75, "Grounded in source 1.")
    assert "Grounded" in claim["params"]["rubric"]
    assert claim["params"]["items"][0]["conversation"].startswith("Sources:\n\n[1] ")
    scored = versions(harness, SLUG)[0]
    assert (scored["status"], scored["main_metric"], scored["score"]) == ("ready", "judge", 0.75)
    found = harness.client.get(f"/api/models/{SLUG}/versions/0/answers").json()
    first = found["examples"][0]["version"]
    assert first["sources"] and first["sources"][0]["number"] == 1
    assert {"citation_support", "cited", "text_similarity", "judge"} <= set(first["scores"])
    cited_sources = [source for source in first["sources"] if source["cited"]]
    assert cited_sources and all(source["supports"] is not None for source in cited_sources)
    assert all(source["supports"] is None for source in first["sources"] if not source["cited"])
    assert first["reason"] == "Grounded in source 1."


def test_a_resync_does_not_rescore_and_a_new_version_retrieves_again(harness: Harness, embedder: FakeEmbedder) -> None:
    create_answerer(harness)
    upload(harness, DOCUMENTS)
    sync(harness)
    answer_all(harness)
    asked = embedder.asked
    sync(harness)
    assert harness.claim([JobKind.EVAL]) is None
    added = harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "prompt"})
    assert added.status_code == 201, added.text
    claim = harness.claim([JobKind.EVAL])
    assert claim is not None and claim["params"]["sources"]["eval"]
    assert embedder.asked > asked


def test_moving_a_model_to_answer_gives_it_an_index_and_deleting_it_drops_the_index(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    dataset = create_answerer(harness)["dataset"]
    upload(harness, {"leave.md": DOCUMENTS["leave.md"]})
    sync(harness)
    answer_all(harness)
    with harness.sessions() as session:
        artifact = session.query(Artifact).filter(Artifact.kind == "document").one().id
    assert harness.client.delete(f"/api/models/{SLUG}").status_code in (200, 202, 204)
    harness.settle()
    with harness.sessions() as session:
        assert session.query(ModelIndex).count() == 0
        assert session.query(IndexDocument).count() == 0 and session.query(IndexChunk).count() == 0
        assert session.get(Artifact, artifact) is None
    notes = harness.client.post("/api/models", json={"name": "Notes", "dataset": dataset})
    assert notes.status_code == 201, notes.text
    assert harness.client.get("/api/models/notes/index").json()["retrieval"] == "off"
    moved = harness.client.put("/api/models/notes/contract", json={"contract": {"kind": "text"}, "preset": "answer"})
    assert moved.status_code == 200 and moved.json()["preset"] == "answer"
    assert harness.client.get("/api/models/notes/index").json()["retrieval"] == "on"


def test_a_failed_sync_is_shown_and_a_missing_embedder_asks_an_admin(
    harness: Harness, embedder: FakeEmbedder, tmp_path: Path
) -> None:
    create_answerer(harness)
    root = tmp_path / "docs"
    root.mkdir()
    (root / "leave.md").write_text(DOCUMENTS["leave.md"])
    assert harness.client.put("/api/policies/data_folders", json={"value": [str(tmp_path)]}).status_code == 200
    body = {"kind": "folder", "path": str(root)}
    assert harness.client.post(f"/api/models/{SLUG}/index/sources", json=body).status_code == 201
    assert harness.client.put("/api/policies/data_folders", json={"value": []}).status_code == 200
    status = sync(harness)
    assert status["sync_error"] == "1 of 1 sources could not be read"
    assert "Folder sources" in status["problems"][0]["problem"]
    with harness.sessions() as session:
        index = session.get(ModelIndex, 1)
        assert index is not None
        index.embedder = "not-installed"
        session.commit()
    builder = harness.person(Role.BUILDER)
    refused = builder.post(f"/api/models/{SLUG}/index/sync")
    assert refused.status_code == 409 and "not on this install" in refused.json()["detail"]


def test_an_admin_sync_downloads_the_embedding_model_first(
    harness: Harness, embedder: FakeEmbedder, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("minibrain.api.catalog.cached_fully", lambda _variant: True)
    monkeypatch.setattr("minibrain.storage.disk_space", lambda _path: Space(free=100 * GIB, total=200 * GIB))
    with harness.sessions() as session:
        write(session, f"{PREFIX}model_sources", "any")
        session.commit()
    dataset = dataset_of(harness, "questions.jsonl", questions_csv())
    body = {"name": "Handbook", "preset": "answer", "dataset": dataset}
    assert harness.client.post("/api/models", json=body).status_code == 201
    index = harness.client.get(f"/api/models/{SLUG}/index").json()
    assert (index["embedder"]["key"], index["embedder"]["state"]) == ("granite-embedding-30m-english", "missing")
    assert (index["embedder"]["license_name"], index["embedder"]["license_url"]) == (
        "Apache 2.0",
        "https://www.apache.org/licenses/LICENSE-2.0",
    )
    upload(harness, DOCUMENTS)
    refused = harness.client.post(f"/api/models/{SLUG}/index/sync")
    assert refused.status_code == 409
    assert "Review and accept the Apache 2.0 before downloading Granite Embedding 30M English" in refused.text
    assert harness.client.get(f"/api/models/{SLUG}/index").json()["embedder"]["state"] == "missing"
    sync_body = {"accept_license": True}
    waiting = harness.client.post(f"/api/models/{SLUG}/index/sync", json=sync_body).json()
    assert waiting["waiting"] == "Waiting for Granite Embedding 30M English to download"
    assert waiting["embedder"]["state"] == "pending" and waiting["job"] is None
    claim = harness.claim([JobKind.DOWNLOAD])
    assert claim is not None and claim["params"]["repo"] == "ibm-granite/granite-embedding-30m-english"
    folder = Path(claim["params"]["out"])
    for entry in claim["params"]["files"]:
        target = folder / entry["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as stream:
            stream.truncate(entry["size"])
    finished = {"token": claim["token"], "result": {"files": claim["params"]["files"]}, "outputs": {}}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", finished).status_code == 204
    assert harness.app.state.indexer.run_once()
    status = harness.client.get(f"/api/models/{SLUG}/index").json()
    assert (status["documents"], status["waiting"], status["embedder"]["state"]) == (3, None, "ready")


def test_embedding_models_are_not_chat_bases(harness: Harness, embedder: FakeEmbedder) -> None:
    create_answerer(harness)
    dataset = harness.client.get(f"/api/models/{SLUG}").json()["dataset"]
    body = {"name": "Wrong", "dataset": dataset, "base_model": "granite-embedding-30m-english"}
    refused = harness.client.post("/api/models", json=body)
    assert refused.status_code == 409 and "embedding model" in refused.json()["detail"]
    targets = harness.client.get("/api/playground/models").json()["targets"]
    assert "granite-embedding-30m-english" not in {item["name"] for item in targets}
    chat = {"model": "granite-embedding-30m-english", "messages": [{"role": "user", "content": "hi"}]}
    assert harness.client.post("/api/playground/chat/completions", json=chat).status_code == 404


BUDGET = "What is the finance travel budget in pounds next year?"
BUDGET_DOC = "# Travel budget\n\nThe finance travel budget next year is 40,000 pounds for every team."
PAY = "Salary bands"
TRAVEL = "Travel budget"
WIDER_GROUPS = (
    ["hr", "finance"],
    ["finance"],
    [" finance "],
    ["HR", "Finance"],
    ["*"],
    [""],
    ["hr, finance"],
    ["hr", "hr", "finance"],
)


def labelled(harness: Harness) -> None:
    indexed(harness)
    upload(harness, {"budget.md": BUDGET_DOC}, labels="finance")
    sync(harness)


def seen(found: dict[str, Any]) -> set[str]:
    return {item["title"] for item in found.get("citations") or []}


def test_a_request_never_widens_the_documents_its_key_reads(harness: Harness, embedder: FakeEmbedder) -> None:
    labelled(harness)
    hr, plain, everything = key(harness, ["hr"]), key(harness), key(harness, everything=True)
    assert TRAVEL in seen(ask(harness, everything, BUDGET)) and PAY in seen(ask(harness, hr, BANDS))
    for groups in WIDER_GROUPS:
        retrieval = {"groups": groups}
        assert TRAVEL not in seen(ask(harness, hr, BUDGET, retrieval=retrieval)), groups
        assert not {TRAVEL, PAY} & seen(ask(harness, plain, BUDGET, retrieval=retrieval)), groups
        assert PAY not in seen(ask(harness, plain, BANDS, retrieval=retrieval)), groups
    assert PAY in seen(ask(harness, hr, BANDS, retrieval={"groups": ["hr", "finance"]}))
    narrowed = {"groups": ["finance"]}
    assert PAY not in seen(ask(harness, everything, BANDS, retrieval=narrowed))
    assert TRAVEL in seen(ask(harness, everything, BUDGET, retrieval=narrowed))
    extra = {"groups": None, "everything": True, "all_documents": True, "labels": ["finance"]}
    reply = harness.client.post(
        "/v1/chat/completions",
        headers=plain,
        json={"model": MODEL, "messages": [{"role": "user", "content": BUDGET}], "retrieval": extra},
    )
    assert reply.status_code in (200, 422) and TRAVEL not in reply.text and "40,000" not in reply.text


def test_the_playground_never_widens_a_persons_documents(harness: Harness, embedder: FakeEmbedder) -> None:
    labelled(harness)
    viewer = harness.person(Role.VIEWER, "reader@example.com")

    def played(question: str, groups: list[str] | None) -> set[str]:
        body: dict[str, Any] = {"model": MODEL, "messages": [{"role": "user", "content": question}]}
        if groups is not None:
            body["retrieval"] = {"groups": groups}
        reply = viewer.post("/api/playground/chat/completions", json=body)
        assert reply.status_code == 200, reply.text
        return seen(reply.json())

    for groups in WIDER_GROUPS:
        assert not {TRAVEL, PAY} & played(BUDGET, groups), groups
        assert PAY not in played(BANDS, groups), groups
    with harness.sessions() as session:
        user = session.query(User).filter(User.email == "reader@example.com").one()
        user.groups = ["hr"]
        session.commit()
    assert PAY in played(BANDS, None)
    for groups in WIDER_GROUPS:
        assert TRAVEL not in played(BUDGET, groups), groups


def test_a_key_never_reads_another_models_index(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    dataset = harness.client.get(f"/api/models/{SLUG}").json()["dataset"]
    other = harness.client.post("/api/models", json={"name": "Finance Desk", "preset": "answer", "dataset": dataset})
    assert other.status_code == 201, other.text
    sent = [("files", ("budget.md", BUDGET_DOC.encode(), "text/plain"))]
    assert harness.client.post("/api/models/finance-desk/index/files", files=sent).status_code == 201
    assert harness.client.post("/api/models/finance-desk/index/sync").status_code == 200
    assert harness.app.state.indexer.run_once()
    control = harness.client.post("/api/models/finance-desk/index/search", json={"query": BUDGET})
    assert control.status_code == 200 and "40,000" in control.text
    for headers in (key(harness), key(harness, ["finance"]), key(harness, everything=True)):
        found = ask(harness, headers, BUDGET, retrieval={"groups": ["finance"]})
        assert TRAVEL not in seen(found) and "40,000" not in json.dumps(found)
        assert "40,000" not in system_prompt(harness)

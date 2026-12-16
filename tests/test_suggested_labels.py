from typing import Any

from sqlalchemy import select

from minibrain.auth.roles import Role
from minibrain.data.feedback import ORIGIN_LABELLING, UP, input_key
from minibrain.registry.models import Feedback, FeedbackStatus, IndexDocument, Model, Version, VersionStatus
from tests.conftest import Harness
from tests.test_feedback import played
from tests.test_flow import SLUG, add_version, create_with_dataset

SUGGEST = f"/api/models/{SLUG}/suggested-labels"


def labelled(harness: Harness, text: str, answer: str) -> int:
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == SLUG))
        assert model is not None
        item = Feedback(
            model_id=model.id,
            origin=ORIGIN_LABELLING,
            rating=UP,
            input=text,
            input_key=input_key(text),
            correction=answer,
            status=FeedbackStatus.PENDING,
            sent_by="GPT teacher",
            agreement=1.0,
        )
        session.add(item)
        session.commit()
        return item.id


def evaluated(harness: Harness, number: int, confusion: list[dict[str, Any]]) -> None:
    report = {
        "labels": [{"label": "bug", "support": 9}, {"label": "billing", "support": 4}],
        "confusion": confusion,
    }
    metrics = {"eval": {"examples": 20, "scores": [{"metric": "label_accuracy", "value": 0.6}]}}
    metrics["eval"]["reports"] = {"label_accuracy": report}
    with harness.sessions() as session:
        version = session.scalar(select(Version).join(Model).where(Model.slug == SLUG, Version.number == number))
        assert version is not None
        version.status = VersionStatus.READY
        version.metrics = metrics
        session.commit()


def suggested(harness: Harness, feedback_id: int) -> list[dict[str, Any]]:
    response = harness.client.get(f"/api/feedback/{feedback_id}")
    assert response.status_code == 200, response.text
    return response.json()["suggested_labels"]


def asked(client: Any, text: str, output: str | None) -> list[dict[str, Any]]:
    response = client.post(SUGGEST, json={"input": text, "output": output})
    assert response.status_code == 200, response.text
    return response.json()


def test_a_reference_answer_for_the_same_input_is_suggested_after_the_models(harness: Harness) -> None:
    create_with_dataset(harness)
    teacher = labelled(harness, "Cannot log in", "account")
    item = played(harness, "cannot  log in", "down", output="billing")
    both = [{"label": "billing", "sources": ["model"]}, {"label": "account", "sources": ["reference"]}]
    assert suggested(harness, item["id"]) == both
    assert suggested(harness, teacher) == [{"label": "account", "sources": ["reference"]}]
    assert asked(harness.client, "Cannot log in", "billing") == both
    agreed = played(harness, "cannot log in", "up", output="account")
    assert suggested(harness, agreed["id"]) == [{"label": "account", "sources": ["model", "reference"]}]
    viewer = harness.person(Role.VIEWER)
    assert asked(viewer, "Cannot log in", "billing") == [{"label": "billing", "sources": ["model"]}]


def test_the_latest_evaluation_adds_the_label_most_often_confused_with_the_answer(harness: Harness) -> None:
    create_with_dataset(harness)
    evaluated(harness, 0, [{"gold": "account", "predicted": "billing", "count": 9}])
    add_version(harness, "prompt")
    confusion = [
        {"gold": "bug", "predicted": "billing", "count": 5},
        {"gold": "billing", "predicted": "feature", "count": 4},
        {"gold": "feature", "predicted": "account", "count": 7},
        {"gold": "billing", "predicted": None, "count": 8},
    ]
    evaluated(harness, 1, confusion)
    item = played(harness, "charged twice", "down", output="billing")
    confused = {"label": "bug", "sources": ["confused"]}
    assert suggested(harness, item["id"]) == [{"label": "billing", "sources": ["model"]}, confused]
    labelled(harness, "charged twice", "bug")
    assert suggested(harness, item["id"]) == [
        {"label": "billing", "sources": ["model"]},
        {"label": "bug", "sources": ["reference"]},
        {"label": "feature", "sources": ["confused"]},
    ]
    answered = {"label": "billing", "sources": ["model"]}
    assert asked(harness.client, "the export fails", "Billing") == [answered, confused]


def test_with_neither_the_models_answer_alone_and_never_nothing(harness: Harness) -> None:
    create_with_dataset(harness)
    item = played(harness, "my invoice is wrong", "down", output="billing")
    assert suggested(harness, item["id"]) == [{"label": "billing", "sources": ["model"]}]
    sent = played(harness, "the app crashes", "down", output="", correction="bug")
    assert suggested(harness, sent["id"]) == [{"label": "bug", "sources": ["sent"]}]
    blank = played(harness, "where is my parcel", "down", output="no idea")
    assert suggested(harness, blank["id"]) == [{"label": "account", "sources": ["first"]}]
    evaluated(harness, 0, [])
    assert suggested(harness, blank["id"]) == [{"label": "bug", "sources": ["common"]}]
    detail = harness.client.get(f"/api/feedback/{item['id']}").json()
    assert detail["labels"] == ["account", "billing", "bug", "feature"]


def test_a_model_without_labels_gets_no_suggestions(harness: Harness) -> None:
    created = harness.client.post("/api/models", json={"name": "Notes", "preset": "general"})
    assert created.status_code == 201, created.text
    slug = created.json()["slug"]
    response = harness.client.post(f"/api/models/{slug}/suggested-labels", json={"input": "hi", "output": "hello"})
    assert response.status_code == 200 and response.json() == []
    assert harness.client.post(SUGGEST, json={"input": "", "output": "billing"}).status_code == 422


def test_the_reference_answer_stays_with_people_who_read_every_document_of_the_index(harness: Harness) -> None:
    create_with_dataset(harness)
    labelled(harness, "Cannot log in", "account")
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == SLUG))
        assert model is not None
        restricted = IndexDocument(
            model_id=model.id, source="s", key="k", title="t", location="l", access_groups=["hr"], content_hash="h"
        )
        session.add(restricted)
        session.commit()
    outsider = harness.person(Role.BUILDER, "outsider@example.com")
    assert asked(outsider, "Cannot log in", "billing") == [{"label": "billing", "sources": ["model"]}]
    assert {"label": "account", "sources": ["reference"]} in asked(harness.client, "Cannot log in", "billing")

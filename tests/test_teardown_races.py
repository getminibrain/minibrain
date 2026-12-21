from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from minibrain.api import model_resource, versions
from minibrain.registry.db import close_sessions, make_sessions, migrate
from minibrain.registry.models import BaseModel, BaseModelStatus, Model, Teardown, Version
from minibrain.registry.service import NotFoundError
from minibrain.teardown import delete_base, delete_custom, remove_version
from tests.conftest import ADMIN_EMAIL, Harness, needs_postgres
from tests.test_flow import SLUG
from tests.test_teardown import (
    BASE,
    add_base,
    add_custom,
    events,
    report_gateway,
    row,
    teardowns,
    trained_and_live,
    trained_version,
)

Step = Callable[[], None]


def meanwhile(monkeypatch: pytest.MonkeyPatch, step: Step) -> None:
    found = model_resource.find

    def raced(session: Session, name: str) -> Model | BaseModel:
        model = found(session, name)
        assert model.teardown is None
        step()
        return model

    monkeypatch.setattr(model_resource, "find", raced)


def base_deleted(harness: Harness, key: str = BASE) -> Step:
    def step() -> None:
        with harness.sessions() as other:
            delete_base(other, other.get_one(BaseModel, key), ADMIN_EMAIL, cascade=True)
            other.commit()

    return step


def custom_deleted(harness: Harness, slug: str) -> Step:
    def step() -> None:
        with harness.sessions() as other:
            model = other.query(Model).filter_by(slug=slug).one()
            delete_custom(other, model, ADMIN_EMAIL, undeploy=True)
            other.commit()

    return step


def and_removed(harness: Harness, started: Step) -> Step:
    def step() -> None:
        started()
        harness.settle()

    return step


def test_deleting_a_model_another_request_just_removed_answers_404(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_base(harness)
    meanwhile(monkeypatch, and_removed(harness, base_deleted(harness)))
    answer = harness.client.delete(f"/api/models/{BASE}", params={"cascade": True})
    assert answer.status_code == 404, answer.text
    assert answer.json()["detail"].startswith(f"{BASE} was deleted on ")
    assert row(harness, BASE, "base") is None and teardowns(harness) == []
    assert len(events(harness, "model.delete")) == 1


def test_two_deletes_of_one_model_at_the_same_moment_are_one_operation(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_base(harness)
    foo = add_custom(harness, "Foo")
    meanwhile(monkeypatch, base_deleted(harness))
    answer = harness.client.delete(f"/api/models/{BASE}", params={"cascade": True})
    assert answer.status_code == 202, answer.text
    assert [(item.kind, item.base_model_id or item.model_id is not None) for item in teardowns(harness)] == [
        ("delete", BASE),
        ("delete", True),
    ]
    assert len(events(harness, "model.delete")) == 2
    harness.settle()
    assert row(harness, BASE, "base") is None and row(harness, foo) is None


def test_undeploying_a_model_another_request_just_removed_answers_404(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    trained_and_live(harness)
    report_gateway(harness, [])
    meanwhile(monkeypatch, and_removed(harness, custom_deleted(harness, SLUG)))
    answer = harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": False})
    assert answer.status_code == 404, answer.text
    assert answer.json()["detail"].startswith(f"{SLUG} was deleted on ")
    assert events(harness, "model.undeploy") == []


def test_a_change_to_a_model_another_request_just_removed_answers_409(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_base(harness)
    foo = add_custom(harness, "Foo")
    meanwhile(monkeypatch, and_removed(harness, custom_deleted(harness, foo)))
    answer = harness.client.patch(f"/api/models/{foo}", json={"description": "Routes tickets"})
    assert answer.status_code == 409, answer.text
    assert answer.json() == {"detail": "Another request changed or deleted this at the same moment; reload and retry."}
    assert harness.client.get(f"/api/models/{foo}").status_code == 404


def test_deleting_a_version_another_request_just_removed_answers_404(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    trained_version(harness)
    found = versions.get_version

    def raced(model: Model, number: int) -> Version:
        version = found(model, number)
        with harness.sessions() as other:
            remove_version(other, harness.settings, other.get_one(Version, version.id))
            other.commit()
        return version

    monkeypatch.setattr(versions, "get_version", raced)
    answer = harness.client.delete(f"/api/models/{SLUG}/versions/1")
    assert answer.status_code == 404, answer.text
    assert answer.json()["detail"] == f"{SLUG} has no v1"


@pytest.fixture(params=["sqlite", pytest.param("postgres", marks=needs_postgres)])
def database(request: pytest.FixtureRequest, tmp_path: Path) -> str:
    if request.param == "postgres":
        return str(request.getfixturevalue("postgres"))
    return f"sqlite:///{tmp_path / 'races.db'}"


@pytest.fixture
def sessions(database: str) -> Iterator[sessionmaker[Session]]:
    migrate(database)
    found = make_sessions(database)
    with found() as session:
        session.add(BaseModel(id=BASE, source="download", name="Tiny", status=BaseModelStatus.AVAILABLE))
        session.commit()
    yield found
    close_sessions(found)


def test_a_delete_that_read_the_model_before_another_started_joins_it(sessions: sessionmaker[Session]) -> None:
    with sessions() as late:
        base = late.get(BaseModel, BASE)
        assert base is not None and base.teardown is None
        with sessions() as first:
            started = delete_base(first, first.get_one(BaseModel, BASE), ADMIN_EMAIL)
            first.commit()
        assert delete_base(late, base, ADMIN_EMAIL).id == started.id
        late.commit()
    with sessions() as session:
        assert [item.base_model_id for item in session.scalars(select(Teardown))] == [BASE]


def test_a_delete_that_read_the_model_before_it_was_removed_finds_nothing(sessions: sessionmaker[Session]) -> None:
    with sessions() as late:
        base = late.get(BaseModel, BASE)
        assert base is not None
        with sessions() as first:
            first.delete(first.get_one(BaseModel, BASE))
            first.commit()
        with pytest.raises(NotFoundError, match=f"No model called {BASE}"):
            delete_base(late, base, ADMIN_EMAIL)

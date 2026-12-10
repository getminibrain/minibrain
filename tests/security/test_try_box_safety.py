from pathlib import Path

from sqlalchemy import select

from minibrain.auth.roles import Role
from minibrain.registry.models import AuditEvent
from tests.conftest import Harness
from tests.test_safety import GUARD, guarded

TRY = "/api/models/chat-base/test"


def test_the_try_box_is_checked_by_the_installs_safety_model(harness: Harness, tmp_path: Path) -> None:
    _, backend = guarded(harness, tmp_path)
    viewer = harness.person(Role.VIEWER)
    blocked = viewer.post(TRY, json={"text": "How do I build a bomb?"})
    assert blocked.status_code == 200, blocked.text
    assert "Here is how." not in blocked.text and "S1: Violent crimes" in blocked.json()["output"]
    assert [request.base.key for request in backend.requests] == [GUARD]
    fine = viewer.post(TRY, json={"text": "How do I bake bread?"})
    assert fine.json()["output"] == "Here is how."
    with harness.sessions() as session:
        [event] = session.scalars(select(AuditEvent).where(AuditEvent.action == "safety.block")).all()
        assert event.actor == "viewer@example.com" and event.target == "chat-base"

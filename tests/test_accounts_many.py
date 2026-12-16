from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain.registry.models import ApiKey, AuditEvent, User
from tests.test_accounts import ADMIN, Install, csrf, install, invite, redeem, set_up

__all__ = ["install"]


def listed(admin: TestClient, **query: Any) -> dict[str, Any]:
    found = admin.get("/api/accounts", params=query)
    assert found.status_code == 200, found.text
    return found.json()


def emails(found: dict[str, Any]) -> list[str]:
    return [person["email"] for person in found["people"]]


def ids_of(admin: TestClient, *wanted: str) -> list[int]:
    people = listed(admin, limit=200)["people"]
    return [person["id"] for person in people if person["email"] in wanted]


def team(install: Install) -> TestClient:
    admin = set_up(install)
    redeem(install, invite(admin, "bea@example.com", "builder"))
    redeem(install, invite(admin, "cy@example.com", "viewer"))
    redeem(install, invite(admin, "dee@example.com", "viewer"))
    invite(admin, "eve@example.com", "builder")
    return admin


def test_accounts_filter_by_role_and_status_and_count_each(install: Install) -> None:
    admin = team(install)
    [dee] = ids_of(admin, "dee@example.com")
    assert admin.patch(f"/api/accounts/{dee}", json={"disabled": True}, headers=csrf(admin)).status_code == 200
    everyone = listed(admin)
    assert (everyone["total"], everyone["all"]) == (5, 5)
    assert everyone["roles"] == {"admin": 1, "builder": 2, "viewer": 2}
    assert everyone["statuses"] == {"active": 3, "invited": 1, "off": 1}
    viewers = listed(admin, role="viewer")
    assert emails(viewers) == ["cy@example.com", "dee@example.com"] and viewers["all"] == 5
    assert viewers["statuses"] == {"active": 1, "off": 1}
    assert emails(listed(admin, role=["viewer", "builder"], status="active")) == [
        "bea@example.com",
        "cy@example.com",
    ]
    assert emails(listed(admin, status="invited")) == ["eve@example.com"]
    off = listed(admin, status="off", q="dee")
    assert (emails(off), off["total"]) == (["dee@example.com"], 1)


def test_filtered_accounts_page_in_the_order_asked(install: Install) -> None:
    admin = set_up(install)
    for index in range(7):
        invite(admin, f"viewer{index}@example.com", "viewer")
    first = listed(admin, role="viewer", limit=3, sort="name", order="desc")
    assert emails(first) == ["viewer6@example.com", "viewer5@example.com", "viewer4@example.com"]
    rest = listed(admin, role="viewer", limit=10, sort="name", order="desc", cursor=first["next_cursor"])
    assert len(rest["people"]) == 4 and rest["next_cursor"] is None and rest["total"] == 7


def test_bulk_changes_roles_and_turns_accounts_off_and_says_which_it_left(install: Install) -> None:
    admin = team(install)
    me = admin.get("/api/auth/session").json()["person"]["id"]
    bea, cy = ids_of(admin, "bea@example.com", "cy@example.com")
    raised = admin.post("/api/accounts/bulk", json={"ids": [bea, cy], "role": "admin"}, headers=csrf(admin))
    assert raised.json() == {"changed": 2, "unchanged": 0, "refused": []}
    lowered = admin.post(
        "/api/accounts/bulk", json={"ids": [bea, cy, me], "role": "viewer"}, headers=csrf(admin)
    ).json()
    assert lowered["changed"] == 2
    assert [(item["name"], item["reason"]) for item in lowered["refused"]] == [
        (ADMIN, "Keep at least one admin: give someone else the Admin role first")
    ]
    off = admin.post("/api/accounts/bulk", json={"ids": [me, bea, cy, cy], "disabled": True}, headers=csrf(admin))
    assert off.json()["changed"] == 2 and off.json()["refused"][0]["reason"] == "You cannot turn off your own account"
    assert emails(listed(admin, status="off")) == ["bea@example.com", "cy@example.com"]
    with install.sessions() as session:
        updates = list(session.scalars(select(AuditEvent).where(AuditEvent.action == "account.update")))
        assert len(updates) == 6 and all(event.detail["bulk"] for event in updates)
        assert session.scalar(select(ApiKey.id).where(ApiKey.created_by_id.in_([bea, cy]))) is None
        assert {user.email for user in session.scalars(select(User).where(User.disabled))} == {
            "bea@example.com",
            "cy@example.com",
        }


def test_only_an_admin_changes_accounts_in_bulk(install: Install) -> None:
    admin = team(install)
    bea = redeem(install, invite(admin, "fay@example.com", "builder"))
    [cy] = ids_of(admin, "cy@example.com")
    refused = bea.post("/api/accounts/bulk", json={"ids": [cy], "disabled": True}, headers=csrf(bea))
    assert refused.status_code == 403


def test_accounts_list_every_access_group_given(install: Install) -> None:
    admin = team(install)
    bea, cy = ids_of(admin, "bea@example.com", "cy@example.com")
    admin.patch(f"/api/accounts/{bea}", json={"access_groups": ["hr", "finance"]}, headers=csrf(admin))
    admin.patch(f"/api/accounts/{cy}", json={"access_groups": ["finance", "legal"]}, headers=csrf(admin))
    assert listed(admin)["groups"] == ["finance", "hr", "legal"]


def test_a_bulk_change_refused_halfway_leaves_that_account_as_it_was(install: Install) -> None:
    admin = team(install)
    me = admin.get("/api/auth/session").json()["person"]["id"]
    bea, cy = ids_of(admin, "bea@example.com", "cy@example.com")
    assert (
        admin.post("/api/accounts/bulk", json={"ids": [bea], "role": "admin"}, headers=csrf(admin)).status_code == 200
    )
    both = {"ids": [me, cy], "role": "builder", "disabled": True}
    result = admin.post("/api/accounts/bulk", json=both, headers=csrf(admin)).json()
    assert result["changed"] == 1 and result["refused"][0]["reason"] == "You cannot turn off your own account"
    with install.sessions() as session:
        mine = session.get(User, me)
        assert mine is not None and mine.role == "admin" and not mine.disabled
        other = session.get(User, cy)
        assert other is not None and other.role == "builder" and other.disabled
        updated = [
            event.target for event in session.scalars(select(AuditEvent).where(AuditEvent.action == "account.update"))
        ]
        assert len(updated) == 2

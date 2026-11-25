"""GET /events: wiring, auth, validation and error mapping. The service is a fake (no AWS)."""
from unittest import mock

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

from core.product import CLUB, TOURNAMENT
from services.event_list_service import InvalidQuery

ACC = "acc1"
Q = {"workspace_id": "ws1", "since": "2026-11-25T05:00:00Z"}


class FakeEvents:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result or {"items": [], "next_cursor": None}, error, []

    def list_workspace(self, account_id, workspace_id, **kwargs):
        self.calls.append((account_id, workspace_id, kwargs))
        if self.error:
            raise self.error
        return self.result


class FakeAccountSvc:
    def __init__(self, account):
        self.account = account

    def get(self, account_id):
        return self.account


def no_access():
    raise HTTPException(status_code=403, detail="User does not have access to workspace ws1")


def build(svc, workspace_role="user", account=None, guarded=False):
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import events
    app = FastAPI()
    deps = [Depends(auth.RequireProduct(CLUB, soft=True))] if guarded else []
    app.include_router(events.router, dependencies=deps)
    app.dependency_overrides[di.get_event_list_service] = lambda: svc
    app.dependency_overrides[auth.get_current_user] = lambda: {"sub": "u1"}
    app.dependency_overrides[auth.get_account_id] = lambda: ACC
    app.dependency_overrides[auth.get_account_role] = lambda: "user"
    app.dependency_overrides[auth.get_workspace_role] = no_access if workspace_role is None else (lambda: workspace_role)
    if account is not None:
        app.dependency_overrides[di.get_account_service] = lambda: FakeAccountSvc(account)
    return TestClient(app)


def test_passes_account_workspace_and_query_through():
    svc = FakeEvents({"items": [{"id": "t1"}], "next_cursor": "abc"})
    res = build(svc).get("/events", params={**Q, "until": "2026-12-01T00:00:00Z", "limit": 5, "cursor": "c"})
    assert res.status_code == 200 and res.json() == {"items": [{"id": "t1"}], "next_cursor": "abc"}
    assert svc.calls == [(ACC, "ws1", {"since": Q["since"], "until": "2026-12-01T00:00:00Z", "limit": 5,
                                       "cursor": "c"})]


class FakeMemberships:
    """Same lookups as MembershipService, over a list of {account_id, workspace_id, role}."""

    def __init__(self, memberships):
        self.memberships = memberships
        self.repo = self  # MembershipService.get_user_role_in_workspace reads through `self.repo`

    def get_user_memberships(self, user_id):
        return self.memberships

    def get_user_account_memberships(self, user_id, account_id):
        return [m for m in self.memberships if m["account_id"] == account_id]

    def get_user_role_in_workspace(self, user_id, account_id, workspace_id):
        from services.membership_service import MembershipService
        return MembershipService.get_user_role_in_workspace(self, user_id, account_id, workspace_id)


def build_real(memberships, svc):
    """The REAL auth chain (account from header/query validated against memberships, workspace role lookup);
    only the JWT and the membership store are faked."""
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import events
    app = FastAPI()
    app.include_router(events.router)
    claims = mock.Mock(claims={"sub": "u1"})
    app.dependency_overrides[auth.auth] = lambda: claims
    app.dependency_overrides[di.get_membership_service] = lambda: FakeMemberships(memberships)
    app.dependency_overrides[di.get_event_list_service] = lambda: svc
    return TestClient(app)


def member(account="acc1", workspace="ws1", role="user"):
    return {"account_id": account, "workspace_id": workspace, "role": role}


def test_real_chain_member_of_the_workspace_can_list():
    svc = FakeEvents()
    assert build_real([member()], svc).get("/events", params=Q).status_code == 200
    assert svc.calls[0][:2] == ("acc1", "ws1")


def test_real_chain_member_of_workspace_a_cannot_read_workspace_b():
    svc = FakeEvents()
    res = build_real([member(workspace="wsA")], svc).get("/events", params={**Q, "workspace_id": "wsB"})
    assert res.status_code == 403 and svc.calls == []


def test_real_chain_same_workspace_id_under_another_account_is_refused():
    svc = FakeEvents()
    client = build_real([member(account="acc1", workspace="wsA"), member(account="acc2", workspace="ws1")], svc)
    # ws1 is only a membership of acc2; asking for it under acc1 (default account) must fail
    res = client.get("/events", params={**Q, "workspace_id": "wsA", "account_id": "acc2"})
    assert res.status_code == 403 and svc.calls == []


def test_real_chain_team_owner_membership_is_refused():
    svc = FakeEvents()
    assert build_real([member(role="team_owner")], svc).get("/events", params=Q).status_code == 403
    assert svc.calls == []


def test_real_chain_client_cannot_pick_an_account_it_does_not_belong_to():
    svc = FakeEvents()
    res = build_real([member()], svc).get("/events", params={**Q, "account_id": "evil"})
    assert res.status_code == 403 and svc.calls == []
    res = build_real([member()], svc).get("/events", params=Q, headers={"X-Account-Id": "evil"})
    assert res.status_code == 403 and svc.calls == []


@pytest.mark.parametrize("role", ["user", "coach", "admin"])
def test_every_workspace_member_can_list(role):
    assert build(FakeEvents(), workspace_role=role).get("/events", params=Q).status_code == 200


@pytest.mark.parametrize("role", ["team_owner", None])
def test_team_owner_and_non_members_are_refused(role):
    svc = FakeEvents()
    assert build(svc, workspace_role=role).get("/events", params=Q).status_code == 403 and svc.calls == []


@pytest.mark.parametrize("params", [{"since": Q["since"]}, {"workspace_id": "ws1"}, {**Q, "limit": 0},
                                    {**Q, "limit": 201}])
def test_missing_or_out_of_range_params_are_refused(params):
    svc = FakeEvents()
    assert build(svc).get("/events", params=params).status_code == 422 and svc.calls == []


def test_invalid_query_is_400():
    res = build(FakeEvents(error=InvalidQuery("Invalid cursor."))).get("/events", params=Q)
    assert res.status_code == 400 and res.json()["detail"] == "Invalid cursor."


def test_missing_service_is_503():
    assert build(None).get("/events", params=Q).status_code == 503


def test_club_guard_refuses_a_tournament_account_in_enforce_mode(monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "enforce")
    svc = FakeEvents()
    res = build(svc, account={"id": ACC, "product": TOURNAMENT}, guarded=True).get("/events", params=Q)
    assert res.status_code == 403 and svc.calls == []


def test_get_event_list_service_switches(monkeypatch):
    import di
    monkeypatch.delenv("EVENT_TABLE_NAME", raising=False)
    assert di.get_event_list_service() is None
    monkeypatch.setenv("EVENT_TABLE_NAME", "t")
    monkeypatch.setenv("EVENTS_API", "OFF")
    assert di.get_event_list_service() is None

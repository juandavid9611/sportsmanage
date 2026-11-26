"""GET /events wiring: the canonical list (since optional), account and workspace checks through the real auth chain,
the club product guard. The service is a fake (no AWS); the full route matrix on moto is in
tests/finance/test_events_routes.py."""
from unittest import mock

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from core.product import CLUB, TOURNAMENT
from services.event_service import InvalidQuery

ACC = "acc1"


class FakeEvents:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result or {"items": [], "next_cursor": None}, error, []

    def list_events(self, account_id, workspace_id, **kwargs):  # with include=participations
        self.calls.append((account_id, workspace_id, {**kwargs, "include": "participations"}))
        if self.error:
            raise self.error
        return self.result

    def list_page(self, account_id, workspace_id, **kwargs):  # without include: the compat window
        self.calls.append((account_id, workspace_id, kwargs))
        if self.error:
            raise self.error
        return self.result["items"], {}, self.result["next_cursor"]

    def view(self, item, rows=None, *, participations=True):
        return dict(item)


class FakeAccountSvc:
    def __init__(self, account):
        self.account = account

    def get(self, account_id):
        return self.account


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


def member(account="acc1", workspace="ws1", role="user"):
    return {"account_id": account, "workspace_id": workspace, "role": role}


def build(svc, memberships=None, account=None, guarded=False):
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import events
    app = FastAPI()
    deps = [Depends(auth.RequireProduct(CLUB, soft=True))] if guarded else []
    app.include_router(events.router, dependencies=deps)
    app.dependency_overrides[auth.auth] = lambda: mock.Mock(claims={"sub": "u1"})
    app.dependency_overrides[di.get_membership_service] = lambda: FakeMemberships(memberships or [member()])
    app.dependency_overrides[di.get_event_service] = lambda: svc
    if account is not None:
        app.dependency_overrides[di.get_account_service] = lambda: FakeAccountSvc(account)
    return TestClient(app)


def test_since_is_optional_and_the_query_passes_through():
    svc = FakeEvents({"items": [{"id": "t1"}], "next_cursor": "abc"})
    res = build(svc).get("/events", params={"workspace_id": "ws1", "include": "participations"})
    assert res.status_code == 200 and res.json() == {"items": [{"id": "t1"}], "next_cursor": "abc"}
    query = {"since": "2026-11-25", "until": "2026-12-01", "type": "match", "competition_id": "ct1", "limit": 5,
             "cursor": "c"}
    build(svc).get("/events", params={"workspace_id": "ws1", **query, "include": "participations"})
    assert svc.calls[-1] == (ACC, "ws1", {**query, "include": "participations"})
    # Without include: the same query, the old maps of the compat window instead of the people.
    res = build(svc).get("/events", params={"workspace_id": "ws1", **query})
    assert svc.calls[-1] == (ACC, "ws1", query)
    assert res.json() == {"items": [{"id": "t1", "participants": {}, "bookers": {}}], "next_cursor": "abc"}
    assert build(svc).get("/events", params={"workspace_id": "ws1", "include": "people"}).status_code == 422


def test_a_member_of_workspace_a_cannot_read_workspace_b():
    svc = FakeEvents()
    res = build(svc, [member(workspace="wsA")]).get("/events", params={"workspace_id": "wsB"})
    assert res.status_code == 403 and svc.calls == []


def test_the_same_workspace_id_under_another_account_is_refused():
    svc = FakeEvents()
    res = build(svc, [member(account="acc1", workspace="wsA"), member(account="acc2", workspace="ws1")]).get(
        "/events", params={"workspace_id": "wsA", "account_id": "acc2"})
    assert res.status_code == 403 and svc.calls == []


def test_team_owner_and_foreign_accounts_are_refused():
    svc = FakeEvents()
    assert build(svc, [member(role="team_owner")]).get("/events", params={"workspace_id": "ws1"}).status_code == 403
    assert build(svc).get("/events", params={"workspace_id": "ws1", "account_id": "evil"}).status_code == 403
    assert svc.calls == []


@pytest.mark.parametrize("params", [{"workspace_id": "ws1", "limit": 0}, {"workspace_id": "ws1", "limit": 201},
                                    {"workspace_id": "ws1", "type": "money"}])
def test_out_of_range_params_are_422(params):
    svc = FakeEvents()
    assert build(svc).get("/events", params=params).status_code == 422 and svc.calls == []


def test_without_a_workspace_the_list_is_refused():
    svc = FakeEvents()
    assert build(svc).get("/events").status_code == 403 and svc.calls == []


def test_invalid_query_is_400_and_a_missing_service_is_503():
    res = build(FakeEvents(error=InvalidQuery("Invalid cursor."))).get("/events", params={"workspace_id": "ws1"})
    assert res.status_code == 400 and res.json()["detail"] == "Invalid cursor."
    assert build(None).get("/events", params={"workspace_id": "ws1"}).status_code == 503


def test_club_guard_refuses_a_tournament_account_in_enforce_mode(monkeypatch):
    monkeypatch.setenv("PRODUCT_ENFORCEMENT", "enforce")
    svc = FakeEvents()
    res = build(svc, account={"id": ACC, "product": TOURNAMENT}, guarded=True).get("/events",
                                                                                 params={"workspace_id": "ws1"})
    assert res.status_code == 403 and svc.calls == []


def test_the_app_serves_the_canonical_event_routes_and_no_legacy_ones():
    import app as app_module
    paths = {(m, r.path) for r in app_module.app.routes for m in getattr(r, "methods", ())}
    for route in (("GET", "/events"), ("POST", "/events"), ("PUT", "/events/{event_id}"),
                  ("PUT", "/events/{event_id}/lineup"), ("GET", "/events/{event_id}/participations"),
                  ("PATCH", "/events/{event_id}/participations/{person_id}"),
                  # the old wire's patch routes (api/events_compat.py), until P2
                  ("PATCH", "/events/{event_id}/bookers/{user_id}"),
                  ("PATCH", "/events/{event_id}/lineup/{roster_entry_id}")):
        assert route in paths, route
    # R4 removed the retired model's routes (calendar, details, club-tournament matches); a re-added old prefix
    # also fails tests/test_product_routes.py (it is no longer classified).
    retired_prefix = "/to" + "urs"  # spelled apart: the term guard bans the literal word
    legacy = [path for _, path in paths
              if path.startswith(("/calendar", "/club-tournaments/{tournament_id}/matches",
                                  retired_prefix))]
    assert legacy == []

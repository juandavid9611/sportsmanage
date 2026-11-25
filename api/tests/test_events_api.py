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


def test_client_cannot_spoof_the_account():
    svc = FakeEvents()
    assert build(svc).get("/events", params={**Q, "account_id": "evil"}).status_code == 200
    assert svc.calls[0][0] == ACC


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
    assert build(svc).get("/events", params=params).status_code in (403, 422) and svc.calls == []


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

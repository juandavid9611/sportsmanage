"""GET /career/{user_id} and the service's access check. Fakes only (no AWS)."""
from datetime import datetime, timezone
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.career_service import CareerAccessDenied, CareerService

ACC = "acc1"
NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)


class FakeCareer:
    def __init__(self, error=None):
        self.error, self.calls = error, []

    def get(self, target_id, **kwargs):
        self.calls.append((target_id, kwargs))
        if self.error:
            raise self.error
        return {"userId": target_id}


def build(svc, role="user"):
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import career
    app = FastAPI()
    app.include_router(career.router)
    app.dependency_overrides[di.get_career_service] = lambda: svc
    app.dependency_overrides[auth.get_current_user] = lambda: {"sub": "u1"}
    app.dependency_overrides[auth.get_account_id] = lambda: ACC
    app.dependency_overrides[auth.get_account_role] = lambda: role
    return TestClient(app)


def test_me_resolves_to_the_caller():
    svc = FakeCareer()
    res = build(svc).get("/career/me")
    assert res.status_code == 200 and res.json() == {"userId": "u1"}
    assert svc.calls == [("u1", {"viewer_id": "u1", "account_id": ACC})]


def test_other_user_is_passed_through_and_denied_is_403():
    svc = FakeCareer(error=CareerAccessDenied())
    res = build(svc).get("/career/u2")
    assert res.status_code == 403
    assert svc.calls[0][0] == "u2"


def test_unconfigured_is_503():
    assert build(None).get("/career/me").status_code == 503


# ── service ──

class Repo:
    def __init__(self, **lists):
        self.lists, self.calls = lists, []

    def __getattr__(self, name):
        def call(*args):
            self.calls.append((name, args))
            return self.lists.get(name, [])
        return call


class Memberships:
    def __init__(self, by_user):
        self.by_user = by_user

    def get_user_account_memberships(self, user_id, account_id):
        return self.by_user.get(user_id, [])


def service(by_user):
    event = {"id": "m1", "type": "match", "start_at": "2026-11-20T00:00:00+00:00", "has_details": True,
             "scores": {"home": 1, "away": 0}, "staff": ["coach1"]}
    return CareerService(
        Repo(list_by_account=[event]), Repo(list_by_user=[{"event_id": "m1", "user_id": "u2", "attended": True}]),
        Repo(), Repo(), Repo(), Memberships(by_user), clock=lambda: NOW)


def test_service_lets_the_coach_of_the_workspace_read_and_counts():
    svc = service({"u2": [{"role": "user", "workspace_id": "ws1"}],
                   "coach1": [{"role": "coach", "workspace_id": "ws1", "status": "active"}]})
    out = svc.get("u2", viewer_id="coach1", account_id=ACC)
    assert out["player"]["totals"]["matchesPlayed"] == 1 and out["player"]["totals"]["wins"] == 1


def test_service_denies_another_player():
    svc = service({"u2": [{"role": "user", "workspace_id": "ws1"}], "u3": [{"role": "user", "workspace_id": "ws1"}]})
    try:
        svc.get("u2", viewer_id="u3", account_id=ACC)
        raise AssertionError("expected CareerAccessDenied")
    except CareerAccessDenied:
        pass

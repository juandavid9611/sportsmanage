"""GET /career/{user_id}: the real route gate, and the service's access, scope and tenant isolation (fakes, no AWS)."""
from datetime import datetime, timezone
from unittest import mock

import pytest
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
    """The real router and the real PermissionChecker; only identity, account role and the service are given."""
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


@pytest.mark.parametrize("role", ["admin", "coach", "user"])
def test_club_roles_pass_the_gate(role):
    assert build(FakeCareer(), role=role).get("/career/me").status_code == 200


def test_team_owner_is_refused_at_the_gate():
    svc = FakeCareer()
    assert build(svc, role="team_owner").get("/career/me").status_code == 401
    assert svc.calls == []


def test_other_user_is_passed_through_and_denied_is_403():
    svc = FakeCareer(error=CareerAccessDenied())
    res = build(svc).get("/career/u2")
    assert res.status_code == 403
    assert svc.calls[0][0] == "u2"


def test_unconfigured_is_503():
    assert build(None).get("/career/me").status_code == 503


# ── service: two accounts' data, repos that honour account_id ──

def ev(eid, account, ws, staff=()):
    return {"id": eid, "account_id": account, "workspace_id": ws, "type": "match", "has_details": True,
            "start_at": "2026-11-20T00:00:00+00:00", "scores": {"home": 1, "away": 0}, "staff": list(staff)}


EVENTS = [ev("m1", ACC, "ws1", staff=["coach1"]), ev("m2", ACC, "ws2"), ev("x1", "acc2", "ws1")]
ROWS = [{"event_id": "m1", "user_id": "u2", "attended": True, "goals": 1, "account_id": ACC},
        {"event_id": "m2", "user_id": "u2", "attended": True, "goals": 4, "account_id": ACC},
        {"event_id": "x1", "user_id": "u2", "attended": True, "goals": 9, "account_id": "acc2"}]


class AccountRepo:
    """Answers only the items of the asked account and records every account it was asked for."""
    def __init__(self, items):
        self.items, self.accounts = items, []

    def _of(self, account_id):
        self.accounts.append(account_id)
        return [i for i in self.items if i.get("account_id", ACC) == account_id]

    def list_career_events(self, account_id):
        return self._of(account_id)

    def list_by_user(self, user_id, account_id):
        return [i for i in self._of(account_id) if i.get("user_id") == user_id]

    def list_by_account(self, account_id):
        return self._of(account_id)

    def list_all(self, account_id):
        return self._of(account_id)


class Memberships:
    def __init__(self, by_user):
        self.by_user = by_user

    def get_user_account_memberships(self, user_id, account_id):
        return [m for m in self.by_user.get(user_id, []) if m.get("account_id", ACC) == account_id]


def mm(role, ws, status="active"):
    return {"role": role, "workspace_id": ws, "status": status, "account_id": ACC}


def service(by_user, rows=ROWS):
    repos = [AccountRepo(EVENTS), AccountRepo(rows), AccountRepo([]), AccountRepo([]), AccountRepo([])]
    return CareerService(*repos, Memberships(by_user), clock=lambda: NOW), repos


PLAYER = {"u2": [mm("user", "ws1"), mm("user", "ws2")]}


def test_every_repo_is_asked_for_the_callers_account_only_and_other_accounts_never_count():
    svc, repos = service({**PLAYER, "adm": [mm("admin", "ws9")]})
    out = svc.get("u2", viewer_id="adm", account_id=ACC)
    assert all(r.accounts == [ACC] for r in repos)
    assert out["player"]["totals"]["goals"] == 5  # m1 + m2; acc2's x1 never counts
    assert out["scope"]["kind"] == "all"


def test_coach_sees_only_the_categories_they_coach():
    svc, _ = service({**PLAYER, "coach1": [mm("coach", "ws1"), mm("user", "ws2")]})
    out = svc.get("u2", viewer_id="coach1", account_id=ACC)
    assert out["scope"] == {"kind": "workspaces", "workspaceIds": ["ws1"]}
    assert out["player"]["totals"]["goals"] == 1


@pytest.mark.parametrize("viewer", [
    [mm("coach", "ws1", status="inactive")],   # inactive coach
    [mm("coach", "ws3")],                      # coach of another category
    [mm("user", "ws1")],                       # another player
    [mm("admin", "ws1", status="inactive")],   # inactive admin
    [],                                        # no membership in the account
])
def test_denied(viewer):
    svc, _ = service({**PLAYER, "v": viewer})
    with pytest.raises(CareerAccessDenied):
        svc.get("u2", viewer_id="v", account_id=ACC)


def test_coach_keeps_access_after_the_membership_is_deleted_when_they_share_history():
    svc, _ = service({"u2": [], "coach1": [mm("coach", "ws1")]})
    assert svc.get("u2", viewer_id="coach1", account_id=ACC)["player"]["totals"]["matchesPlayed"] == 1

"""Who can do what on /training-sessions, through the real router, service and repo (moto)."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import auth
import di
from api.training_sessions import router
from repositories.ddb_session import training_session_table
from repositories.training_session_repo_ddb import StatusConflict, TrainingSessionRepo
from tests.finance.test_expenses_support import ACC, FakeMembership

WS, OTHER_WS = "ws_a", "ws_b"
ROLES = {
    ("coach1", WS): "coach",
    ("coach2", WS): "coach",
    ("admin1", WS): "admin",
    ("admin2", WS): "admin",
    ("player1", WS): "user",
    ("gone", WS): "coach:disabled",
    ("coach_b", OTHER_WS): "coach",
}
BODY = {
    "title": "Rondos",
    "date": "2027-01-12T23:00:00.000Z",
    "exercises": [{"id": "e1", "name": "Rondo 4v2", "durationMinutes": 15, "instructions": "Dos toques",
                   "diagram": {"pitchMode": "half", "tokens": [{"id": "t", "x": 1.5, "y": 2}]}}],
}


class Members(FakeMembership):
    def is_active_member(self, user_id, account_id, workspace_id):
        return any(m["workspace_id"] == workspace_id and m["status"] == "active"
                   for m in self.get_user_account_memberships(user_id, account_id))

    def get_user_role_in_workspace(self, user_id, account_id, workspace_id):
        return (self.roles.get((user_id, workspace_id)) or "").partition(":")[0] or None


class Accounts:
    def __init__(self):
        self.settings = {"account_type": "club", "timezone": "America/Bogota"}

    def get(self, account_id):
        return {"id": account_id, "settings": self.settings}

    def update(self, account_id, item):
        self.settings = {**self.settings, **item.dict(exclude_unset=True, exclude_none=True)["settings"]}


class Api:
    def __init__(self):
        self.user, self.account, self.accounts = "coach1", ACC, Accounts()
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[auth.get_account_id] = lambda: self.account
        app.dependency_overrides[auth.get_account_role] = lambda: "user"
        app.dependency_overrides[auth.get_current_user] = lambda: {"sub": self.user}
        app.dependency_overrides[di.get_membership_service] = lambda: Members(ROLES)
        app.dependency_overrides[di.get_account_service] = lambda: self.accounts
        self.http = TestClient(app)

    def __call__(self, user, method, path="", body=None, ws=WS, **params):
        self.user = user
        return self.http.request(method, f"/training-sessions{path}", json=body,
                                 params={"workspace_id": ws, **params})

    def new(self, user="coach1", status="draft"):
        sid = self(user, "POST", body=BODY).json()["id"]
        if status != "draft":
            assert self(user, "POST", f"/{sid}/send").status_code == 200
        if status in ("approved", "rejected"):
            reviewer = "admin2" if user == "admin1" else "admin1"
            res = self(reviewer, "POST", f"/{sid}/review", {"approved": status == "approved", "comment": "interno"})
            assert res.status_code == 200
        return sid


@pytest.fixture
def api(finance_db):
    return Api()


# ── author ──

@pytest.mark.parametrize("other", ["coach2", "admin1"])
def test_only_the_author_edits_sends_and_deletes(api, other):
    sid = api.new()
    assert api(other, "PUT", f"/{sid}", BODY).status_code == 403
    assert api(other, "POST", f"/{sid}/send").status_code == 403
    assert api(other, "DELETE", f"/{sid}").status_code == 403
    assert api("coach1", "PUT", f"/{sid}", {**BODY, "title": "Nuevo"}).json()["title"] == "Nuevo"
    assert api("coach1", "DELETE", f"/{sid}").status_code == 200
    assert api("coach1", "GET", f"/{sid}").status_code == 404


def test_a_session_stored_without_author_stays_open_to_the_staff(api):
    sid = api.new()
    training_session_table().update_item(Key={"id": sid}, UpdateExpression="REMOVE created_by")
    assert api("coach2", "PUT", f"/{sid}", BODY).status_code == 200


@pytest.mark.parametrize("status", ["sent", "approved"])
def test_a_sent_or_approved_session_cannot_be_deleted(api, status):
    sid = api.new(status=status)
    assert api("coach1", "DELETE", f"/{sid}").status_code == 409
    assert api("coach1", "GET", f"/{sid}").json()["status"] == status


def test_a_delete_that_lost_the_race_with_a_send_deletes_nothing(api):
    sid = api.new(status="sent")
    with pytest.raises(StatusConflict):
        TrainingSessionRepo().delete(sid, ACC, expected_statuses=["draft", "rejected"])
    assert api("coach1", "GET", f"/{sid}").status_code == 200


def test_admin_hands_a_session_over(api):
    sid = api.new()
    assert api("coach2", "PUT", f"/{sid}/author", {"userId": "coach2"}).status_code == 403
    assert api("admin1", "PUT", f"/{sid}/author", {"userId": "coach2"}).json()["createdBy"] == "coach2"
    assert api("coach1", "PUT", f"/{sid}", BODY).status_code == 403
    assert api("coach2", "PUT", f"/{sid}", BODY).status_code == 200


@pytest.mark.parametrize("target", ["player1", "gone", "coach_b", "nobody"])
def test_the_new_author_must_be_active_staff_of_the_category(api, target):
    sid = api.new()
    assert api("admin1", "PUT", f"/{sid}/author", {"userId": target}).status_code == 400


def test_a_session_under_review_cannot_change_author(api):
    sid = api.new("admin1", status="sent")
    assert api("admin1", "PUT", f"/{sid}/author", {"userId": "coach1"}).status_code == 409


# ── review ──

def test_nobody_reviews_their_own_session_unless_the_club_allows_it(api):
    sid = api.new("admin1", status="sent")
    assert api("admin1", "POST", f"/{sid}/review", {"approved": True}).status_code == 403
    assert api("admin1", "PUT", "/settings", {"selfReviewEnabled": True}).status_code == 200
    reviewed = api("admin1", "POST", f"/{sid}/review", {"approved": True}).json()
    assert (reviewed["status"], reviewed["selfReviewed"]) == ("approved", True)


def test_review_by_somebody_else_is_not_marked_as_self_review(api):
    sid = api.new(status="approved")
    assert api("coach1", "GET", f"/{sid}").json()["selfReviewed"] is False


# ── players ──

def test_players_see_nothing_when_the_club_hides_the_sessions(api):
    sid = api.new(status="approved")
    assert api("player1", "GET", f"/{sid}").status_code == 200
    api("admin1", "PUT", "/settings", {"visibleToPlayers": False})
    assert api("player1", "GET").json() == []
    assert api("player1", "GET", f"/{sid}").status_code == 404


def test_players_see_only_approved_sessions_without_the_review(api):
    ids = {status: api.new(status=status) for status in ("draft", "sent", "approved", "rejected")}
    listed = api("player1", "GET").json()
    assert [s["id"] for s in listed] == [ids["approved"]]
    one = api("player1", "GET", f"/{ids['approved']}").json()
    for session in (listed[0], one):
        assert (session["reviewComment"], session["reviewedBy"], session["reviewedAt"]) == (None, None, None)
    for status in ("draft", "sent", "rejected"):
        assert api("player1", "GET", f"/{ids[status]}").status_code == 404
    assert api("coach2", "GET", f"/{ids['rejected']}").json()["reviewComment"] == "interno"


# ── settings ──

def test_only_an_admin_changes_the_settings_and_the_rest_is_kept(api):
    for user, code in (("player1", 403), ("coach1", 403), ("admin1", 200)):
        assert api(user, "PUT", "/settings", {"visibleToPlayers": False}).status_code == code
    assert api("player1", "GET", "/settings").status_code == 403
    assert api("coach1", "GET", "/settings").json() == {"visibleToPlayers": False, "selfReviewEnabled": False, "deadlineWeekday": 6, "deadlineTime": "20:00"}
    assert api.accounts.settings["timezone"] == "America/Bogota"
    assert api("admin1", "PUT", "/settings", {"visibleToPlayers": True}).json()["visibleToPlayers"] is True


# ── list and isolation ──

def test_summary_leaves_out_the_heavy_fields_and_the_detail_brings_them(api):
    sid = api.new()
    full = api("coach1", "GET").json()[0]["exercises"][0]
    detail = api("coach1", "GET", f"/{sid}").json()["exercises"][0]
    summary = api("coach1", "GET", view="summary").json()[0]["exercises"][0]
    assert detail["diagram"]["tokens"][0]["x"] == 1.5
    assert (full["instructions"], full["diagram"], full["hasDiagram"]) == ("Dos toques", None, True)
    assert summary == {"id": "e1", "name": "Rondo 4v2", "durationMinutes": 15, "hasDiagram": True,
                       "content": None, "moment": None}
    assert api("coach1", "GET", view="other").status_code == 422


def test_another_category_or_club_never_reaches_the_session(api):
    sid = api.new()
    assert api("coach_b", "GET", f"/{sid}").status_code == 403
    assert api("coach_b", "GET", f"/{sid}", ws=OTHER_WS).status_code == 404
    assert api("coach_b", "DELETE", f"/{sid}", ws=OTHER_WS).status_code == 404
    api.account = "acc_other"
    assert api("coach1", "GET", f"/{sid}").status_code == 404
    assert api("coach1", "DELETE", f"/{sid}").status_code == 404
    assert api("coach1", "GET").json() == []


def test_a_tournament_account_has_no_training_sessions(api):
    api.accounts.settings = {"account_type": "tournament"}
    assert api("coach1", "GET").status_code == 403

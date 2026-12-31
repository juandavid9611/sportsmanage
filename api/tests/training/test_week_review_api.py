"""Submitting, reviewing and reopening a week through the real routers, services and repos (moto)."""
import pytest

import di
from repositories.ddb_session import microcycle_table, plan_review_table, training_session_table
from tests.training.test_microcycles_api import WEEK, WeekApi, event
from tests.training.test_training_sessions_api import BODY, OTHER_WS, ROLES, WS, Members


class Names:
    def batch_get(self, ids):
        return [{"id": i, "user_name": i.title(), "email": f"{i}@x.co"} for i in ids]


class Workspaces:
    def list_all(self, account_id):
        return [{"id": WS, "name": "Sub 15"}, {"id": OTHER_WS, "name": "Sub 17"}]


class Inbox:
    """Stands for Notifications: keeps what would be sent."""
    def __init__(self):
        self.sent, self.broken = [], False

    def training_week(self, *, user_emails, title, content, category, action_url_path):
        if self.broken:
            raise RuntimeError("OneSignal down")
        self.sent.append((user_emails, category, content, action_url_path))


class ReviewApi(WeekApi):
    def __init__(self):
        super().__init__()
        self.inbox = Inbox()
        self.http.app.dependency_overrides[di.get_week_review_service] = self.service

    def service(self):
        from repositories.microcycle_repo_ddb import MicrocycleRepo
        from repositories.plan_review_repo_ddb import PlanReviewRepo
        from repositories.training_session_repo_ddb import TrainingSessionRepo
        from services.training_notices import TrainingNotices
        from services.week_review_service import WeekReviewService
        return WeekReviewService(di.get_microcycle_service(), MicrocycleRepo(), TrainingSessionRepo(),
                                 PlanReviewRepo(), Members(ROLES), Workspaces(), Names(),
                                 TrainingNotices(self.inbox, Names(), Members(ROLES)))

    def planned(self, user="coach1", sessions=2):
        week = self.new_week(user)
        for n in range(sessions):
            res = self(user, "POST", body={**BODY, "title": f"S{n}", "microcycleId": week["id"]})
            assert res.status_code == 200, res.text
        return self.fresh(week["id"])

    def fresh(self, week_id):
        return self.week("coach1", "GET", f"/{week_id}").json()

    def act(self, user, week, action, **body):
        return self.week(user, "POST", f"/{week['id']}/{action}", {"updatedAt": week["updatedAt"], **body})

    def submitted(self, user="coach1"):
        return self.act(user, self.planned(user), "submit").json()


@pytest.fixture
def api(finance_db):
    return ReviewApi()


def statuses(week):
    return {s["title"]: s["status"] for s in week["sessions"]}


def test_submitting_sends_the_week_and_its_sessions_once(api):
    week = api.planned()
    sent = api.act("coach1", week, "submit").json()
    assert sent["status"] == "sent" and set(statuses(sent).values()) == {"sent"}
    again = api.act("coach1", week, "submit")  # double click, with the old version
    assert again.status_code == 200 and again.json()["updatedAt"] == sent["updatedAt"]
    assert [r["kind"] for r in api.week("coach1", "GET", f"/{week['id']}/history").json()] == ["submitted"]


@pytest.mark.parametrize("case", ["no_sessions", "no_exercises", "not_author", "stale"])
def test_what_cannot_be_submitted_changes_nothing(api, case):
    week = api.planned(sessions=0 if case == "no_sessions" else 1)
    if case == "no_exercises":
        api("coach1", "PUT", f"/{week['sessionIds'][0]}", {**BODY, "exercises": [{"name": " "}]})
    if case == "stale":
        week = {**week, "updatedAt": "2020"}
    res = api.act("coach2" if case == "not_author" else "coach1", week, "submit")
    assert res.status_code == {"not_author": 403, "stale": 409}.get(case, 400)
    after = api.fresh(week["id"])
    assert after["status"] == "draft" and set(statuses(after).values()) <= {"draft"}


def test_a_submitted_week_is_locked(api):
    week = api.submitted()
    sid = week["sessionIds"][0]
    assert api.week("coach1", "PUT", f"/{week['id']}", {**WEEK, "updatedAt": week["updatedAt"]}).status_code == 409
    assert api("coach1", "PUT", f"/{sid}", BODY).status_code == 409
    assert api("coach1", "DELETE", f"/{sid}").status_code == 409
    assert api("coach1", "POST", body={**BODY, "microcycleId": week["id"]}).status_code == 409
    assert api("admin1", "POST", f"/{sid}/review", {"approved": True}).status_code == 409  # goes with its week
    assert len(api("coach1", "GET").json()) == 2


def test_approving_shows_the_sessions_to_the_players(api):
    week = api.submitted()
    assert api("player1", "GET").json() == []
    done = api.act("admin1", week, "review", approved=True).json()
    assert done["status"] == "approved" and set(statuses(done).values()) == {"approved"}
    assert len(api("player1", "GET").json()) == 2


def test_only_the_named_session_goes_back_and_the_coach_fixes_it(api):
    week = api.submitted()
    s0, s1 = (next(s["id"] for s in week["sessions"] if s["title"] == t) for t in ("S0", "S1"))
    back = api.act("admin1", week, "review", approved=False, comment="Casi",
                   sessions=[{"id": s1, "comment": "Baja el volumen"}]).json()
    assert (back["status"], statuses(back)) == ("rejected", {"S0": "approved", "S1": "rejected"})
    assert api("coach1", "GET", f"/{s1}").json()["reviewComment"] == "Baja el volumen"
    assert api("coach1", "PUT", f"/{s0}", BODY).status_code == 409  # the approved one stays closed
    assert api("coach1", "PUT", f"/{s1}", {**BODY, "title": "S1"}).status_code == 200
    again = api.act("coach1", api.fresh(week["id"]), "submit").json()
    assert statuses(again) == {"S0": "approved", "S1": "sent"}
    assert api.act("admin1", again, "review", approved=True).json()["status"] == "approved"
    history = api.week("admin1", "GET", f"/{week['id']}/history").json()
    assert [r["kind"] for r in history] == ["submitted", "changes_requested", "submitted", "approved"]
    assert history[1]["sessions"] == [{"id": s1, "title": "S1", "comment": "Baja el volumen"}]
    assert history[1]["authorName"] == "Admin1"


def test_who_may_review(api):
    week = api.submitted()
    for who in ("coach1", "coach2", "player1"):
        assert api.act(who, week, "review", approved=True).status_code == 403
    own = api.submitted("admin1")
    assert api.act("admin1", own, "review", approved=True).status_code == 403
    api.accounts.settings["training_self_review_enabled"] = True
    done = api.act("admin1", own, "review", approved=True).json()
    assert done["status"] == "approved" and done["selfReviewed"] is True


@pytest.mark.parametrize("body", [
    {"approved": False},
    {"approved": False, "sessions": [{"id": "ajena", "comment": "x"}]},
    {"approved": True, "sessions": [{"id": "S", "comment": "x"}]},
    {"approved": False, "sessions": [{"id": "S", "comment": "  "}]},
])
def test_an_invalid_review_changes_nothing(api, body):
    week = api.submitted()
    body = {**body, "sessions": [{**s, "id": week["sessionIds"][0] if s["id"] == "S" else s["id"]}
                                 for s in body.get("sessions", [])]}
    assert api.act("admin1", week, "review", **body).status_code == 400
    assert api.fresh(week["id"])["status"] == "sent"


def test_two_reviews_at_once_only_the_first_counts(api):
    week = api.submitted()
    assert api.act("admin1", week, "review", approved=True).status_code == 200
    assert api.act("admin2", week, "review", approved=False, comment="No").status_code == 409
    assert api.fresh(week["id"])["status"] == "approved"


def test_a_session_that_changed_meanwhile_stops_the_whole_submission(api, monkeypatch):
    week = api.planned()
    svc = api.service()
    read = svc.sessions.get_many

    def stale(ids, account):
        rows = read(ids, account)
        rows[0]["updated_at"] = "antes"
        return rows

    monkeypatch.setattr(svc.sessions, "get_many", stale)
    api.http.app.dependency_overrides[di.get_week_review_service] = lambda: svc
    assert api.act("coach1", week, "submit").status_code == 409
    after = api.fresh(week["id"])
    assert after["status"] == "draft" and set(statuses(after).values()) == {"draft"}
    assert plan_review_table().scan()["Items"] == []


def test_a_new_version_keeps_the_approved_one_in_the_history(api):
    week = api.submitted()
    assert api.act("coach1", week, "new-version").status_code == 409
    done = api.act("admin1", week, "review", approved=True).json()
    s0 = next(s["id"] for s in done["sessions"] if s["title"] == "S0")
    assert api.act("admin1", done, "new-version", sessionIds=[s0]).status_code == 403
    draft = api.act("coach1", done, "new-version", sessionIds=[s0]).json()
    assert (draft["status"], draft["version"], statuses(draft)) == ("draft", 2, {"S0": "draft", "S1": "approved"})
    assert api.week("coach1", "DELETE", f"/{week['id']}").status_code == 409  # it has a history
    row = api.week("coach1", "GET", f"/{week['id']}/history").json()[-1]
    assert (row["kind"], row["version"]) == ("new_version", 1)
    assert row["snapshot"]["week"]["objective"] == WEEK["objective"]
    assert row["snapshot"]["sessions"][0]["exercises"][0]["name"] == "Rondo 4v2"


def test_comments_are_answered_and_resolved(api):
    week = api.submitted()
    path = f"/{week['id']}/comments"
    sid = week["sessionIds"][0]
    root = api.week("admin1", "POST", path, {"text": "¿Por qué dos rondos?", "sessionId": sid}).json()
    answer = api.week("coach1", "POST", path, {"text": "Entrada en calor", "replyTo": root["id"]}).json()
    assert (root["sessionId"], answer["replyTo"]) == (sid, root["id"])
    done = api.week("coach1", "PUT", f"{path}/{root['id'].replace('#', '%23')}", {"resolved": True})
    assert done.status_code == 200, done.text
    history = {r["id"]: r for r in api.week("coach2", "GET", f"/{week['id']}/history").json()}
    assert history[root["id"]]["resolved"] is True and history[answer["id"]]["resolved"] is False
    for bad in ({"text": " "}, {"text": "x", "sessionId": "otra"}, {"text": "x", "day": "2030-01-01"},
                {"text": "x", "replyTo": answer["id"]}):
        assert api.week("coach1", "POST", path, bad).status_code in (400, 422)
    assert api.week("player1", "GET", f"/{week['id']}/history").status_code == 403


def test_a_match_moved_after_submitting_is_flagged(api):
    event("p", "2027-01-17T20:00:00+00:00")
    week = api.submitted()
    assert week["matchesChanged"] is False
    event("p", "2027-01-16T20:00:00+00:00")
    assert api.fresh(week["id"])["matchesChanged"] is True


def test_the_inbox_shows_each_coach_of_the_categories_i_review(api):
    dates = {"since": "2027-01-11", "until": "2027-01-17"}

    def inbox(who="admin1"):
        return {r["coachId"]: r for r in api.week(who, "GET", "/inbox", **dates).json()}

    before = inbox()
    assert set(before) == {"coach1", "coach2"}  # not the disabled one, nor the coach of the other category
    assert (before["coach1"]["week"], before["coach1"]["state"]) == (None, "not_due")
    assert (before["coach1"]["coachName"], before["coach1"]["workspaceName"]) == ("Coach1", "Sub 15")
    week = api.submitted()
    assert (inbox()["coach1"]["state"], inbox()["coach1"]["late"]) == ("sent", False)
    api.act("admin1", week, "review", approved=True)
    assert inbox()["coach1"]["state"] == "approved"
    assert api.week("coach1", "GET", "/inbox", **dates).status_code == 403


def test_a_week_after_the_deadline_is_late_or_missing(api):
    past = {"startDate": "2026-01-12", "endDate": "2026-01-18", "days": [],
            "sessions": [{"title": "S", "date": "2026-01-13T23:00:00Z"}]}
    dates = {"since": "2026-01-12", "until": "2026-01-18"}
    states = {r["coachId"]: r["state"] for r in api.week("admin1", "GET", "/inbox", **dates).json()}
    assert states == {"coach1": "missing", "coach2": "missing"}
    week = api.new_week(**past)
    api("coach1", "PUT", f"/{week['sessionIds'][0]}", {**BODY, "date": "2026-01-13T23:00:00Z"})
    assert api.act("coach1", api.fresh(week["id"]), "submit").json()["late"] is True


def test_the_deadline_is_a_club_setting(api):
    assert api("coach1", "GET", "/settings").json()["deadlineWeekday"] == 6
    saved = api("admin1", "PUT", "/settings", {"deadlineWeekday": 4, "deadlineTime": "18:30"}).json()
    assert (saved["deadlineWeekday"], saved["deadlineTime"], saved["visibleToPlayers"]) == (4, "18:30", True)
    for bad in ({"deadlineWeekday": 7}, {"deadlineTime": "25:00"}):
        assert api("admin1", "PUT", "/settings", bad).status_code == 422
    assert microcycle_table().scan()["Items"] == training_session_table().scan()["Items"] == []


def test_each_step_notifies_the_other_side_once(api):
    week = api.submitted()
    emails, category, text, path = api.inbox.sent.pop()
    assert (emails, category) == (["admin1@x.co", "admin2@x.co"], "training_week_submitted")
    assert text == "Coach1 entregó la semana del 11 al 17 de enero."
    assert path == f"dashboard/training-sessions/week?date=2027-01-11&id={week['id']}"
    api.act("coach1", week, "submit")  # double click
    assert api.inbox.sent == []
    back = api.act("admin1", week, "review", approved=False,
                   sessions=[{"id": week["sessionIds"][0], "comment": "x"}]).json()
    emails, category, text, _ = api.inbox.sent.pop()
    assert (emails, category) == (["coach1@x.co"], "training_week_changes") and "1 sesión por corregir" in text
    again = api.act("coach1", back, "submit").json()
    api.act("admin1", again, "review", approved=True)
    assert [s[1] for s in api.inbox.sent] == ["training_week_submitted", "training_week_approved"]


def test_a_notice_that_fails_does_not_break_the_submission(api):
    api.inbox.broken = True
    week = api.submitted()
    assert week["status"] == "sent"
    assert api.act("admin1", week, "review", approved=True).status_code == 200


def test_reviewing_my_own_week_sends_me_nothing(api):
    api.accounts.settings["training_self_review_enabled"] = True
    own = api.submitted("admin1")
    assert [s[0] for s in api.inbox.sent] == [["admin2@x.co"]]
    api.act("admin1", own, "review", approved=True)
    assert len(api.inbox.sent) == 1

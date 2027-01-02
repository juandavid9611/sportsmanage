"""The board of whoever reviews, through the real routers, services and repos (moto)."""
import pytest

import di
from tests.training.test_season_plans_api import SeasonApi
from tests.training.test_training_sessions_api import BODY, OTHER_WS, ROLES, WS, Members
from tests.training.test_week_review_api import Names, Workspaces

DATES = {"since": "2027-01-11", "until": "2027-01-24"}
TUESDAY = "2027-01-12T23:00:00.000Z"


class OverviewApi(SeasonApi):
    def __init__(self):
        super().__init__()
        self.http.app.dependency_overrides[di.get_training_overview_service] = self.overviews

    def overviews(self):
        from repositories.microcycle_repo_ddb import MicrocycleRepo
        from repositories.plan_review_repo_ddb import PlanReviewRepo
        from repositories.season_plan_repo_ddb import SeasonPlanRepo
        from repositories.training_session_repo_ddb import TrainingSessionRepo
        from services.plan_history import PlanHistory
        from services.training_overview_service import TrainingOverviewService
        return TrainingOverviewService(MicrocycleRepo(), TrainingSessionRepo(), SeasonPlanRepo(),
                                       PlanHistory(PlanReviewRepo(), Names()), Members(ROLES), Workspaces())

    def board(self, who="admin1", **dates):
        res = self.week(who, "GET", "/overview", **{**DATES, **dates})
        assert res.status_code == 200, res.text
        return {row["coachId"]: row for row in res.json()}


@pytest.fixture
def api(finance_db):
    return OverviewApi()


def test_each_coach_of_the_categories_i_review(api):
    board = api.board()
    assert set(board) == {"coach1", "coach2"}  # not the disabled one, nor the coach of the other category
    row = board["coach1"]
    assert (row["coachName"], row["workspaceName"], row["workspaceId"]) == ("Coach1", "Sub 15", WS)
    # Who has not started to plan owes nothing.
    assert (row["started"], row["weeks"], row["sessions"], row["seasons"]) == (False, [], [], [])


def test_only_reviewers_and_a_sensible_range(api):
    assert api.week("coach1", "GET", "/overview", **DATES).status_code == 403
    assert api.week("player1", "GET", "/overview", **DATES).status_code == 403
    for bad in ({"since": "2027-02-01"}, {"until": "2028-01-01"}, {"since": "x"}):
        assert api.week("admin1", "GET", "/overview", **{**DATES, **bad}).status_code == 400


def test_the_weeks_say_how_they_were_submitted(api):
    week = api.planned()
    assert api.week("coach1", "POST", f"/{week['id']}/submit", {"updatedAt": week["updatedAt"]}).status_code == 200
    weeks = api.board()["coach1"]["weeks"]
    assert [(w["monday"], w["state"], w["late"], w["weekId"]) for w in weeks] == [
        ("2027-01-11", "sent", False, week["id"]), ("2027-01-18", "not_due", False, None)]


def test_without_a_season_nothing_is_owed_before_the_first_week(api):
    past = {"startDate": "2026-01-12", "endDate": "2026-01-18", "days": []}
    api.new_week(**past)
    weeks = api.board(since="2026-01-05", until="2026-01-25")["coach1"]["weeks"]
    assert [(w["monday"], w["state"]) for w in weeks] == [("2026-01-12", "missing"), ("2026-01-19", "missing")]


def test_with_a_season_only_its_weeks_are_owed(api):
    season = api.new()
    since = season["startDate"]
    row = api.board(since=since, until=since)["coach1"]
    assert row["started"] and len(row["weeks"]) == 1
    assert row["seasons"][0]["id"] == season["id"]
    assert len(row["seasons"][0]["mesocycles"]) == len(season["mesocycles"])
    before = api.board(since="2020-01-06", until="2020-01-12")["coach1"]
    assert before["started"] and before["weeks"] == [] and before["seasons"] == []


def test_the_sessions_carry_what_the_sums_need_and_nothing_heavy(api):
    exercise = {**BODY["exercises"][0], "content": "tactical", "moment": "defense"}
    sent = {**BODY, "date": TUESDAY, "expectedRpe": 5, "exercises": [exercise, {"name": "Libre"}]}
    saved = api("coach1", "POST", body=sent).json()
    assert [(e["content"], e["moment"]) for e in saved["exercises"]] == [("tactical", "defense"), (None, None)]
    api("coach1", "POST", body={**sent, "date": "2027-03-01T23:00:00Z"})
    assert api("coach_b", "POST", body=sent, ws=OTHER_WS).status_code == 200
    [session] = api.board()["coach1"]["sessions"]
    assert (session["id"], session["day"], session["expectedRpe"], session["result"]) == (saved["id"], "2027-01-12", 5, None)
    assert session["exercises"] == [{"durationMinutes": 15, "content": "tactical", "moment": "defense"},
                                    {"durationMinutes": 0, "content": None, "moment": None}]
    assert "coach_b" not in api.board()


def test_an_unknown_content_is_refused(api):
    bad = {**BODY, "exercises": [{"name": "X", "content": "magia"}]}
    assert api("coach1", "POST", body=bad).status_code == 422


def test_the_day_is_the_one_of_the_club(api):
    api("coach1", "POST", body={**BODY, "date": "2027-01-11T02:00:00Z"})  # Sunday 10, 9 p.m. in Bogota
    assert api.board()["coach1"]["sessions"] == []
    assert len(api.board(since="2027-01-04", until="2027-01-10")["coach1"]["sessions"]) == 1

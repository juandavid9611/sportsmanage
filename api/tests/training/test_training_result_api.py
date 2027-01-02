"""What was really trained: the planned effort of a session and its result, through the real router (moto)."""
from datetime import datetime, timedelta, timezone

import pytest

from tests.training.test_training_sessions_api import BODY, OTHER_WS, Api

RESULT = {"outcome": "done", "minutes": 70, "rpe": 7, "notes": " Buen ritmo "}


@pytest.fixture
def api(finance_db):
    return Api()


def new(api, days=-1, status="draft", **extra):
    date = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
    sid = api("coach1", "POST", body={**BODY, "date": date, **extra}).json()["id"]
    if status == "approved":
        api("coach1", "POST", f"/{sid}/send")
        assert api("admin1", "POST", f"/{sid}/review", {"approved": True}).status_code == 200
    return sid


@pytest.mark.parametrize("status", ["draft", "approved"])
def test_the_author_records_the_result_whatever_the_status(api, status):
    sid = new(api, status=status)
    before = api("coach1", "GET", f"/{sid}").json()
    saved = api("coach1", "PUT", f"/{sid}/result", RESULT).json()
    assert {k: saved["result"][k] for k in RESULT} == {**RESULT, "notes": "Buen ritmo"}
    assert saved["result"]["recordedBy"] == "coach1"
    assert (saved["status"], saved["updatedAt"]) == (status, before["updatedAt"])
    assert api("admin1", "GET", view="summary").json()[0]["result"]["rpe"] == 7
    assert api("coach1", "DELETE", f"/{sid}/result").json()["result"] is None


@pytest.mark.parametrize("user, code", [("coach2", 403), ("admin1", 403), ("player1", 403)])
def test_nobody_else_records_it(api, user, code):
    sid = new(api)
    assert api(user, "PUT", f"/{sid}/result", RESULT).status_code == code
    assert api(user, "DELETE", f"/{sid}/result").status_code == code
    assert api("coach_b", "PUT", f"/{sid}/result", RESULT, ws=OTHER_WS).status_code == 404


def test_a_session_of_today_can_be_recorded_and_a_later_one_cannot(api):
    assert api("coach1", "PUT", f"/{new(api, days=0)}/result", RESULT).status_code == 200
    assert api("coach1", "PUT", f"/{new(api, days=2)}/result", RESULT).status_code == 400


def test_a_session_that_was_not_trained_has_no_load(api):
    res = api("coach1", "PUT", f"/{new(api)}/result", {**RESULT, "outcome": "not_done"}).json()["result"]
    assert (res["minutes"], res["rpe"]) == (0, None)


@pytest.mark.parametrize("bad", [{"minutes": 0}, {"rpe": 11}, {"rpe": -1}, {"minutes": 601}, {"outcome": "x"}])
def test_wrong_results_are_rejected(api, bad):
    assert api("coach1", "PUT", f"/{new(api)}/result", {**RESULT, **bad}).status_code in (400, 422)


def test_players_see_neither_the_planned_effort_nor_the_result(api):
    sid = new(api, status="approved", expectedRpe=6)
    api("coach1", "PUT", f"/{sid}/result", RESULT)
    for session in (api("player1", "GET").json()[0], api("player1", "GET", f"/{sid}").json()):
        assert (session["expectedRpe"], session["result"]) == (None, None)


def test_editing_keeps_the_result_and_an_old_web_keeps_the_planned_effort(api):
    sid = new(api, expectedRpe=0)
    api("coach1", "PUT", f"/{sid}/result", RESULT)
    saved = api("coach1", "PUT", f"/{sid}", BODY).json()
    assert (saved["expectedRpe"], saved["result"]["minutes"]) == (0, 70)
    assert api("coach1", "PUT", f"/{sid}", {**BODY, "expectedRpe": 8}).json()["expectedRpe"] == 8
    assert api("coach1", "PUT", f"/{sid}", {**BODY, "expectedRpe": None}).json()["expectedRpe"] is None

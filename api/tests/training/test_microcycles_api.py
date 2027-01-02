"""/microcycles and the sessions hung on a week, through the real routers, services and repos (moto)."""
import pytest

import di
from api.microcycles import router
from repositories.ddb_session import club_event_table, microcycle_table, training_diagram_table, training_session_table
from tests.finance.test_expenses_support import ACC
from tests.training.test_training_sessions_api import BODY, OTHER_WS, WS, Api

WEEK = {"startDate": "2027-01-11", "endDate": "2027-01-17", "objective": "Salida limpia", "type": "competitive",
        "days": [{"date": "2027-01-13", "orientation": "strength", "load": "high"}]}


class WeekApi(Api):
    def __init__(self):
        super().__init__()
        self.http.app.include_router(router)

    def week(self, user, method, path="", body=None, ws=WS, **params):
        self.user = user
        return self.http.request(method, f"/microcycles{path}", json=body, params={"workspace_id": ws, **params})

    def new_week(self, user="coach1", **extra):
        res = self.week(user, "POST", body={**WEEK, **extra})
        assert res.status_code == 200, res.text
        return res.json()


def event(eid, start, type_="match", ws=WS, account=ACC):
    club_event_table().put_item(Item={"id": eid, "account_id": account, "workspace_id": ws, "type": type_,
                                      "title": eid, "start_at": start, "location": "Cancha 2"})


@pytest.fixture
def api(finance_db):
    return WeekApi()


def test_a_week_shows_labels_plan_and_calendar_in_the_club_timezone(api):
    event("domingo", "2027-01-18T01:00:00+00:00")  # Sunday 17, 8 p.m. in Bogota
    event("entreno", "2027-01-14T23:00:00+00:00", "training")
    event("otra_categoria", "2027-01-13T20:00:00+00:00", ws=OTHER_WS)
    event("otro_club", "2027-01-13T20:00:00+00:00", account="otro")
    week = api.new_week()
    assert [d["matchLabel"] for d in week["days"]] == ["MD-6", "MD-5", "MD-4", "MD-3", "MD-2", "MD-1", "MD"]
    assert week["days"][6]["matches"][0]["id"] == "domingo"
    assert [t["id"] for t in week["days"][3]["trainings"]] == ["entreno"]
    assert (week["days"][2]["orientation"], week["days"][2]["load"]) == ("strength", "high")
    assert (week["status"], week["version"], week["objective"]) == ("draft", 1, "Salida limpia")
    calendar = api.week("coach1", "GET", "/calendar", since="2027-01-11", until="2027-01-17").json()
    assert [d["matchLabel"] for d in calendar] == [d["matchLabel"] for d in week["days"]]


def test_moving_the_match_relabels_without_touching_the_plan(api):
    event("p", "2027-01-17T20:00:00+00:00")
    week = api.new_week()
    event("p", "2027-01-16T20:00:00+00:00")
    after = api.week("coach1", "GET", f"/{week['id']}").json()
    assert after["days"][2]["matchLabel"] == "MD-3" and after["days"][2]["orientation"] == "strength"


def test_a_week_is_created_with_its_sessions_and_a_double_click_does_not_repeat_it(api):
    event("entreno", "2027-01-12T23:00:00+00:00", "training")
    body = {"sessions": [{"title": "Fuerza", "date": "2027-01-12T23:00:00Z", "eventId": "entreno"},
                         {"title": "Velocidad", "date": "2027-01-15T01:00:00Z"}]}
    week = api.new_week(**body)
    assert [(s["title"], s["day"], s["status"]) for s in week["sessions"]] == [
        ("Fuerza", "2027-01-12", "draft"), ("Velocidad", "2027-01-14", "draft")]
    assert week["sessions"][0]["eventStart"] == "2027-01-12T23:00:00+00:00"
    assert api.week("coach1", "POST", body={**WEEK, **body}).status_code == 409
    assert len(api("coach1", "GET").json()) == 2


@pytest.mark.parametrize("bad", [
    {"endDate": "2027-01-12"},
    {"startDate": "11/01/2027"},
    {"type": "inventado"},
    {"sessions": [{"title": "Fuera", "date": "2027-01-20T23:00:00Z"}]},
    {"sessions": [{"title": "Sin fecha", "date": "ayer"}]},
    {"sessions": [{"title": "Evento ajeno", "date": "2027-01-12T23:00:00Z", "eventId": "no_existe"}]},
])
def test_invalid_weeks_store_nothing(api, bad):
    assert api.week("coach1", "POST", body={**WEEK, **bad}).status_code in (400, 422)
    assert microcycle_table().scan()["Items"] == [] and api("coach1", "GET").json() == []


def test_copying_a_week_moves_sessions_and_drawings(api):
    week = api.new_week()
    sid = api("coach1", "POST", body={**BODY, "microcycleId": week["id"], "expectedRpe": 6}).json()["id"]
    training_session_table().update_item(Key={"id": sid}, UpdateExpression="SET #r = :r", ExpressionAttributeNames={
        "#r": "result"}, ExpressionAttributeValues={":r": {"outcome": "done", "minutes": 60, "rpe": 7, "notes": "",
                                                          "recorded_by": "coach1", "recorded_at": "x"}})
    copy = api.new_week(startDate="2027-01-18", endDate="2027-01-24", copyFrom=week["id"], objective="", days=[])
    session = copy["sessions"][0]
    assert (session["day"], session["date"], session["status"]) == (
        "2027-01-19", "2027-01-19T23:00:00+00:00", "draft")
    assert (session["expectedRpe"], session["result"]) == (6, None)  # the plan is copied, what happened is not
    full = api("coach1", "GET", f"/{session['id']}").json()["exercises"][0]
    assert full["diagram"] == BODY["exercises"][0]["diagram"] and full["instructions"] == "Dos toques"
    assert copy["objective"] == "Salida limpia" and copy["days"][2]["orientation"] == "strength"
    assert len(training_diagram_table().scan()["Items"]) == 2


def test_only_the_author_changes_a_week_and_the_staff_reads_it(api):
    week = api.new_week()
    body = {**WEEK, "updatedAt": week["updatedAt"]}
    for other in ("coach2", "admin1"):
        assert api.week(other, "GET", f"/{week['id']}").status_code == 200
        assert api.week(other, "PUT", f"/{week['id']}", body).status_code == 403
        assert api.week(other, "DELETE", f"/{week['id']}").status_code == 403
        assert api(other, "POST", body={**BODY, "microcycleId": week["id"]}).status_code == 403


def test_players_and_other_categories_get_nothing(api):
    week = api.new_week()
    window = {"since": "2027-01-11", "until": "2027-01-17"}
    for who, ws in (("player1", WS), ("coach_b", WS)):
        assert api.week(who, "GET", ws=ws, **window).status_code == 403
        assert api.week(who, "GET", f"/{week['id']}", ws=ws).status_code == 403
    assert api.week("coach_b", "GET", f"/{week['id']}", ws=OTHER_WS).status_code == 404
    assert api.week("coach_b", "GET", ws=OTHER_WS, **window).json() == []
    api.account = "otro_club"
    assert api.week("coach1", "GET", f"/{week['id']}").status_code in (403, 404)


def test_the_list_brings_every_week_that_touches_the_dates(api):
    week = api.new_week()
    found = api.week("coach2", "GET", since="2027-01-17", until="2027-01-20").json()
    assert [w["id"] for w in found] == [week["id"]]
    assert api.week("coach2", "GET", since="2027-01-18", until="2027-01-20").json() == []


def test_saving_over_somebody_elses_save_is_a_conflict(api):
    week = api.new_week()
    first = {**WEEK, "objective": "Primero", "updatedAt": week["updatedAt"]}
    assert api.week("coach1", "PUT", f"/{week['id']}", first).json()["objective"] == "Primero"
    assert api.week("coach1", "PUT", f"/{week['id']}", {**first, "objective": "Segundo"}).status_code == 409
    assert api.week("coach1", "GET", f"/{week['id']}").json()["objective"] == "Primero"


def test_a_session_joins_and_leaves_the_week(api):
    week, sid = api.new_week(), api.new()
    path = f"/{week['id']}/sessions/{sid}"
    assert [s["id"] for s in api.week("coach1", "PUT", path).json()["sessions"]] == [sid]
    assert api.week("coach1", "PUT", path).status_code == 200  # again: nothing changes
    assert api("coach1", "GET", f"/{sid}").json()["microcycleId"] == week["id"]
    assert api("coach1", "POST", f"/{sid}/send").status_code == 409  # goes with its week
    # saving the session, even from a web that does not know about weeks, keeps it in the week
    assert api("coach1", "PUT", f"/{sid}", BODY).json()["microcycleId"] == week["id"]
    shorter = {**WEEK, "startDate": "2027-01-14", "days": [], "updatedAt": week["updatedAt"]}
    assert api.week("coach1", "PUT", f"/{week['id']}", shorter).status_code == 400
    assert api.week("coach1", "DELETE", path).json()["sessions"] == []
    assert api("coach1", "POST", f"/{sid}/send").status_code == 200
    assert api.week("coach1", "PUT", path).status_code == 409


def test_a_session_of_another_coach_or_out_of_the_dates_does_not_join(api):
    week, foreign = api.new_week(), api.new("coach2")
    assert api.week("coach1", "PUT", f"/{week['id']}/sessions/{foreign}").status_code == 403
    far = api("coach1", "POST", body={**BODY, "date": "2027-02-12T23:00:00Z"}).json()["id"]
    assert api.week("coach1", "PUT", f"/{week['id']}/sessions/{far}").status_code == 400


def test_deleting_a_session_takes_it_out_and_deleting_the_week_keeps_the_sessions(api):
    week = api.new_week()
    a, b = (api("coach1", "POST", body={**BODY, "microcycleId": week["id"]}).json()["id"] for _ in range(2))
    assert api("coach1", "DELETE", f"/{a}").status_code == 200
    assert api.week("coach1", "GET", f"/{week['id']}").json()["sessionIds"] == [b]
    assert api.week("coach1", "DELETE", f"/{week['id']}").status_code == 200
    assert api("coach1", "GET", f"/{b}").json()["microcycleId"] is None
    assert api.week("coach1", "GET", f"/{week['id']}").status_code == 404

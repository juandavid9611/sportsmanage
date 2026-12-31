"""/season-plans through the real router, service and repos (moto)."""
import pytest

import di
from api.season_plans import router
from repositories.ddb_session import plan_review_table, season_plan_table
from tests.finance.test_expenses_support import ACC
from tests.training.test_microcycles_api import event
from tests.training.test_training_sessions_api import OTHER_WS, ROLES, WS, Members
from tests.training.test_week_review_api import Inbox, Names, ReviewApi, Workspaces

MESOS = [
    {"id": "m1", "name": "Pretemporada", "type": "introductory", "startDate": "2027-01-11", "endDate": "2027-02-07"},
    {"id": "m2", "name": "Competencia", "type": "competitive", "startDate": "2027-02-08", "endDate": "2027-03-14"},
]
SEASON = {
    "name": "Apertura 2027", "startDate": "2027-01-11", "endDate": "2027-06-27", "stage": "formation",
    "trainingDays": [{"weekday": 1, "time": "18:00", "location": "Cancha 1"}], "system": "4-3-3",
    "principles": {"attack": "Salir jugando", "setPieceFor": "Primer palo"},
    "objectives": [{"id": "o1", "dimension": "tactical", "text": "Salida limpia", "indicator": "Salidas", "target": "60 %"}],
    "periods": [{"id": "p1", "type": "general", "startDate": "2027-01-11", "endDate": "2027-02-07"}],
    "mesocycles": MESOS,
}


class SeasonApi(ReviewApi):
    def __init__(self):
        super().__init__()
        self.http.app.include_router(router)
        self.http.app.dependency_overrides[di.get_season_plan_service] = self.seasons

    def seasons(self):
        from repositories.plan_review_repo_ddb import PlanReviewRepo
        from repositories.season_plan_repo_ddb import SeasonPlanRepo
        from services.plan_history import PlanHistory
        from services.season_plan_service import SeasonPlanService
        from services.training_notices import TrainingNotices
        return SeasonPlanService(SeasonPlanRepo(), di.get_microcycle_service(), PlanHistory(PlanReviewRepo(), Names()),
                                 Members(ROLES), Workspaces(), TrainingNotices(self.inbox, Names(), Members(ROLES)))

    def season(self, user, method, path="", body=None, ws=WS, **params):
        self.user = user
        return self.http.request(method, f"/season-plans{path}", json=body, params={"workspace_id": ws, **params})

    def new(self, user="coach1", **extra):
        res = self.season(user, "POST", body={**SEASON, **extra})
        assert res.status_code == 200, res.text
        return res.json()

    def act(self, user, plan, action, **body):
        return self.season(user, "POST", f"/{plan['id']}/{action}", {"updatedAt": plan["updatedAt"], **body})

    def edit(self, plan, **changes):
        return self.season("coach1", "PUT", f"/{plan['id']}", {**SEASON, "updatedAt": plan["updatedAt"], **changes})

    def detail(self, plan, meso="m1", **changes):
        return self.season("coach1", "PUT", f"/{plan['id']}/mesocycles/{meso}",
                           {"updatedAt": plan["updatedAt"], "objective": "Base física", **changes})


@pytest.fixture
def api(finance_db):
    return SeasonApi()


def test_a_season_is_stored_read_and_listed(api):
    plan = api.new()
    assert plan["principles"]["attack"] == "Salir jugando" and plan["principles"]["setPieceFor"] == "Primer palo"
    assert plan["trainingDays"] == SEASON["trainingDays"] and plan["objectives"] == SEASON["objectives"]
    assert [(m["id"], m["status"], m["objective"]) for m in plan["mesocycles"]] == [("m1", "draft", ""), ("m2", "draft", "")]
    assert api.season("coach2", "GET", f"/{plan['id']}").json() == plan
    assert [p["id"] for p in api.season("admin1", "GET").json()] == [plan["id"]]
    assert api.season("coach1", "POST", body=SEASON).status_code == 409  # double click


@pytest.mark.parametrize("bad", [
    {"name": "  "},
    {"endDate": "2027-01-12"},
    {"endDate": "2027-02-30"},
    {"mesocycles": [MESOS[0], {**MESOS[1], "startDate": "2027-02-07"}]},
    {"mesocycles": [{**MESOS[0], "startDate": "2027-01-04"}]},
    {"mesocycles": [{**MESOS[0], "endDate": "2027-01-13"}]},
    {"mesocycles": [MESOS[0], {**MESOS[1], "id": "m1"}]},
    {"periods": [{"id": "p", "type": "inventado", "startDate": "2027-01-11", "endDate": "2027-02-07"}]},
])
def test_invalid_seasons_store_nothing(api, bad):
    assert api.season("coach1", "POST", body={**SEASON, **bad}).status_code in (400, 422)
    assert season_plan_table().scan()["Items"] == []


def test_moving_a_mesocycle_keeps_what_was_written_in_it(api):
    plan = api.detail(api.new(), loads=["medium", "high", None], objectiveIds=["o1", "gone"],
                      content={"tactical": 40, "physical": 60}).json()
    longer = {**MESOS[0], "endDate": "2027-01-31"}
    moved = api.edit(plan, mesocycles=[MESOS[1], longer]).json()
    first = moved["mesocycles"][0]
    assert (first["endDate"], first["objective"], first["loads"]) == ("2027-01-31", "Base física", ["medium", "high", None])
    assert first["objectiveIds"] == ["o1"] and first["content"]["physical"] == 60 and first["content"]["setPieces"] == 0


def test_an_old_version_is_never_saved_over_a_new_one(api):
    plan = api.new()
    assert api.edit(plan, name="Otro nombre").status_code == 200
    assert api.edit(plan, name="Pestaña vieja").status_code == 409
    assert api.detail(plan).status_code == 409
    assert api.season("coach1", "GET", f"/{plan['id']}").json()["name"] == "Otro nombre"


def test_only_the_author_writes_and_players_and_others_read_nothing(api):
    plan = api.new()
    for other in ("coach2", "admin1"):
        assert api.season(other, "PUT", f"/{plan['id']}", {**SEASON, "updatedAt": plan["updatedAt"]}).status_code == 403
        assert api.season(other, "DELETE", f"/{plan['id']}").status_code == 403
        assert api.act(other, plan, "submit").status_code == 403
    for user, ws in (("player1", WS), ("coach_b", WS)):
        assert api.season(user, "GET", f"/{plan['id']}", ws=ws).status_code == 403
        assert api.season(user, "GET", ws=ws).status_code == 403
    assert api.season("coach_b", "GET", f"/{plan['id']}", ws=OTHER_WS).status_code == 404
    api.account = "otro"
    assert api.season("coach1", "GET", f"/{plan['id']}").status_code in (403, 404)


def test_the_season_is_submitted_once_and_locked(api):
    plan = api.new()
    sent = api.act("coach1", plan, "submit").json()
    assert sent["status"] == "sent" and [m["status"] for m in sent["mesocycles"]] == ["draft", "draft"]
    assert api.act("coach1", plan, "submit").json()["updatedAt"] == sent["updatedAt"]  # double click
    assert [r["kind"] for r in api.season("coach1", "GET", f"/{plan['id']}/history").json()] == ["submitted"]
    assert api.edit(sent).status_code == 409 and api.season("coach1", "DELETE", f"/{plan['id']}").status_code == 409
    assert api.detail(sent).status_code == 200  # the mesocycles go on their own
    emails, category, text, path = api.inbox.sent[0]
    assert set(emails) == {"admin1@x.co", "admin2@x.co"} and category == "training_season_submitted"
    assert "Coach1" in text and path.endswith(f"season/{plan['id']}")


def test_an_empty_season_or_mesocycle_is_not_submitted(api):
    assert api.act("coach1", api.new(mesocycles=[]), "submit").status_code == 400
    plan = api.new(startDate="2027-01-04", objectives=[{"id": "o", "dimension": "social", "text": " "}])
    assert api.act("coach1", plan, "submit").status_code == 400
    assert api.act("coach1", plan, "submit", mesocycleId="m1").status_code == 400
    assert api.act("coach1", plan, "submit", mesocycleId="nada").status_code == 400
    assert plan_review_table().scan()["Items"] == []


def test_the_reviewer_asks_for_changes_and_then_approves(api):
    sent = api.act("coach1", api.new(), "submit").json()
    assert api.act("coach2", sent, "review", approved=True).status_code == 403
    assert api.act("admin1", sent, "review", approved=False).status_code == 400  # says nothing
    back = api.act("admin1", sent, "review", approved=False, comment="Falta la parte social").json()
    assert (back["status"], back["reviewComment"], back["reviewedBy"]) == ("rejected", "Falta la parte social", "admin1")
    assert api.act("admin1", back, "review", approved=True).status_code == 409
    again = api.act("coach1", api.edit(back, diagnosis="Grupo joven").json(), "submit").json()
    done = api.act("admin1", again, "review", approved=True).json()
    assert done["status"] == "approved" and api.edit(done).status_code == 409
    assert [c for _, c, _, _ in api.inbox.sent] == [
        "training_season_submitted", "training_season_changes", "training_season_submitted", "training_season_approved"]


def test_a_mesocycle_is_reviewed_alone_and_then_stays_in_place(api):
    plan = api.detail(api.new()).json()
    sent = api.act("coach1", plan, "submit", mesocycleId="m1").json()
    assert (sent["status"], sent["mesocycles"][0]["status"]) == ("draft", "sent")
    assert [(r["planId"], r["mesocycleId"], r["coachName"]) for r in api.season("admin1", "GET", "/inbox").json()] == [
        (plan["id"], "m1", "Coach1")]
    done = api.act("admin1", sent, "review", mesocycleId="m1", approved=True).json()
    assert done["mesocycles"][0]["status"] == "approved" and done["mesocycles"][1]["status"] == "draft"
    assert api.season("admin1", "GET", "/inbox").json() == []
    assert api.detail(done).status_code == 409
    assert api.edit(done, mesocycles=[{**MESOS[0], "endDate": "2027-01-31"}, MESOS[1]]).status_code == 409
    assert api.edit(done, mesocycles=[MESOS[1]]).status_code == 409
    assert api.edit(done, mesocycles=[MESOS[0]]).status_code == 200
    assert "Pretemporada" in api.inbox.sent[-1][2]


def test_how_it_went_is_written_without_a_new_review(api):
    sent = api.act("coach1", api.detail(api.new()).json(), "submit", mesocycleId="m1").json()
    done = api.act("admin1", sent, "review", mesocycleId="m1", approved=True).json()
    path, body = f"/{done['id']}/mesocycles/m1/evaluation", {"updatedAt": done["updatedAt"], "evaluation": "Se cumplió"}
    assert api.season("coach2", "PUT", path, body).status_code == 403
    after = api.season("coach1", "PUT", path, body).json()["mesocycles"][0]
    assert (after["evaluation"], after["status"]) == ("Se cumplió", "approved")


def test_nobody_approves_their_own_plan_unless_the_club_allows_it(api):
    sent = api.act("admin1", api.new("admin1"), "submit").json()
    assert api.act("admin1", sent, "review", approved=True).status_code == 403
    api.accounts.settings["training_self_review_enabled"] = True
    assert api.act("admin1", sent, "review", approved=True).json()["selfReviewed"] is True


@pytest.mark.parametrize("part", [{}, {"mesocycleId": "m1"}])
def test_a_new_version_keeps_the_approved_one(api, part):
    sent = api.act("coach1", api.detail(api.new()).json(), "submit", **part).json()
    done = api.act("admin1", sent, "review", approved=True, **part).json()
    fresh = api.act("coach1", done, "new-version", **part).json()
    now = fresh["mesocycles"][0] if part else fresh
    assert (now["status"], now["version"]) == ("draft", 2)
    row = api.season("coach1", "GET", f"/{done['id']}/history").json()[-1]
    assert (row["kind"], row["version"], row["mesocycleId"]) == ("new_version", 1, part.get("mesocycleId"))
    assert row["snapshot"]["name"] == ("Pretemporada" if part else "Apertura 2027")
    assert api.act("coach1", fresh, "new-version", **part).status_code == 409


def test_comments_answers_and_resolved(api):
    plan = api.new()
    path = f"/{plan['id']}/comments"
    root = api.season("admin1", "POST", path, {"text": "¿Y los porteros?", "mesocycleId": "m1"}).json()
    assert root["mesocycleId"] == "m1"
    assert api.season("coach1", "POST", path, {"text": "Van aparte", "replyTo": root["id"]}).json()["replyTo"] == root["id"]
    assert api.season("coach1", "POST", path, {"text": "x", "mesocycleId": "nada"}).status_code == 400
    assert api.season("coach1", "POST", path, {"text": "x", "replyTo": "nada"}).status_code == 400
    encoded = root["id"].replace("#", "%23")
    assert api.season("coach1", "PUT", f"{path}/{encoded}", {"resolved": True}).json()["resolved"] is True


def test_matches_of_the_category_by_local_day(api):
    event("a", "2027-02-08T01:00:00+00:00")  # Sunday 7, 8 p.m. in Bogota
    event("entreno", "2027-02-09T01:00:00+00:00", "training")
    event("otra", "2027-02-09T01:00:00+00:00", ws=OTHER_WS)
    event("ajeno", "2027-02-09T01:00:00+00:00", account="otro")
    event("fuera", "2027-08-08T01:00:00+00:00")
    found = api.season("coach1", "GET", "/matches", since="2027-01-11", until="2027-06-27").json()
    assert [(m["id"], m["date"]) for m in found] == [("a", "2027-02-07")]


def test_a_draft_is_deleted_and_a_failed_notice_breaks_nothing(api):
    plan = api.new()
    assert api.season("coach1", "DELETE", f"/{plan['id']}").status_code == 200
    assert season_plan_table().scan()["Items"] == []
    api.inbox.broken = True
    assert api.act("coach1", api.new(), "submit").json()["status"] == "sent"


def test_a_season_belongs_to_its_club(api):
    plan = api.new()
    season_plan_table().update_item(Key={"id": plan["id"]}, UpdateExpression="SET account_id = :a",
                                    ExpressionAttributeValues={":a": "otro"})
    assert ACC != "otro" and api.season("coach1", "GET").json() == []
    assert api.season("coach1", "GET", f"/{plan['id']}").status_code == 404

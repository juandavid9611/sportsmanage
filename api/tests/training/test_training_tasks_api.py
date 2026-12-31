"""The task library through the real router, service and repo (moto)."""
import pytest

from api.training_tasks import router
from repositories.ddb_session import training_diagram_table, training_task_table
from tests.training.test_training_sessions_api import WS, Api

DIAGRAM = {"schemaVersion": 2, "tokens": [{"id": "t", "x": 1.5}]}
TASK = {"name": " Rondo 4v2 ", "principle": "Tercer hombre", "moment": "attack", "kind": "possession",
        "physical": "endurance", "ageGroups": ["u12", "u14"], "minPlayers": 6, "maxPlayers": 8, "length": 12, "width": 12,
        "durationMinutes": 15, "instructions": "Dos toques", "variants": "Un toque", "diagram": DIAGRAM}


class TaskApi(Api):
    def __init__(self):
        super().__init__()
        self.http.app.include_router(router)

    def __call__(self, user, method, path="", body=None, ws=WS):
        self.user = user
        return self.http.request(method, f"/training-tasks{path}", json=body, params={"workspace_id": ws})

    def new_task(self, user="coach1", share="private"):
        tid = self(user, "POST", body=TASK).json()["id"]
        if share != "private":
            assert self(user, "PUT", f"/{tid}/share", {"share": "proposed"}).status_code == 200
        if share == "club":
            assert self("admin1", "PUT", f"/{tid}/share", {"share": "club"}).status_code == 200
        return tid

    def ids(self, user, ws=WS):
        return [t["id"] for t in self(user, "GET", ws=ws).json()["tasks"]]


@pytest.fixture
def api(finance_db):
    return TaskApi()


def test_a_task_comes_back_as_it_was_saved(api):
    tid = api.new_task()
    task = api("coach1", "GET", f"/{tid}").json()
    assert {k: task[k] for k in TASK} == {**TASK, "name": "Rondo 4v2"}
    assert (task["share"], task["createdBy"], task["hasDiagram"]) == ("private", "coach1", True)
    [listed] = api("coach1", "GET").json()["tasks"]
    assert "diagram" not in listed and listed["hasDiagram"] and listed["minPlayers"] == 6
    assert "body" not in training_task_table().scan()["Items"][0]


def test_only_the_author_sees_a_private_task(api):
    tid = api.new_task()
    for user in ("coach2", "admin1"):
        assert api.ids(user) == []
        for method, path, body in (("GET", "", None), ("PUT", "", TASK), ("DELETE", "", None),
                                   ("PUT", "/share", {"share": "private"})):
            assert api(user, method, f"/{tid}{path}", body).status_code == 404


def test_proposed_is_for_the_reviewers_and_club_for_every_coach_of_the_account(api):
    tid = api.new_task(share="proposed")
    assert api.ids("admin1") == [tid] and api.ids("coach2") == []
    assert api("admin1", "PUT", f"/{tid}", TASK).status_code == 403  # read it, not rewrite it
    assert api("admin1", "PUT", f"/{tid}/share", {"share": "club"}).json()["share"] == "club"
    assert api.ids("coach2") == [tid] and api.ids("coach_b", ws="ws_b") == [tid]


def test_a_club_task_only_changes_in_the_hands_of_a_reviewer(api):
    tid = api.new_task(share="club")
    for user in ("coach1", "coach2"):
        assert api(user, "PUT", f"/{tid}", TASK).status_code == 403
        assert api(user, "DELETE", f"/{tid}").status_code == 403
        assert api(user, "PUT", f"/{tid}/share", {"share": "private"}).status_code == 403
    assert api("admin1", "PUT", f"/{tid}", {**TASK, "name": "Otro"}).json()["name"] == "Otro"
    # taken out of the club it goes back to its author, and the reviewer no longer sees it
    assert api("admin1", "PUT", f"/{tid}/share", {"share": "private"}).json() == {"id": tid, "share": "private"}
    assert api.ids("coach1") == [tid] and api.ids("admin1") == []


def test_a_coach_cannot_publish(api):
    tid = api.new_task()
    assert api("coach1", "PUT", f"/{tid}/share", {"share": "club"}).status_code == 403
    assert api("coach1", "PUT", f"/{tid}/share", {"share": "proposed"}).status_code == 200
    assert api("coach1", "PUT", f"/{tid}/share", {"share": "private"}).status_code == 200


def test_players_and_other_accounts_have_no_library(api):
    tid = api.new_task(share="club")
    for user in ("player1", "coach_b"):
        assert api(user, "GET").status_code == 403
        assert api(user, "PUT", f"/{tid}/favorite", {"favorite": True}).status_code == 403
    api.account = "other"
    assert api("coach1", "GET", f"/{tid}").status_code in (403, 404)


def test_the_repo_never_answers_a_task_of_another_account(api):
    from repositories.training_task_repo_ddb import TrainingTaskRepo
    tid, repo = api.new_task(), TrainingTaskRepo()
    assert repo.get(tid, "other") is repo.get_diagram(tid, "other") is None
    assert repo.list_by_account("other") == []


def test_favourites_are_of_each_person_and_take_templates_too(api):
    tid = api.new_task(share="club")
    for task in (tid, "sm-01"):
        assert api("coach2", "PUT", f"/{task}/favorite", {"favorite": True}).status_code == 200
    assert api("coach2", "GET").json()["favorites"] == sorted([tid, "sm-01"])
    library = api("coach1", "GET").json()
    assert library["favorites"] == [] and len(library["tasks"]) == 1
    for _ in range(2):
        api("coach2", "PUT", f"/{tid}/favorite", {"favorite": False})
    assert api("coach2", "GET").json()["favorites"] == ["sm-01"]
    # the row of the favourites is not a task
    assert api("coach2", "GET", "/favorites%23acc%23coach2").status_code == 404


def test_deleting_or_leaving_a_task_without_drawing_leaves_no_drawing_behind(api):
    a, b = api.new_task(), api.new_task()
    assert api("coach1", "PUT", f"/{a}", {**TASK, "diagram": None}).json()["hasDiagram"] is False
    assert api("coach1", "GET", f"/{a}").json()["diagram"] is None
    assert api("coach1", "DELETE", f"/{b}").json() == {"deleted_task_id": b}
    assert training_diagram_table().scan()["Items"] == [] and api.ids("coach1") == [a]


@pytest.mark.parametrize("bad", [{"name": "  "}, {"minPlayers": 9}, {"moment": "x"}, {"ageGroups": ["u99"]},
                                 {"length": 500}, {"instructions": "x" * 3001}])
def test_invalid_input(api, bad):
    assert api("coach1", "POST", body={**TASK, **bad}).status_code == 422


def test_an_edit_over_a_newer_version_is_refused(api, monkeypatch):
    from repositories.training_task_repo_ddb import TrainingTaskRepo
    tid, read = api.new_task(), TrainingTaskRepo.get

    def stale(self, *args):
        return {**read(self, *args), "updated_at": "2020"}
    monkeypatch.setattr(TrainingTaskRepo, "get", stale)
    for method, path, body in (("PUT", "", TASK), ("DELETE", "", None), ("PUT", "/share", {"share": "proposed"})):
        assert api("coach1", method, f"/{tid}{path}", body).status_code == 409

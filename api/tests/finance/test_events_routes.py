"""The canonical /events routes (router): the permission matrix of plan R2.4 through the REAL auth chain
(only the JWT and the membership store are faked), tenant isolation, the freeze (503, Spanish detail), cursor
tampering. The service is the real EventService on moto."""
from unittest import mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from repositories.ddb_session import club_roster_table, club_tournament_table, participation_table
from services.event_writes import FROZEN_DETAIL
from tests.test_events_api import FakeMemberships

ACC, OTHER_ACC = "acc1", "acc2"
START = "2026-12-01T15:00:00+00:00"


def member(role, account=ACC, workspace="ws1"):
    return {"account_id": account, "workspace_id": workspace, "role": role}


@pytest.fixture
def world(finance_db, monkeypatch):
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.delenv("EVENT_WRITES", raising=False)
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import events
    from repositories.event_repo_ddb import EventRepo
    from repositories.club_roster_repo_ddb import ClubRosterRepo
    from repositories.club_tournament_repo_ddb import ClubTournamentRepo
    from repositories.s3_adapter import S3Adapter
    from repositories.participation_repo_ddb import ParticipationRepo
    from services.event_service import EventService
    from services.event_writes import EventWrites
    from services.participation_service import ParticipationService

    club_tournament_table().put_item(Item={"id": "ct1", "account_id": ACC, "workspace_id": "ws1", "name": "Liga"})
    club_roster_table().put_item(Item={"id": "r1", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1",
                                       "user_id": "u-player"})
    repo = EventRepo()
    # A folded match: the frozen legacy maps stay on the item, the facts are the player's row.
    repo.create({"id": "ev1", "account_id": ACC, "workspace_id": "ws1", "type": "match", "category": "match",
                 "title": "vs Rojos", "start_at": START, "all_day": False, "participants": {},
                 "bookers": {"u-player": {"id": "u-player", "name": "Jugador", "goals": 0}},
                 "competition_id": "ct1", "club_match_id": "ev1", "calendar_event_id": "ev1", "has_details": True,
                 "lineup": {"saved_at": START, "entries": [{"roster_entry_id": "r1", "called_up": True}]},
                 "lineup_saved_at": START})
    participation_table().put_item(Item={
        "id": "ev1#u-player", "account_id": ACC, "workspace_id": "ws1", "event_id": "ev1", "user_id": "u-player",
        "name": "Jugador", "rsvp": "no", "attended": False, "goals": 0, "roster_entry_id": "r1", "called_up": True,
        "lineup_status": "", "minutes": 0, "created_at": START, "updated_at": START})
    repo.create({"id": "foreign", "account_id": OTHER_ACC, "workspace_id": "ws1", "type": "match",
                 "title": "otra cuenta", "start_at": START})
    people = ParticipationService(ParticipationRepo(), roster=ClubRosterRepo(), writes=EventWrites())
    svc = EventService(repo, writes=EventWrites(), s3=S3Adapter(), competitions=ClubTournamentRepo(),
                       roster=ClubRosterRepo(), participations=people)

    def client(memberships, sub="u1", name="Uno"):
        app = FastAPI()
        app.include_router(events.router)
        claims = mock.Mock(claims={"sub": sub, "name": name})
        app.dependency_overrides[auth.auth] = lambda: claims
        app.dependency_overrides[auth.get_current_user] = lambda: {"sub": sub, "name": name}
        app.dependency_overrides[di.get_membership_service] = lambda: FakeMemberships(memberships)
        app.dependency_overrides[di.get_event_service] = lambda: svc
        return TestClient(app)

    return client, repo


W = {"workspace_id": "ws1"}
ROUTES = {  # name: (method, path, params, json, roles allowed)
    "list": ("GET", "/events", W, None, {"user", "coach", "admin"}),
    "get": ("GET", "/events/ev1", {}, None, {"user", "coach", "admin"}),
    "create": ("POST", "/events", W, {"title": "Nuevo", "start_at": START}, {"coach", "admin"}),
    "update": ("PUT", "/events/ev1", W, {"title": "Final"}, {"coach", "admin"}),
    "delete": ("DELETE", "/events/ev1", W, None, {"coach", "admin"}),
    "participate": ("POST", "/events/ev1/participate", W, {"value": True}, {"user", "coach", "admin"}),
    "booker": ("PATCH", "/events/ev1/bookers/u-player", W, {"name": "goals", "value": "2"}, {"coach", "admin"}),
    "presign": ("POST", "/events/ev1/images/presign", W, [{"file_name": "a.jpg", "content_type": "image/jpeg"}],
                {"coach", "admin"}),
    "images": ("POST", "/events/ev1/images", W, ["a.jpg"], {"coach", "admin"}),
    "lineup": ("PUT", "/events/ev1/lineup", W, {"entries": [{"rosterEntryId": "r1", "calledUp": True}]},
               {"coach", "admin"}),
    "lineup_stat": ("PATCH", "/events/ev1/lineup/r1", W, {"name": "goals", "value": "1"}, {"coach", "admin"}),
    "leave_competition": ("DELETE", "/events/ev1/competition", W, None, {"coach", "admin"}),
    "create_competition_only": ("POST", "/events", {**W, "competition_only": "true"},
                                {"title": "vs Azules", "category": "match", "start_at": START,
                                 "competition_id": "ct1"}, {"coach", "admin"}),
}


def call(client, name, **params):
    method, path, base_params, body, _ = ROUTES[name]
    return client.request(method, path, params={**base_params, **params}, json=body)


@pytest.mark.parametrize("name", sorted(ROUTES))
@pytest.mark.parametrize("role", ["user", "coach", "admin", "team_owner", "outsider"])
def test_permission_matrix(world, name, role):
    client, repo = world
    memberships = [member("coach", workspace="ws9")] if role == "outsider" else [member(role)]
    if role == "outsider" and name == "get":
        allowed = True  # like GET /events/{id}: an account member of any workspace can read an event by id
    else:
        allowed = role in ROUTES[name][4]
    before = repo.get("ev1", ACC)
    res = call(client(memberships), name)
    if allowed:
        assert res.status_code == 200, res.text
    else:
        assert res.status_code in (401, 403), res.text
        assert repo.get("ev1", ACC) == before


def test_another_accounts_event_is_not_found_by_any_route(world):
    client, repo = world
    c = client([member("admin")])
    for name in ("get", "update", "delete", "participate", "booker", "lineup", "presign", "images", "lineup_stat", "leave_competition"):
        method, path, params, body, _ = ROUTES[name]
        res = c.request(method, path.replace("ev1", "foreign"), params=params, json=body)
        assert res.status_code == 404, (name, res.text)
    assert repo.get("foreign", OTHER_ACC)["title"] == "otra cuenta"
    assert [i["id"] for i in c.get("/events", params=W).json()["items"]] == ["ev1"]


def test_a_member_cannot_pick_another_account(world):
    client, _ = world
    assert client([member("admin")]).get("/events", params={**W, "account_id": OTHER_ACC}).status_code == 403


def test_an_event_of_another_workspace_is_400_like_the_old_routes(world):
    client, repo = world
    repo.create({"id": "ev2", "account_id": ACC, "workspace_id": "ws2", "type": "other", "title": "x",
                 "start_at": START})
    c = client([member("admin"), member("admin", workspace="ws2")])
    res = c.put("/events/ev2", params=W, json={"title": "y"})
    assert res.status_code == 400 and res.json()["detail"] == "Event does not belong to workspace ws1"


def test_create_takes_the_workspace_of_the_query_and_answers_the_wire(world):
    client, _ = world
    c = client([member("admin")])
    res = c.post("/events", params=W, json={"title": "Entreno", "category": "training", "start_at": START})
    assert res.status_code == 200
    item = res.json()
    assert item["workspace_id"] == "ws1" and item["type"] == "training" and "account_id" not in item
    assert c.post("/events", params=W, json={"title": "x", "start_at": START, "workspace_id": "ws2"}).status_code == 400
    assert c.post("/events", params=W, json={"title": "x"}).status_code == 400
    assert c.post("/events", params=W, json={"title": "x", "start_at": START, "id": "mine"}).status_code == 400


def test_bookers_cannot_be_written_through_the_events_bodies(world):
    client, repo = world
    c = client([member("admin")])
    assert c.post("/events", params=W, json={"title": "x", "start_at": START, "bookers": {}}).status_code == 400
    assert c.put("/events/ev1", params=W, json={"bookers": {}}).status_code == 400
    assert "u-player" in repo.get("ev1", ACC)["bookers"]


def test_delete_answers_404_when_the_event_is_gone_in_between(world, monkeypatch):
    client, repo = world
    from services.event_service import EventService
    monkeypatch.setattr(EventService, "delete", lambda self, event_id, account_id: False)
    assert client([member("admin")]).delete("/events/ev1", params=W).status_code == 404


def test_participate_answers_the_event_with_the_new_participant(world):
    client, _ = world
    res = client([member("user")], sub="u7", name="Siete").post("/events/ev1/participate", params=W,
                                                                json={"value": True})
    assert res.json()["participants"] == {"u7": "Siete"} and set(res.json()["bookers"]) == {"u-player", "u7"}
    assert res.json()["lineup"]["entries"][0]["roster_entry_id"] == "r1"


def test_the_old_attendance_patch_answers_the_old_map(world):
    client, _ = world
    res = client([member("coach")]).patch("/events/ev1/bookers/u-player", params=W, json={"name": "goals",
                                                                                         "value": "2"})
    assert res.status_code == 200 and res.json()["bookers"]["u-player"]["goals"] == 2


def test_a_write_conflict_is_409(world, monkeypatch):
    client, _ = world
    from repositories.participation_repo_ddb import ParticipationRepo
    monkeypatch.setattr(ParticipationRepo, "apply", lambda *a, **k: False)
    res = client([member("user")], sub="u7", name="Siete").post("/events/ev1/participate", params=W,
                                                                json={"value": True})
    assert res.status_code == 409


@pytest.mark.parametrize("name", ["create", "update", "delete", "participate", "booker", "presign", "images",
                                  "lineup", "lineup_stat", "leave_competition", "create_competition_only"])
def test_every_write_answers_503_with_the_spanish_detail_while_frozen(world, monkeypatch, name):
    client, repo = world
    monkeypatch.setenv("EVENT_WRITES", "frozen")
    before = repo.get("ev1", ACC)
    res = call(client([member("admin")]), name)
    assert res.status_code == 503 and res.json() == {"detail": FROZEN_DETAIL}
    assert repo.get("ev1", ACC) == before


def test_reads_keep_working_while_frozen(world, monkeypatch):
    client, _ = world
    monkeypatch.setenv("EVENT_WRITES", "frozen")
    c = client([member("user")])
    assert call(c, "list").status_code == 200 and call(c, "get").status_code == 200


def test_list_filters_and_cursor_tampering(world):
    client, repo = world
    for i in range(3):
        repo.create({"id": f"t{i}", "account_id": ACC, "workspace_id": "ws1", "type": "training",
                     "title": "e", "start_at": f"2026-12-0{i + 2}T15:00:00+00:00"})
    c = client([member("user")])
    seen, cursor = [], None
    for _ in range(10):  # the type filter runs after the limit: a page can be empty and still have a cursor
        page = c.get("/events", params={**W, "type": "training", "limit": 1, **({"cursor": cursor} if cursor else {})}).json()
        seen += [i["id"] for i in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert seen == ["t0", "t1", "t2"]
    page = c.get("/events", params={**W, "limit": 1}).json()
    assert page["next_cursor"]
    assert [i["id"] for i in c.get("/events", params={**W, "competition_id": "ct1"}).json()["items"]] == ["ev1"]
    for bad in ("garbage", page["next_cursor"][:-3] + "abc"):
        assert c.get("/events", params={**W, "cursor": bad}).status_code == 400
    # A cursor of ws1 replayed on another workspace the caller belongs to is refused.
    c2 = client([member("user"), member("user", workspace="ws2")])
    assert c2.get("/events", params={"workspace_id": "ws2", "cursor": page["next_cursor"]}).status_code == 400
    assert c.get("/events", params={**W, "type": "money"}).status_code == 422
    assert c.get("/events", params={**W, "since": "garbage"}).status_code == 400


def test_lineup_and_booker_errors_are_400(world):
    client, _ = world
    c = client([member("admin")])
    assert c.patch("/events/ev1/bookers/u-nobody", params=W, json={"name": "goals", "value": "1"}).status_code == 400
    assert c.put("/events/ev1/lineup", params=W,
                 json={"entries": [{"rosterEntryId": "r-nobody", "calledUp": True}]}).status_code == 400
    assert c.patch("/events/ev1/lineup/r1", params=W, json={"name": "goals", "value": "-1"}).status_code == 400


def test_without_the_table_the_routes_answer_503(world):
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import di
    client, _ = world
    c = client([member("admin")])
    c.app.dependency_overrides[di.get_event_service] = lambda: None
    assert c.get("/events/ev1").status_code == 503


def test_events_validates_the_four_categories_and_generates_training_titles(world):
    client, repo = world
    c = client([member("admin")])
    assert c.post("/events", params=W, json={"title": "x", "start_at": START, "category": "money"}).status_code == 400
    friendly = c.post("/events", params=W, json={"title": "Amistoso", "start_at": START, "category": "friendly"})
    assert friendly.status_code == 200 and friendly.json()["type"] == "match"
    training = c.post("/events", params=W, json={"title": "Entreno", "start_at": START, "category": "training"})
    assert training.json()["title"] == "Entrenamiento Martes 1 de Diciembre de 2026 - 10:00 AM"
    moved = c.put(f"/events/{training.json()['id']}", params=W,
                  json={"start_at": "2026-12-02T15:00:00+00:00", "title": "typed"})
    assert moved.json()["title"] == "Entrenamiento Miércoles 2 de Diciembre de 2026 - 10:00 AM"


def test_notify_false_skips_the_new_event_notice_and_the_default_sends_it(world):
    client, _ = world
    c = client([member("admin")])
    body = {"title": "Partido", "category": "match", "start_at": START}
    with mock.patch("services.event_service.EventService.notify_created") as notice:
        assert c.post("/events", params=W, json=body).status_code == 200
        assert notice.call_count == 1
        assert c.post("/events", params={**W, "notify": "false"}, json=body).status_code == 200
        assert notice.call_count == 1  # the second create sent nothing


def test_competition_only_creates_the_legacy_competition_match(world):
    client, repo = world
    c = client([member("admin")])
    body = {"title": "vs Azules", "category": "match", "start_at": START, "competition_id": "ct1"}
    with mock.patch("services.event_service.EventService.notify_created") as notice:
        res = c.post("/events", params={**W, "competition_only": "true"}, json=body)
        assert res.status_code == 200, res.text
        assert notice.call_count == 0
        # Even an explicit notify=true is forced off.
        assert c.post("/events", params={**W, "competition_only": "true", "notify": "true"}, json=body).status_code == 200
        assert notice.call_count == 0
    item = repo.get(res.json()["id"], ACC)
    assert not item.get("calendar_event_id") and not item.get("has_details")
    assert item["club_match_id"] == item["id"] and item["competition_id"] == "ct1"


def test_competition_only_needs_a_competition(world):
    client, _ = world
    res = client([member("admin")]).post("/events", params={**W, "competition_only": "true"},
                                         json={"title": "x", "category": "match", "start_at": START})
    assert res.status_code == 400


def test_create_without_competition_only_is_unchanged(world):
    client, repo = world
    with mock.patch("services.event_service.EventService.notify_created") as notice:
        res = client([member("admin")]).post("/events", params=W, json={
            "title": "Partido", "category": "match", "start_at": START, "competition_id": "ct1"})
        assert notice.call_count == 1
    item = repo.get(res.json()["id"], ACC)
    assert item["calendar_event_id"] == item["id"] and item["has_details"] is True


def test_leaving_the_competition_keeps_an_event_on_the_calendar(world):
    client, repo = world
    res = client([member("admin")]).delete("/events/ev1/competition", params=W)
    assert res.status_code == 200 and res.json() == {"event_id": "ev1", "outcome": "removed_from_competition"}
    item = repo.get("ev1", ACC)
    assert item and not item.get("competition_id") and not item.get("club_match_id")
    assert not item.get("lineup_saved_at") and item["calendar_event_id"] == "ev1"
    row = participation_table().get_item(Key={"id": "ev1#u-player"})["Item"]
    assert "called_up" not in row and row["attended"] is False


def test_leaving_the_competition_deletes_a_bare_competition_match(world):
    client, repo = world
    c = client([member("admin")])
    created = c.post("/events", params={**W, "competition_only": "true"}, json={
        "title": "vs Azules", "category": "match", "start_at": START, "competition_id": "ct1"}).json()
    res = c.delete(f"/events/{created['id']}/competition", params=W)
    assert res.status_code == 200 and res.json() == {"event_id": created["id"], "outcome": "deleted"}
    assert repo.get(created["id"], ACC) is None


def test_leaving_the_competition_of_an_event_of_another_workspace_is_400(world):
    client, repo = world
    repo.create({"id": "ev2", "account_id": ACC, "workspace_id": "ws2", "type": "other", "title": "x",
                 "start_at": START})
    c = client([member("admin"), member("admin", workspace="ws2")])
    assert c.delete("/events/ev2/competition", params=W).status_code == 400
    assert repo.get("ev2", ACC)
    assert c.delete("/events/nope/competition", params=W).status_code == 404

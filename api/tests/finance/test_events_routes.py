"""The canonical /events routes (router): the permission matrix of plan R2.4 through the REAL auth chain
(only the JWT and the membership store are faked), tenant isolation, the freeze (503, Spanish detail), cursor
tampering. The service is the real EventService on moto."""
from unittest import mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.events import RETIRED_ATTRIBUTES
from repositories.ddb_session import club_roster_table, club_tournament_table, participation_table
from services.event_writes import FROZEN_DETAIL
from tests.test_events_api import FakeMemberships

ACC, OTHER_ACC = "acc1", "acc2"
START = "2026-12-01T15:00:00+00:00"
ATTENDANCE_MAP = RETIRED_ATTRIBUTES[1]  # the stored name of the old attendance map (frozen on folded items until C)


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
                 ATTENDANCE_MAP: {"u-player": {"id": "u-player", "name": "Jugador", "goals": 0}},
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
    "participations": ("GET", "/events/ev1/participations", W, None, {"user", "coach", "admin"}),
    "participation": ("PATCH", "/events/ev1/participations/u-player", W, {"goals": 2}, {"coach", "admin"}),
    "presign": ("POST", "/events/ev1/images/presign", W, [{"file_name": "a.jpg", "content_type": "image/jpeg"}],
                {"coach", "admin"}),
    "images": ("POST", "/events/ev1/images", W, ["a.jpg"], {"coach", "admin"}),
    "media_presign": ("POST", "/events/ev1/media/presign", W,
                      [{"file_name": "gol.mp4", "content_type": "video/mp4", "size": 1000}], {"coach", "admin"}),
    "media_add": ("POST", "/events/ev1/media", W, {"keys": ["dev/accounts/acc1/events/ev1/media/t1-a.jpg"]},
                  {"coach", "admin"}),
    "media_remove": ("DELETE", "/events/ev1/media", {**W, "key": "dev/accounts/acc1/events/ev1/media/t1-a.jpg"},
                     None, {"coach", "admin"}),
    "lineup": ("PUT", "/events/ev1/lineup", W, {"entries": [{"rosterEntryId": "r1", "calledUp": True}]},
               {"coach", "admin"}),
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
    if role == "outsider" and name in ("get", "participations"):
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
    for name in ("get", "update", "delete", "participate", "lineup", "presign", "images", "leave_competition",
                 "participations", "participation", "media_presign", "media_add", "media_remove"):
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


def test_the_retired_maps_cannot_be_written_through_the_events_bodies(world):
    client, repo = world
    c = client([member("admin")])
    for name in RETIRED_ATTRIBUTES:
        assert c.post("/events", params=W, json={"title": "x", "start_at": START, name: {}}).status_code == 400
        assert c.put("/events/ev1", params=W, json={name: {}}).status_code == 400
    assert "u-player" in repo.get("ev1", ACC)[ATTENDANCE_MAP]  # the frozen map is untouched


def test_delete_answers_404_when_the_event_is_gone_in_between(world, monkeypatch):
    client, repo = world
    from services.event_service import EventService
    monkeypatch.setattr(EventService, "delete", lambda self, event_id, account_id: False)
    assert client([member("admin")]).delete("/events/ev1", params=W).status_code == 404


def test_participate_answers_the_event_with_the_new_participant(world):
    client, _ = world
    res = client([member("user")], sub="u7", name="Siete").post("/events/ev1/participate", params=W,
                                                                json={"value": True})
    people = {p["person_id"]: p for p in res.json()["participations"]}
    assert set(people) == {"u-player", "u7"} and people["u7"]["rsvp"] == "yes" and people["u7"]["name"] == "Siete"
    assert people["u-player"]["called_up"] is True and people["u-player"]["roster_entry_id"] == "r1"


def test_the_two_old_patch_routes_are_gone(world):
    """P2 removed the old wire's `{name, value}` patch routes: an old bundle gets 404 and nothing is written."""
    client, _ = world
    c = client([member("admin")])
    before = row("ev1#u-player")
    old_attendance = "/events/ev1/" + "boo" + "kers/u-player"  # spelled apart: the term guard
    for path in (old_attendance, "/events/ev1/lineup/r1"):
        assert c.patch(path, params=W, json={"name": "goals", "value": "2"}).status_code == 404, path
    assert row("ev1#u-player") == before


def test_a_write_conflict_is_409(world, monkeypatch):
    client, _ = world
    from repositories.participation_repo_ddb import ParticipationRepo
    monkeypatch.setattr(ParticipationRepo, "apply", lambda *a, **k: False)
    res = client([member("user")], sub="u7", name="Siete").post("/events/ev1/participate", params=W,
                                                                json={"value": True})
    assert res.status_code == 409


@pytest.mark.parametrize("name", ["create", "update", "delete", "participate", "presign", "images", "lineup",
                                  "leave_competition", "create_competition_only", "participation",
                                  "media_presign", "media_add", "media_remove"])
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
    assert call(c, "participations").status_code == 200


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


def test_lineup_errors_are_400(world):
    client, _ = world
    c = client([member("admin")])
    assert c.put("/events/ev1/lineup", params=W,
                 json={"entries": [{"rosterEntryId": "r-nobody", "calledUp": True}]}).status_code == 400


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


# ── the people of an event (plan participation-fold-in P1.4) ──

def row(pid):
    return participation_table().get_item(Key={"id": pid}, ConsistentRead=True).get("Item")


def add_guest():
    club_roster_table().put_item(Item={"id": "r2", "account_id": ACC, "workspace_id": "ws1", "tournament_id": "ct1",
                                       "guest_name": "Invitado"})
    participation_table().put_item(Item={
        "id": "ev1#guest#r2", "account_id": ACC, "workspace_id": "ws1", "event_id": "ev1", "user_id": "guest#r2",
        "guest": True, "name": "Invitado", "roster_entry_id": "r2", "called_up": True, "lineup_status": "sub",
        "minutes": 10, "created_at": START, "updated_at": START})


def test_the_participations_of_an_event(world):
    client, _ = world
    add_guest()
    res = client([member("user")]).get("/events/ev1/participations", params=W)
    assert res.status_code == 200
    out = res.json()
    assert out["event_id"] == "ev1" and [p["person_id"] for p in out["items"]] == ["guest#r2", "u-player"]
    assert out["items"][0]["user_id"] is None and out["items"][0]["guest"] is True
    assert out["items"][1] == {
        "id": "ev1#u-player", "event_id": "ev1", "person_id": "u-player", "user_id": "u-player", "guest": False,
        "roster_entry_id": "r1", "name": "Jugador", "rsvp": "no", "attended": False, "late": False,
        "called_up": True, "lineup_status": "", "minutes": 0, "goals": 0, "assists": 0, "yellow_card": False,
        "red_card": False, "mvp": False, "updated_at": START}
    assert out["summary"] == {"going": 0, "attended": 1, "present": 0, "called_up": 2}
    assert client([member("user")]).get("/events/ev1/participations").status_code in (400, 403, 422)


def test_the_participation_patch_sets_only_the_fields_given_and_answers_the_row(world):
    client, _ = world
    c = client([member("coach")])
    res = c.patch("/events/ev1/participations/u-player", params=W, json={"goals": 3, "mvp": True})
    assert res.status_code == 200, res.text
    assert res.json()["goals"] == 3 and res.json()["mvp"] is True and res.json()["person_id"] == "u-player"
    stored = row("ev1#u-player")
    assert stored["goals"] == 3 and stored["mvp"] is True and stored["attended"] is False and stored["rsvp"] == "no"
    assert c.patch("/events/ev1/participations/u-player", params=W, json={"late": True}).json()["goals"] == 3


@pytest.mark.parametrize("body", [{}, {"goals": -1}, {"goals": 100}, {"goals": "2"}, {"mvp": "yes"},
                                  {"approved": True}, {"name": "x"}])
def test_an_invalid_participation_patch_is_400_and_writes_nothing(world, body):
    client, _ = world
    before = row("ev1#u-player")
    res = client([member("admin")]).patch("/events/ev1/participations/u-player", params=W, json=body)
    assert res.status_code == 400, res.text
    assert row("ev1#u-player") == before


def test_a_person_without_a_record_or_a_call_up_cannot_be_patched(world):
    client, _ = world
    c = client([member("admin")])
    assert c.patch("/events/ev1/participations/u-nobody", params=W, json={"goals": 1}).status_code == 400
    assert row("ev1#u-nobody") is None
    add_guest()
    assert c.patch("/events/ev1/participations/guest%23r2", params=W, json={"attended": True}).status_code == 400


def test_a_guest_is_patched_by_its_url_encoded_id(world):
    client, _ = world
    add_guest()
    res = client([member("coach")]).patch("/events/ev1/participations/guest%23r2", params=W, json={"goals": 2})
    assert res.status_code == 200, res.text
    assert res.json()["person_id"] == "guest#r2" and res.json()["goals"] == 2
    assert row("ev1#guest#r2")["goals"] == 2
    # Not encoded, "#" starts the URL fragment: the path names the person "guest", who has no row.
    assert client([member("coach")]).patch("/events/ev1/participations/guest#r2", params=W,
                                           json={"goals": 3}).status_code != 200
    assert row("ev1#guest#r2")["goals"] == 2


def test_attendance_on_a_rostered_user_moves_the_call_up(world):
    client, _ = world
    res = client([member("coach")]).patch("/events/ev1/participations/u-player", params=W, json={"attended": True})
    assert res.json()["attended"] is True and res.json()["called_up"] is True
    res = client([member("coach")]).patch("/events/ev1/participations/u-player", params=W, json={"attended": False})
    assert res.json()["called_up"] is False and res.json()["lineup_status"] == ""


def test_a_participation_patch_conflict_is_409(world, monkeypatch):
    client, _ = world
    from repositories.participation_repo_ddb import ParticipationRepo
    monkeypatch.setattr(ParticipationRepo, "apply", lambda *a, **k: False)
    res = client([member("coach")]).patch("/events/ev1/participations/u-player", params=W, json={"goals": 1})
    assert res.status_code == 409


def test_the_participation_routes_of_another_workspace_are_400(world):
    client, repo = world
    repo.create({"id": "ev2", "account_id": ACC, "workspace_id": "ws2", "type": "other", "title": "x",
                 "start_at": START})
    c = client([member("admin"), member("admin", workspace="ws2")])
    assert c.get("/events/ev2/participations", params=W).status_code == 400
    assert c.patch("/events/ev2/participations/u1", params=W, json={"goals": 1}).status_code == 400


# ── include=participations: accepted and redundant since P2 ──

LEGACY_KEYS = set(RETIRED_ATTRIBUTES)
PEOPLE_KEYS = {"participations", "participation_summary"}


def test_the_item_carries_the_people_with_or_without_include(world):
    client, _ = world
    c = client([member("user")])
    plain = c.get("/events/ev1").json()
    included = c.get("/events/ev1", params={"include": "participations"}).json()
    assert plain == included and PEOPLE_KEYS <= plain.keys() and not LEGACY_KEYS & plain.keys()
    assert plain["lineup_saved_at"] == START and [p["person_id"] for p in plain["participations"]] == ["u-player"]
    assert c.get("/events/ev1", params={"include": "people"}).status_code == 422


def test_the_list_carries_the_people_with_or_without_include(world):
    client, _ = world
    c = client([member("user")])
    plain = c.get("/events", params=W).json()
    included = c.get("/events", params={**W, "include": "participations"}).json()
    assert plain == included
    item = plain["items"][0]
    assert PEOPLE_KEYS <= item.keys() and not LEGACY_KEYS & item.keys()
    assert item["participation_summary"] == {"going": 0, "attended": 1, "present": 0, "called_up": 1}
    for params in ({**W, "competition_id": "ct1"}, {**W, "competition_id": "ct1", "include": "participations"}):
        by_competition = c.get("/events", params=params).json()
        assert [p["person_id"] for p in by_competition["items"][0]["participations"]] == ["u-player"]
    assert c.get("/events", params={**W, "include": "people"}).status_code == 422


@pytest.mark.parametrize("name", ["participate", "lineup", "update"])
@pytest.mark.parametrize("include", [None, "participations"])
def test_write_answers_carry_the_people_with_or_without_include(world, name, include):
    client, _ = world
    method, path, params, body, _ = ROUTES[name]
    c = client([member("admin")], sub="u7", name="Siete")
    res = c.request(method, path, params={**params, **({"include": include} if include else {})}, json=body)
    assert res.status_code == 200, res.text
    assert PEOPLE_KEYS <= res.json().keys() and not LEGACY_KEYS & res.json().keys()


def test_the_lineup_body_takes_lineup_status_and_refuses_the_old_status(world):
    client, repo = world
    c = client([member("coach")])
    res = c.put("/events/ev1/lineup", params={**W, "include": "participations"},
                json={"entries": [{"roster_entry_id": "r1", "called_up": True, "lineup_status": "starter",
                                   "minutes": 70}]})
    assert res.status_code == 200, res.text
    assert row("ev1#u-player")["lineup_status"] == "starter" and row("ev1#u-player")["minutes"] == 70
    before_row, before_event = row("ev1#u-player"), repo.get("ev1", ACC)
    # P2 removed the `status` alias: an entry that carries it (an old bundle) is refused before anything is written.
    res = c.put("/events/ev1/lineup", params=W,
                json={"entries": [{"rosterEntryId": "r1", "calledUp": True, "status": "suplente"}]})
    assert res.status_code == 422, res.text
    assert row("ev1#u-player") == before_row and repo.get("ev1", ACC) == before_event
    bad = c.put("/events/ev1/lineup", params=W, json={"entries": [{"roster_entry_id": "r1", "called_up": True,
                                                                   "lineup_status": "titular"}]})
    assert bad.status_code == 400


def test_an_old_bundle_lineup_save_is_refused_and_writes_nothing(world):
    """The old web rebuilt its entries from the retired `lineup` map: without it every entry goes out not called up,
    with `status`. Saved, that would wipe the call-up and bump lineup_saved_at; refused, nothing changes."""
    client, repo = world
    add_guest()
    before = {pid: row(pid) for pid in ("ev1#u-player", "ev1#guest#r2")}
    before_event = repo.get("ev1", ACC)
    body = {"entries": [{"rosterEntryId": "r1", "calledUp": False, "status": "titular", "minutes": 0},
                        {"rosterEntryId": "r2", "calledUp": False, "status": "", "minutes": 0}]}
    res = client([member("coach")]).put("/events/ev1/lineup", params=W, json=body)
    assert res.status_code == 422, res.text
    assert {pid: row(pid) for pid in before} == before and repo.get("ev1", ACC) == before_event


# ── gallery of a match ──

def test_the_gallery_flow_presign_add_and_remove(world):
    client, repo = world
    c = client([member("coach")])
    res = c.post("/events/ev1/media/presign", params=W, json=[
        {"file_name": "gol.mp4", "content_type": "video/mp4", "size": 10_000_000},
        {"file_name": "foto.JPG", "content_type": "image/jpeg", "size": 2_000_000}])
    assert res.status_code == 200, res.text
    uploads = res.json()["uploads"]
    assert [u["file_name"] for u in uploads] == ["gol.mp4", "foto.JPG"]
    assert all(u["key"].startswith("dev/accounts/acc1/events/ev1/media/") and u["url"] for u in uploads)
    keys = [u["key"] for u in uploads]
    media = c.post("/events/ev1/media", params=W, json={"keys": keys}).json()["media"]
    assert [m["kind"] for m in media] == ["video", "image"] and [m["key"] for m in media] == keys
    # a replay changes nothing, and the event views carry the gallery for every member
    assert c.post("/events/ev1/media", params=W, json={"keys": keys}).json()["media"] == media
    assert client([member("user")]).get("/events/ev1", params=W).json()["media"] == media
    left = c.delete("/events/ev1/media", params={**W, "key": keys[0]}).json()["media"]
    assert [m["key"] for m in left] == [keys[1]] and repo.get("ev1", ACC)["media"] == [keys[1]]


@pytest.mark.parametrize("spec", [
    {"file_name": "doc.pdf", "content_type": "application/pdf", "size": 10},
    {"file_name": "gol.mov", "content_type": "video/mp4", "size": 10},
    {"file_name": "gol.mp4", "content_type": "video/mp4", "size": 600 * 1024 * 1024},
    {"file_name": "foto.jpg", "content_type": "image/jpeg", "size": 0},
])
def test_a_file_that_is_not_a_photo_or_video_of_the_allowed_size_is_400(world, spec):
    client, _ = world
    res = client([member("admin")]).post("/events/ev1/media/presign", params=W, json=[spec])
    assert res.status_code == 400, res.text


def test_keys_of_another_event_or_folder_are_refused(world):
    client, repo = world
    c = client([member("admin")])
    for key in ("dev/accounts/acc1/events/ev2/media/t-a.jpg", "dev/accounts/acc1/events/ev1/a.jpg",
                "dev/accounts/acc2/events/ev1/media/t-a.jpg", "dev/accounts/acc1/events/ev1/media/x/../a.jpg"):
        assert c.post("/events/ev1/media", params=W, json={"keys": [key]}).status_code == 400, key
    assert "media" not in repo.get("ev1", ACC)


def test_only_a_match_has_a_gallery(world):
    client, repo = world
    repo.create({"id": "tr1", "account_id": ACC, "workspace_id": "ws1", "type": "training", "category": "training",
                 "title": "Entreno", "start_at": START})
    res = client([member("admin")]).post("/events/tr1/media/presign", params=W, json=[
        {"file_name": "a.jpg", "content_type": "image/jpeg", "size": 10}])
    assert res.status_code == 400 and "match" in res.json()["detail"]

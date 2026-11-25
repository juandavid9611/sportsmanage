"""Golden tests of the legacy adapters (plan remove-tour-term, R2.5): replay the captured flow of the OLD routes
(tests/fixtures/legacy_wire/flow.json, captured from the old services before the rewrite) through
api/legacy_routes.py on the canonical Event, and compare every answer field by field.

Normalisation is the capture's: ids and clocks fixed, presigned signatures dropped, scan lists sorted by id. The old
model minted one id per source (calendar, tour, match); the Event has one id, so the golden ids are mapped to the
new ones as the create answers reveal them (calendar id, tour id and match id of one event map to the same id).

ALLOWED_DIFFERENCES below is the complete list of what may differ; anything else fails.
"""
import json
import pathlib
from typing import Any
from unittest import mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.events import to_utc_iso, training_title
from tests.finance.conftest import finance_db  # noqa: F401  (the moto tables)
from tests.finance.legacy_wire_capture import (
    ACC, ADMIN, FIXED_UTC, WS, _Accounts, _Notifier, _Users, _normalize, _plain, _scan,
)

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures" / "legacy_wire"
FLOW = json.loads((FIXTURES / "flow.json").read_text(encoding="utf-8"))
PARTICIPATION = json.loads((FIXTURES / "participation.json").read_text(encoding="utf-8"))
USERS = {s["request"]["user"]: None for s in FLOW["steps"]}
ID_KEYS = ("id", "tourId", "clubMatchId", "calendarEventId")

ALLOWED_DIFFERENCES = {
    "D11 dates": "start/end and available.startDate/endDate are rendered from start_at/end_at (UTC, whole seconds) "
                 "as epoch ms: compared as instants (sub-second ms and raw ISO source strings are not kept)",
    "generated training titles": "a training's calendar `title` is the generated title its details name always had "
                                 "(owner decision 1), not the typed one",
    "D13 image keys": "new uploads are stored under .../events/<id>/ instead of .../tours/<id>/",
    "createdAt": "a tour's createdAt is the event's created_at (UTC ISO from the service clock), not the old "
                 "naive datetime.now()",
    "deleted calendar pointer": "after DELETE /calendar/{id} the tour's calendarEventId is null; the old tour kept "
                                "a dangling pointer to the deleted calendar event",
}
# The steps whose tour items carry a calendarEventId of a calendar event deleted earlier in the flow.
AFTER_CALENDAR_DELETE = {"tours_list_workspace_after_delete"}


class Ids:
    def __init__(self):
        self.n = 0

    def __call__(self):
        self.n += 1
        return f"ev{self.n:04d}"


def _client(ctx):
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import legacy_routes
    from repositories.event_repo_ddb import EventRepo
    from repositories.club_roster_repo_ddb import ClubRosterRepo
    from repositories.club_tournament_repo_ddb import ClubTournamentRepo
    from repositories.participation_repo_ddb import ParticipationRepo
    from repositories.s3_adapter import S3Adapter
    from services.event_service import EventService
    from services.event_lineup_sync import EventLineupSync
    from services.event_writes import EventWrites
    from services.participation_sync import ParticipationSync

    participations = ParticipationRepo()
    svc = EventService(
        EventRepo(), writes=EventWrites(), s3=S3Adapter(), notifier=_Notifier(), user_svc=_Users(),
        competitions=ClubTournamentRepo(), roster=ClubRosterRepo(),
        participation_sync=ParticipationSync(participations, clock=lambda: FIXED_UTC, alert=lambda **k: None),
        lineup_sync=EventLineupSync(participations, ClubRosterRepo(), clock=lambda: FIXED_UTC,
                                    alert=lambda **k: None),
        clock=lambda: FIXED_UTC, new_id=Ids())
    app = FastAPI()
    for router in (legacy_routes.calendar_router, legacy_routes.tours_router, legacy_routes.matches_router):
        app.include_router(router)
    app.dependency_overrides.update({
        di.get_event_service: lambda: svc,
        di.get_account_service: _Accounts,
        auth.get_current_user: lambda: ctx["user"],
        auth.get_account_id: lambda: ctx["account"],
        auth.get_account_role: lambda: "admin",
        auth.get_workspace_role: lambda: "admin",
    })
    return TestClient(app), svc


def _seed():
    from repositories.ddb_session import club_roster_table, club_tournament_table
    club_tournament_table().put_item(Item={"id": "ct-golden", "account_id": ACC, "workspace_id": WS,
                                           "name": "Liga Golden", "category": "Libre",
                                           "created_at": FIXED_UTC, "updated_at": FIXED_UTC})
    club_roster_table().put_item(Item={"id": "r-user", "account_id": ACC, "workspace_id": WS,
                                       "tournament_id": "ct-golden", "user_id": "u-player-1", "number": 9,
                                       "position": "DEL", "created_at": FIXED_UTC, "updated_at": FIXED_UTC})
    club_roster_table().put_item(Item={"id": "r-guest", "account_id": ACC, "workspace_id": WS,
                                       "tournament_id": "ct-golden", "guest_name": "Invitado Golden", "number": 4,
                                       "position": "DEF", "created_at": FIXED_UTC, "updated_at": FIXED_UTC})


# ── id mapping and the allowed differences ──

def _map(value: Any, ids: dict[str, str]) -> Any:
    if isinstance(value, str):
        for old, new in ids.items():
            value = value.replace(old, new)
        return value
    if isinstance(value, dict):
        return {k: _map(v, ids) for k, v in value.items()}
    if isinstance(value, list):
        return [_map(v, ids) for v in value]
    return value


def _learn(golden: Any, new: Any, ids: dict[str, str]) -> None:
    if isinstance(golden, dict) and isinstance(new, dict):
        for key in ID_KEYS:
            g, n = golden.get(key), new.get(key)
            if isinstance(g, str) and isinstance(n, str):
                assert ids.get(g, n) == n, f"golden id {g} maps to {ids.get(g)} and {n}"
                ids[g] = n


def _deleted_calendar_pointers(value: Any) -> Any:
    """'deleted calendar pointer': tours whose calendar event was deleted (golden: dangling id; new: null)."""
    if isinstance(value, list):
        return [_deleted_calendar_pointers(v) for v in value]
    if isinstance(value, dict) and "eventType" in value and value.get("eventType") != "match":
        return {**value, "calendarEventId": "<deleted calendar event>"}
    return value


def _allowed(value: Any, *, training_titles: set[str]) -> Any:
    """Apply ALLOWED_DIFFERENCES to one answer (golden or new) so both compare equal where the plan says so."""
    if isinstance(value, list):
        out = [_allowed(v, training_titles=training_titles) for v in value]
        if all(isinstance(v, dict) and "id" in v for v in out):
            out.sort(key=lambda v: str(v["id"]))
        return out
    if isinstance(value, str):
        return value.replace("/tours/", "/events/")                         # D13
    if not isinstance(value, dict):
        return value
    out = {k: _allowed(v, training_titles=training_titles) for k, v in value.items()}
    for key in ("start", "end"):                                            # D11
        if key in out and out[key] is not None:
            out[key] = to_utc_iso(out[key])
    if isinstance(out.get("available"), dict):                              # D11
        out["available"] = {k: to_utc_iso(v) for k, v in out["available"].items()}
    if "createdAt" in out and "eventType" in out:                           # createdAt
        assert out["createdAt"], "a tour always has a createdAt"
        out["createdAt"] = "<created>"
    if out.get("createTour") is True and out.get("category") == "training" and "title" in out:  # decision 1
        out["title"] = training_title(out.get("start"))
    return out


@pytest.fixture
def replay(finance_db, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.delenv("EVENT_WRITES", raising=False)
    _seed()
    ctx = {"user": ADMIN, "account": ACC}
    client, svc = _client(ctx)
    users = {"u-admin": ADMIN, "u-player-1": {"sub": "u-player-1", "name": "Jugador Uno"},
             "u-player-2": {"sub": "u-player-2", "name": "Jugador Dos"}}
    ids: dict[str, str] = {}
    results = []
    participation_before_delete = None
    training_titles = {s["request"]["body"]["title"] for s in FLOW["steps"]
                       if s["request"]["method"] in ("POST", "PUT") and s["request"]["path"] == "/calendar"
                       and (s["request"]["body"] or {}).get("category") == "training"}
    from repositories.ddb_session import participation_table
    for step in FLOW["steps"]:
        req = step["request"]
        if step["name"] == "calendar_delete_training_keeps_tour":
            participation_before_delete = _scan(participation_table())
        ctx["user"], ctx["account"] = users[req["user"]], req["account"]
        path, body = _map(req["path"], ids), _map(req["body"], ids)
        res = client.request(req["method"], path, params=req["params"], json=body)
        answer = _normalize(path, _plain(res.json()))
        if req["method"] == "POST" and res.status_code == 200:
            _learn(step["response"], answer, ids)
        results.append((step, res.status_code, answer))
    return results, ids, training_titles, participation_before_delete, _scan(participation_table())


def test_every_old_route_answers_what_the_old_code_answered(replay):
    results, ids, training_titles, _, _ = replay
    failures = []
    for step, status, answer in results:
        expected = _allowed(_map(step["response"], ids), training_titles=training_titles)
        actual = _allowed(answer, training_titles=training_titles)
        if step["name"] in AFTER_CALENDAR_DELETE:
            expected, actual = _deleted_calendar_pointers(expected), _deleted_calendar_pointers(actual)
        if status != step["status"] or actual != expected:
            failures.append(f"{step['name']}: status {status} (golden {step['status']})\n"
                            f"  golden: {json.dumps(expected, ensure_ascii=False, sort_keys=True)}\n"
                            f"  new:    {json.dumps(actual, ensure_ascii=False, sort_keys=True)}")
    assert not failures, "\n".join(failures)


def test_one_event_stands_for_the_calendar_event_its_tour_and_its_match(replay):
    _, ids, _, _, _ = replay
    by_new: dict[str, set[str]] = {}
    for old, new in ids.items():
        by_new.setdefault(new, set()).add(old)
    assert {"gold0001", "gold0003", "gold0004"} in by_new.values()  # match + tour + calendar event


def test_participation_rows_are_the_old_rows(replay):
    _, ids, _, before, after = replay
    assert before == sorted(_map(PARTICIPATION["before_delete"], ids), key=lambda r: r["id"])
    assert after == sorted(_map(PARTICIPATION["after_delete"], ids), key=lambda r: r["id"])


def test_the_allowed_differences_are_the_documented_ones_only():
    assert set(ALLOWED_DIFFERENCES) == {"D11 dates", "generated training titles", "D13 image keys", "createdAt",
                                        "deleted calendar pointer"}


# ── behaviour of the adapters beyond the captured flow ──

@pytest.fixture
def legacy(finance_db, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.delenv("EVENT_WRITES", raising=False)
    _seed()
    ctx = {"user": ADMIN, "account": ACC}
    client, svc = _client(ctx)
    return client, svc, ctx


W = {"workspace_id": WS}


def migrated(svc):
    """A migrated paired event (tour id, legacy calendar and match ids) and a migrated calendar-only one."""
    svc.repo.create({"id": "tour_old", "account_id": ACC, "workspace_id": WS, "type": "match", "category": "match",
                     "title": "vs Viejos", "start_at": "2025-11-24T16:00:00+00:00", "all_day": False,
                     "participants": {}, "bookers": {}, "calendar_event_id": "cal-old", "club_match_id": "m-old",
                     "competition_id": "ct-golden", "opponent": "vs Viejos", "migration_digest": "d",
                     "has_details": True})
    svc.repo.create({"id": "cal_c2", "account_id": ACC, "workspace_id": WS, "type": "other", "category": "money",
                     "title": "Cuota", "start_at": "2025-11-30T16:00:00+00:00", "all_day": True,
                     "participants": {}, "calendar_event_id": "c2", "migration_digest": "d"})


def test_legacy_ids_resolve_on_every_old_route(legacy):
    client, svc, _ = legacy
    migrated(svc)
    calendar = {i["id"]: i for i in client.get("/calendar", params=W).json()}
    assert calendar["cal-old"]["tourId"] == "tour_old" and calendar["cal-old"]["clubMatchId"] == "m-old"
    assert calendar["c2"]["tourId"] is None
    assert client.get("/tours/tour_old").json()["calendarEventId"] == "cal-old"
    assert client.get("/tours/cal_c2").status_code == 404  # a calendar-only event had no tour
    matches = client.get("/club-tournaments/ct-golden/matches", params=W).json()
    assert [(m["id"], m["calendarEventId"]) for m in matches] == [("m-old", "cal-old")]
    assert client.post("/calendar/cal-old/participate", params=W, json={"value": True}).status_code == 200
    assert "u-admin" in svc.repo.get("tour_old", ACC)["bookers"]
    assert client.post("/calendar/c2/participate", params=W, json={"value": True}).status_code == 200
    assert "bookers" not in svc.repo.get("cal_c2", ACC)
    res = client.put("/club-tournaments/ct-golden/matches/m-old/lineup", params=W,
                     json={"entries": [{"rosterEntryId": "r-user", "calledUp": True}]})
    assert res.status_code == 200 and res.json()["id"] == "m-old"


def test_linking_or_unlinking_a_match_on_update_is_409_d8(legacy):
    client, svc, _ = legacy
    migrated(svc)
    base = {"id": "c2", "title": "Cuota", "start": 1764518400000, "end": 1764522000000, "description": None,
            "category": "money", "group": WS}
    for link in ("m-old", ""):
        res = client.put("/calendar", params=W, json={**base, "clubMatchId": link} if link else
                         {**base, "id": "cal-old", "clubMatchId": ""})
        assert res.status_code == 409 and res.json() == {
            "detail": "Vincular partidos ya no es necesario: un partido es un evento."}
    same = {**base, "id": "cal-old", "title": "vs Viejos 2", "category": "match", "clubMatchId": "m-old"}
    assert client.put("/calendar", params=W, json=same).status_code == 200
    stored = svc.repo.get("tour_old", ACC)
    assert stored["title"] == "vs Viejos 2" and stored["opponent"] == "vs Viejos 2"


def test_deleting_a_match_that_is_on_the_calendar_keeps_the_event(legacy):
    client, svc, _ = legacy
    migrated(svc)
    assert client.delete("/club-tournaments/ct-golden/matches/m-old", params=W).status_code == 200
    stored = svc.repo.get("tour_old", ACC)
    assert not {"club_match_id", "competition_id", "opponent", "lineup"} & stored.keys()
    assert sorted(i["id"] for i in client.get("/calendar", params=W).json()) == ["c2", "cal-old"]
    assert client.get("/club-tournaments/ct-golden/matches", params=W).json() == []


def test_moving_a_timed_match_keeps_its_time_of_day(legacy):
    client, svc, _ = legacy
    migrated(svc)
    res = client.put("/club-tournaments/ct-golden/matches/m-old", params=W, json={"date": "2025-12-05",
                                                                                  "rival": "Viejos"})
    assert res.json()["date"] == "2025-12-05" and res.json()["rival"] == "Viejos"
    stored = svc.repo.get("tour_old", ACC)
    assert stored["start_at"] == "2025-12-05T16:00:00+00:00" and stored["title"] == "vs Viejos"  # on the calendar


def test_old_routes_answer_503_while_frozen(legacy, monkeypatch):
    client, svc, _ = legacy
    migrated(svc)
    monkeypatch.setenv("EVENT_WRITES", "frozen")
    for method, path, body in (("POST", "/calendar/cal-old/participate", {"value": True}),
                               ("PUT", "/tours/tour_old", {"name": "x"}),
                               ("POST", "/club-tournaments/ct-golden/matches", {"date": "2025-12-01", "rival": "x"}),
                               ("DELETE", "/calendar/cal-old", None)):
        res = client.request(method, path, params=W, json=body)
        assert res.status_code == 503, path
        assert res.json()["detail"] == "Mantenimiento: los eventos no se pueden editar por unos minutos."
    assert client.get("/calendar", params=W).status_code == 200


def test_every_old_route_logs_its_template_and_the_account_only(legacy, caplog):
    client, svc, ctx = legacy
    migrated(svc)
    with caplog.at_level("INFO", logger="api.legacy_routes"):
        client.post("/calendar/cal-old/participate", params=W, json={"value": True})
    messages = [r.getMessage() for r in caplog.records if "deprecated route used" in r.getMessage()]
    assert messages == ["deprecated route used: POST /calendar/{calendar_event_id}/participate (account acc-golden)"]
    assert ADMIN["name"] not in messages[0]


def test_delete_tour_of_a_competition_match_is_409_and_keeps_it(legacy):
    client, svc, _ = legacy
    migrated(svc)
    res = client.delete("/tours/tour_old", params=W)
    assert res.status_code == 409 and "torneo" in res.json()["detail"]
    assert svc.repo.get("tour_old", ACC) is not None
    svc.repo.create({"id": "plain", "account_id": ACC, "workspace_id": WS, "type": "training", "title": "x",
                     "start_at": "2025-11-24T16:00:00+00:00", "has_details": True})
    assert client.delete("/tours/plain", params=W).status_code == 200 and svc.repo.get("plain", ACC) is None


class TargetWorkspaces:
    """Fakes for the move check: the account's workspaces and the caller's role in each."""

    def __init__(self, roles):
        self.roles = roles

    def get(self, workspace_id, account_id):
        return {"id": workspace_id} if workspace_id in self.roles else None

    def get_user_role_in_workspace(self, user_id, account_id, workspace_id):
        return self.roles.get(workspace_id)


def move(client, group):
    body = {"id": "c2", "title": "Cuota", "start": 1764518400000, "end": 1764522000000, "description": None,
            "category": "money", "group": group}
    return client.put("/calendar", params=W, json=body)


def target(client, roles):
    from api import legacy_routes
    fake = TargetWorkspaces(roles)
    client.app.dependency_overrides[legacy_routes.get_move_target_check] = lambda: (
        lambda t, a, u: legacy_routes.check_move_target(t, a, u, memberships=fake, workspaces=fake))


def test_put_calendar_with_another_group_moves_the_event_like_the_old_route(legacy):
    client, svc, _ = legacy
    migrated(svc)
    target(client, {WS: "admin", "ws-other": "coach"})
    assert move(client, "ws-other").status_code == 200
    assert svc.repo.get("cal_c2", ACC)["workspace_id"] == "ws-other"
    with pytest.raises(Exception):
        svc.update("cal_c2", ACC, {"workspace_id": "ws-third"})  # the /events path still refuses a move


@pytest.mark.parametrize("role", [None, "user", "team_owner"])
def test_moving_to_a_workspace_needs_an_editor_role_there(legacy, role):
    client, svc, _ = legacy
    migrated(svc)
    target(client, {WS: "admin", "ws-other": role})
    res = move(client, "ws-other")
    assert res.status_code == 403
    assert svc.repo.get("cal_c2", ACC)["workspace_id"] == WS


def test_moving_to_a_workspace_of_no_one_is_400(legacy):
    client, svc, _ = legacy
    migrated(svc)
    target(client, {WS: "admin"})
    assert move(client, "ws-nowhere").status_code == 400
    assert svc.repo.get("cal_c2", ACC)["workspace_id"] == WS


def test_a_competition_match_moved_to_another_workspace_keeps_working(legacy):
    client, svc, _ = legacy
    migrated(svc)
    target(client, {WS: "admin", "ws-other": "admin"})
    body = {"id": "cal-old", "title": "vs Viejos", "start": 1764000000000, "end": 1764007200000,
            "description": None, "category": "match", "group": "ws-other"}
    assert client.put("/calendar", params=W, json=body).status_code == 200
    moved = svc.repo.get("tour_old", ACC)
    assert moved["workspace_id"] == "ws-other" and moved["competition_id"] == "ct-golden"
    # Documented effect: it stays a match of its competition (listed and editable there) while the calendar shows
    # it in the new workspace.
    assert [m["id"] for m in client.get("/club-tournaments/ct-golden/matches", params=W).json()] == ["m-old"]
    assert client.put("/club-tournaments/ct-golden/matches/m-old/lineup", params=W,
                      json={"entries": [{"rosterEntryId": "r-user", "calledUp": True}]}).status_code == 200
    assert client.post("/calendar/cal-old/participate", params={"workspace_id": "ws-other"},
                       json={"value": True}).status_code == 200


def test_a_migrated_match_put_on_the_calendar_gets_details_bookers_and_counts(legacy):
    client, svc, ctx = legacy
    svc.repo.create({"id": "cm_m7", "account_id": ACC, "workspace_id": WS, "type": "match", "category": "match",
                     "title": "Rojos", "opponent": "Rojos", "start_at": "2025-11-24T05:00:00+00:00", "all_day": True,
                     "competition_id": "ct-golden", "club_match_id": "m7", "migration_digest": "d",
                     "has_details": False})
    assert client.get("/tours/cm_m7").status_code == 404  # no details record yet, as in the old model
    res = client.post("/calendar", params=W, json={"id": "x", "title": "vs Rojos", "category": "match",
                                                   "start": 1764000000000, "end": 1764007200000,
                                                   "description": None, "group": WS, "clubMatchId": "m7"})
    assert res.status_code == 200 and res.json()["tourId"] == "cm_m7"
    assert client.post("/calendar/cm_m7/participate", params=W, json={"value": True}).status_code == 200
    stored = svc.repo.get("cm_m7", ACC)
    assert stored["has_details"] is True and "u-admin" in stored["bookers"]
    from repositories.participation_repo_ddb import ParticipationRepo
    assert "cm_m7#u-admin" in {r["id"] for r in ParticipationRepo().list_by_event("cm_m7", ACC)}
    assert client.get("/tours/cm_m7").status_code == 200
    client.put("/tours/cm_m7", params=W, json={"scores": {"home": 1, "away": 0}})
    from services.user_service import UserService
    users = UserService(None, None, None, None, event_repo=svc.repo, membership_svc=None, get_account_svc=None)
    assert users.get_wins_draws_loses(ACC, WS)["wins"] == 1


def test_deleting_the_calendar_entry_keeps_the_details_in_tours(legacy):
    client, svc, _ = legacy
    created = client.post("/calendar", params=W, json={"id": "x", "title": "Entreno", "category": "training",
                                                       "start": 1764000000000, "end": 1764007200000,
                                                       "description": None, "group": WS}).json()
    client.post(f"/calendar/{created['id']}/participate", params=W, json={"value": True})
    assert client.delete(f"/calendar/{created['id']}", params=W).status_code == 200
    stored = svc.repo.get(created["id"], ACC)
    assert stored["has_details"] is True and "calendar_event_id" not in stored and "u-admin" in stored["bookers"]
    assert created["id"] in {t["id"] for t in client.get("/tours", params=W).json()}
    assert created["id"] not in {c["id"] for c in client.get("/calendar", params=W).json()}


def test_a_competition_match_created_after_r2_has_no_details_and_does_not_count(legacy):
    client, svc, _ = legacy
    match = client.post("/club-tournaments/ct-golden/matches", params=W,
                        json={"date": "2025-11-20", "rival": "Azules"}).json()
    stored = svc.repo.get(match["id"], ACC)
    assert stored["has_details"] is False
    assert match["id"] not in {t["id"] for t in client.get("/tours", params=W).json()}
    from services.user_service import UserService
    users = UserService(None, None, None, None, event_repo=svc.repo, membership_svc=None, get_account_svc=None)
    assert users.get_wins_draws_loses(ACC, WS)["draws"] == 0  # an unscored 0-0 would have been a draw


def test_post_tours_ignores_a_client_sent_id(legacy):
    client, svc, _ = legacy
    svc.repo.create({"id": "victim", "account_id": "acc-other", "workspace_id": "x", "title": "otra cuenta"})
    res = client.post("/tours", params=W, json={"id": "victim", "name": "Amistoso", "eventType": "match",
                                                "available": {"startDate": 1764000000000}})
    assert res.status_code == 200 and res.json()["id"] != "victim"
    assert svc.repo.get("victim", "acc-other")["title"] == "otra cuenta"


def test_putting_a_match_on_the_calendar_gives_it_the_old_details_defaults(legacy):
    client, svc, _ = legacy
    svc.repo.create({"id": "cm_m8", "account_id": ACC, "workspace_id": WS, "type": "match", "category": "match",
                     "title": "Azules", "opponent": "Azules", "start_at": "2025-11-20T05:00:00+00:00",
                     "all_day": True, "competition_id": "ct-golden", "club_match_id": "m8", "migration_digest": "d",
                     "has_details": False})
    res = client.post("/calendar", params=W, json={"id": "x", "title": "vs Azules", "category": "match",
                                                   "start": 1763650000000, "end": 1763657200000,
                                                   "description": None, "group": WS, "clubMatchId": "m8"})
    assert res.status_code == 200
    stored = svc.repo.get("cm_m8", ACC)
    assert stored["scores"] == {"home": 0, "away": 0} and stored["publish"] == "draft"
    assert stored["images"] == [] and stored["tags"] == [] and stored["staff"] == [] and stored["bookers"] == {}
    assert stored["services"] == ["match"]
    from services.user_service import UserService
    users = UserService(None, None, None, None, event_repo=svc.repo, membership_svc=None, get_account_svc=None)
    assert users.get_wins_draws_loses(ACC, WS)["draws"] == 1  # the old tour started at 0-0, as here


def test_a_match_with_details_survives_losing_its_calendar_entry_and_its_competition(legacy):
    client, svc, _ = legacy
    match = client.post("/club-tournaments/ct-golden/matches", params=W, json={"date": "2025-11-20",
                                                                               "rival": "Azules"}).json()
    client.post("/calendar", params=W, json={"id": "x", "title": "vs Azules", "category": "match",
                                             "start": 1763650000000, "end": 1763657200000, "description": None,
                                             "group": WS, "clubMatchId": match["id"]})
    client.post(f"/calendar/{match['id']}/participate", params=W, json={"value": True})
    client.put(f"/tours/{match['id']}", params=W, json={"scores": {"home": 3, "away": 1}})
    assert client.delete(f"/calendar/{match['id']}", params=W).status_code == 200
    assert client.delete(f"/club-tournaments/ct-golden/matches/{match['id']}", params=W).status_code == 200
    stored = svc.repo.get(match["id"], ACC)
    assert stored and stored["scores"] == {"home": 3, "away": 1} and "u-admin" in stored["bookers"]
    assert match["id"] in {t["id"] for t in client.get("/tours", params=W).json()}
    from repositories.participation_repo_ddb import ParticipationRepo
    assert f"{match['id']}#u-admin" in {r["id"] for r in ParticipationRepo().list_by_event(match["id"], ACC)}


def test_putting_a_match_on_the_calendar_uses_the_group_service_and_keeps_existing_details(legacy):
    client, svc, _ = legacy
    svc.repo.create({"id": "e-male", "account_id": ACC, "workspace_id": "male", "type": "match", "category": "match",
                     "title": "Rojos", "opponent": "Rojos", "start_at": "2025-11-20T05:00:00+00:00", "all_day": True,
                     "competition_id": "ct-golden", "club_match_id": "e-male", "has_details": False})
    res = client.post("/calendar", params={"workspace_id": "male"},
                      json={"id": "x", "title": "vs Rojos", "category": "match", "start": 1763650000000,
                            "end": 1763657200000, "description": None, "group": "male", "clubMatchId": "e-male"})
    assert res.status_code == 200
    assert svc.repo.get("e-male", ACC)["services"] == ["Vittoria Masculino", "match"]
    svc.repo.create({"id": "e-det", "account_id": ACC, "workspace_id": WS, "type": "match", "category": "match",
                     "title": "Azules", "start_at": "2025-11-20T05:00:00+00:00", "club_match_id": "m-det",
                     "competition_id": "ct-golden", "has_details": True, "scores": {"home": 2, "away": 1},
                     "services": ["Liga"], "publish": "published", "images": ["k/1.jpg"], "staff": ["u9"],
                     "bookers": {"u1": {"id": "u1", "goals": 1}}})
    res = client.post("/calendar", params=W, json={"id": "x", "title": "vs Azules", "category": "match",
                                                   "start": 1763650000000, "end": 1763657200000,
                                                   "description": None, "group": WS, "clubMatchId": "m-det"})
    assert res.status_code == 200
    stored = svc.repo.get("e-det", ACC)
    assert stored["scores"] == {"home": 2, "away": 1} and stored["services"] == ["Liga"]
    assert stored["publish"] == "published" and stored["images"] == ["k/1.jpg"] and stored["staff"] == ["u9"]
    assert stored["bookers"] == {"u1": {"id": "u1", "goals": 1}}


def test_a_friendly_is_a_match_on_the_old_routes_and_in_the_old_match_list(legacy):
    client, svc, _ = legacy
    svc.create({"workspace_id": WS, "title": "Amistoso vs Azules", "category": "friendly",
                "start_at": "2025-11-20T15:00:00+00:00"}, ACC, notify=False)
    tours = client.get("/tours", params={**W, "tour_type": "match"}).json()
    assert [t["eventType"] for t in tours] == ["match"]
    assert {c["category"] for c in client.get("/calendar", params=W).json()} == {"match"}


def test_old_routes_ignore_a_typed_title_for_a_training(legacy):
    client, svc, _ = legacy
    created = client.post("/calendar", params=W, json={"id": "x", "title": "Entreno", "category": "training",
                                                       "start": 1764172800000, "end": 1764178200000,
                                                       "description": None, "group": WS}).json()
    assert created["title"] == "Entrenamiento Miércoles 26 de Noviembre de 2025 - 11:00 AM"
    client.put(f"/tours/{created['id']}", params=W, json={"name": "Otro nombre"})
    assert svc.repo.get(created["id"], ACC)["title"] == created["title"]


def test_the_old_routes_never_undo_a_friendly(legacy):
    client, svc, _ = legacy
    friendly = svc.create({"workspace_id": WS, "title": "Amistoso vs Azules", "category": "friendly",
                           "start_at": "2025-11-20T15:00:00+00:00", "end_at": "2025-11-20T17:00:00+00:00"},
                          ACC, notify=False)
    item = next(c for c in client.get("/calendar", params=W).json() if c["id"] == friendly["id"])
    assert item["category"] == "match"
    put = {k: item[k] for k in ("id", "title", "category", "start", "end", "description", "group")}
    assert client.put("/calendar", params=W, json={**put, "title": "Amistoso 2"}).status_code == 200
    stored = svc.repo.get(friendly["id"], ACC)
    assert stored["category"] == "friendly" and stored["title"] == "Amistoso 2"
    tour = client.get(f"/tours/{friendly['id']}").json()
    assert client.put(f"/tours/{friendly['id']}", params=W, json={"eventType": tour["eventType"]}).status_code == 200
    assert svc.repo.get(friendly["id"], ACC)["category"] == "friendly"
    assert client.put("/calendar", params=W, json={**put, "category": "training"}).status_code == 200
    assert svc.repo.get(friendly["id"], ACC)["category"] == "training"


def test_a_match_stays_a_match_on_the_old_routes_and_no_category_stays_absent(legacy):
    client, svc, _ = legacy
    created = client.post("/calendar", params=W, json={"id": "x", "title": "vs Rojos", "category": "match",
                                                       "start": 1764000000000, "end": 1764007200000,
                                                       "description": None, "group": WS}).json()
    client.put("/calendar", params=W, json={"id": created["id"], "title": "vs Rojos 2", "category": "match",
                                            "start": 1764000000000, "end": 1764007200000, "description": None,
                                            "group": WS})
    assert svc.repo.get(created["id"], ACC)["category"] == "match"
    detail = client.post("/tours", params=W, json={"name": "Sin tipo", "available": {"startDate": 1764000000000}})
    assert detail.json()["eventType"] is None and detail.json()["services"] == []

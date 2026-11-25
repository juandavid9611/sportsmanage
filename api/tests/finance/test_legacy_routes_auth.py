"""Permission matrices of the three legacy routers through the REAL auth chain (only the JWT and the membership
store are faked), as the old routers had them: account members read, workspace admin/coach write, any workspace
member RSVPs, team_owner reads the match list only; an event of another workspace is 400 (calendar, details) or
404 (matches)."""
from unittest import mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from repositories.ddb_session import club_roster_table, club_tournament_table
from tests.test_events_api import FakeMemberships

ACC, WS = "acc1", "ws1"
START = "2025-11-24T16:00:00+00:00"
M = "/club-tournaments/ct1/matches"
W = {"workspace_id": WS}
CAL = {"id": "ev1", "title": "x", "start": 1764000000000, "end": 1764007200000, "description": None,
       "category": "match", "group": WS}

USER_PLUS, EDITORS, ALL_MATCH_READERS = {"user", "coach", "admin"}, {"coach", "admin"}, {"user", "coach", "admin",
                                                                                            "team_owner"}
ACCOUNT_READERS = {"user", "coach", "admin", "outsider"}  # PermissionChecker(['admin', 'user']): any account member
ROUTES = {  # name: (method, path, params, body, allowed roles)
    "calendar_list": ("GET", "/calendar", W, None, ACCOUNT_READERS),
    "calendar_create": ("POST", "/calendar", W, {**CAL, "id": "new"}, EDITORS),
    "calendar_update": ("PUT", "/calendar", W, CAL, EDITORS),
    "calendar_delete": ("DELETE", "/calendar/ev1", W, None, EDITORS),
    "calendar_participate": ("POST", "/calendar/ev1/participate", W, {"value": True}, USER_PLUS),
    "tours_list": ("GET", "/tours", W, None, ACCOUNT_READERS),
    "tours_create": ("POST", "/tours", W, {"name": "n", "available": {"startDate": 1764000000000}}, EDITORS),
    "tours_get": ("GET", "/tours/ev1", {}, None, ACCOUNT_READERS),
    "tours_update": ("PUT", "/tours/ev1", W, {"name": "y"}, EDITORS),
    "tours_delete": ("DELETE", "/tours/plain", W, None, EDITORS),
    "tours_presign": ("POST", "/tours/ev1/generate-presigned-urls", W,
                      [{"file_name": "a.jpg", "content_type": "image/jpeg"}], EDITORS),
    "tours_images": ("POST", "/tours/ev1/add_images", W, ["a.jpg"], EDITORS),
    "tours_booker": ("PATCH", "/tours/ev1/bookers/u-player", W, {"name": "goals", "value": "1"}, EDITORS),
    "matches_list": ("GET", M, W, None, ALL_MATCH_READERS),
    "matches_create": ("POST", M, W, {"date": "2025-12-01", "rival": "Azules"}, EDITORS),
    "matches_update": ("PUT", f"{M}/m1", W, {"date": "2025-12-01", "rival": "Azules"}, EDITORS),
    "matches_delete": ("DELETE", f"{M}/m1", W, None, EDITORS),
    "matches_lineup": ("PUT", f"{M}/m1/lineup", W, {"entries": [{"rosterEntryId": "r1", "calledUp": True}]},
                       EDITORS),
    "matches_stat": ("PATCH", f"{M}/m1/lineup/r1", W, {"name": "goals", "value": "1"}, EDITORS),
}


@pytest.fixture
def world(finance_db, monkeypatch):
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.delenv("EVENT_WRITES", raising=False)
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import legacy_routes
    from repositories.club_roster_repo_ddb import ClubRosterRepo
    from repositories.club_tournament_repo_ddb import ClubTournamentRepo
    from repositories.event_repo_ddb import EventRepo
    from repositories.s3_adapter import S3Adapter
    from services.event_service import EventService
    from services.event_writes import EventWrites

    club_tournament_table().put_item(Item={"id": "ct1", "account_id": ACC, "workspace_id": WS, "name": "Liga"})
    club_roster_table().put_item(Item={"id": "r1", "account_id": ACC, "workspace_id": WS, "tournament_id": "ct1",
                                       "user_id": "u-player"})
    repo = EventRepo()
    repo.create({"id": "ev1", "account_id": ACC, "workspace_id": WS, "type": "match", "category": "match",
                 "title": "vs Rojos", "start_at": START, "all_day": False, "participants": {},
                 "bookers": {"u-player": {"id": "u-player", "name": "Jugador", "goals": 0}},
                 "calendar_event_id": "ev1", "has_details": True})
    repo.create({"id": "plain", "account_id": ACC, "workspace_id": WS, "type": "training", "title": "e",
                 "start_at": START, "has_details": True})
    repo.create({"id": "m1", "account_id": ACC, "workspace_id": WS, "type": "match", "title": "Rojos",
                 "opponent": "Rojos", "start_at": START, "all_day": True, "competition_id": "ct1",
                 "club_match_id": "m1", "has_details": False,
                 "lineup": {"saved_at": START, "entries": [{"roster_entry_id": "r1", "called_up": True}]}})
    svc = EventService(repo, writes=EventWrites(), s3=S3Adapter(), competitions=ClubTournamentRepo(),
                       roster=ClubRosterRepo())

    class Accounts:
        def get(self, account_id):
            return {"id": account_id, "product": "club"}

    def client(memberships):
        app = FastAPI()
        for router in (legacy_routes.calendar_router, legacy_routes.tours_router, legacy_routes.matches_router):
            app.include_router(router)
        app.dependency_overrides[auth.auth] = lambda: mock.Mock(claims={"sub": "u1", "name": "Uno"})
        app.dependency_overrides[auth.get_current_user] = lambda: {"sub": "u1", "name": "Uno"}
        app.dependency_overrides[di.get_membership_service] = lambda: FakeMemberships(memberships)
        app.dependency_overrides[di.get_event_service] = lambda: svc
        app.dependency_overrides[di.get_account_service] = Accounts
        return TestClient(app)

    return client, repo


def member(role, workspace=WS):
    return {"account_id": ACC, "workspace_id": workspace, "role": role}


def snapshot(repo):
    return {i["id"]: i for i in repo.list_by_account(ACC)}


@pytest.mark.parametrize("name", sorted(ROUTES))
@pytest.mark.parametrize("role", ["outsider", "user", "coach", "admin", "team_owner"])
def test_permission_matrix(world, name, role):
    client, repo = world
    memberships = [member("coach", workspace="ws9")] if role == "outsider" else [member(role)]
    method, path, params, body, allowed = ROUTES[name]
    before = snapshot(repo)
    res = client(memberships).request(method, path, params=params, json=body)
    if role in allowed:
        assert res.status_code == 200, res.text
    else:
        assert res.status_code in (401, 403), res.text
        assert snapshot(repo) == before


@pytest.mark.parametrize("name", ["calendar_update", "calendar_delete", "calendar_participate", "tours_update",
                                  "tours_delete", "tours_presign", "tours_images", "tours_booker"])
def test_an_event_of_another_workspace_is_400(world, name):
    client, repo = world
    method, path, _, body, _ = ROUTES[name]
    before = snapshot(repo)
    res = client([member("admin"), member("admin", "ws2")]).request(method, path, params={"workspace_id": "ws2"},
                                                                    json=body)
    assert res.status_code == 400, res.text
    assert snapshot(repo) == before


@pytest.mark.parametrize("name", ["matches_update", "matches_delete", "matches_lineup", "matches_stat"])
def test_a_match_asked_through_another_workspace_is_404(world, name):
    client, repo = world
    method, path, _, body, _ = ROUTES[name]
    before = snapshot(repo)
    res = client([member("admin"), member("admin", "ws2")]).request(method, path, params={"workspace_id": "ws2"},
                                                                    json=body)
    assert res.status_code == 404, res.text
    assert snapshot(repo) == before


def test_the_real_move_check_refuses_a_target_where_the_caller_is_only_a_user(world, finance_db, monkeypatch):
    """No override of the move check: a real Workspace row, coach in the source workspace, user in the target."""
    import di
    client, repo = world
    finance_db.meta.client.create_table(
        TableName="test-Workspace", BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}])
    monkeypatch.setenv("WORKSPACE_TABLE_NAME", "test-Workspace")
    finance_db.Table("test-Workspace").put_item(Item={"id": "ws2", "account_id": ACC, "name": "Sub 2"})
    memberships = [member("coach"), member("user", "ws2")]
    c = client(memberships)  # the auth chain's membership store (overridden before di is patched below)
    # The move check builds its own membership service: same fake store, no override of the check itself.
    monkeypatch.setattr(di, "get_membership_service", lambda: FakeMemberships(memberships))
    before = snapshot(repo)
    res = c.put("/calendar", params=W, json={**CAL, "group": "ws2"})
    assert res.status_code == 403 and "ws2" in res.json()["detail"]
    assert snapshot(repo) == before
    memberships[1] = member("coach", "ws2")
    assert c.put("/calendar", params=W, json={**CAL, "group": "ws2"}).status_code == 200
    assert repo.get("ev1", ACC)["workspace_id"] == "ws2"
    assert c.put("/calendar", params={"workspace_id": "ws2"}, json={**CAL, "group": "ws-nowhere"}).status_code == 400

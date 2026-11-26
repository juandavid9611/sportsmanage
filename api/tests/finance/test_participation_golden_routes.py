"""The golden record replayed end to end through the OLD HTTP routes (plan participation-fold-in P1.4): an old web
bundle that signs up, patches attendance, saves a call-up, patches a call-up stat, deletes or detaches a match through
the routes it always used, then reads `GET /events/{id}` without `include`, sees exactly what the legacy code served
(tests/fixtures/participation_fold/legacy_views.json; the same documented differences as the service replay in
test_participation_golden_service.py). Errors stay errors (any non-200 answer). The roster cascades are not event
routes; the service replay covers them."""
from unittest import mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.fixtures.participation_fold.capture_legacy_views import ACC, _user, maps_of
from tests.finance.test_participation_golden_service import expected, seed_folded, svc  # noqa: F401
from tests.test_participation_compat import GOLDEN, ROSTER_BY_ID, normalize_legacy

WS = {"workspace_id": "ws1"}
ROUTE_OPS = ("rsvp", "attendance_patch", "lineup_save", "lineup_stat_patch", "delete", "remove_from_competition")


@pytest.fixture
def http(svc):  # noqa: F811
    with mock.patch("requests.get") as fake_get:
        fake_get.return_value.json.return_value = {"keys": []}
        import auth
        import di
        from api import events, events_compat
    who = {"sub": "admin", "name": "Admin"}
    app = FastAPI()
    app.include_router(events.router)
    app.include_router(events_compat.router)
    app.dependency_overrides.update({
        di.get_event_service: lambda: svc,
        auth.get_current_user: lambda: dict(who),
        auth.get_account_id: lambda: ACC,
        auth.get_account_role: lambda: "admin",
        auth.get_workspace_role: lambda: "admin",
    })
    return TestClient(app), who


def request(client, who, call):
    event, op = call.get("event"), call["op"]
    if op == "rsvp":
        who.update(_user(call["user"]))  # the caller signs up himself
        return client.post(f"/events/{event}/participate", params=WS, json={"value": call["value"]})
    if op == "attendance_patch":
        return client.patch(f"/events/{event}/bookers/{call['user']}", params=WS,
                            json={"name": call["name"], "value": call["value"]})
    if op == "lineup_save":
        return client.put(f"/events/{event}/lineup", params=WS, json={"entries": call["entries"]})
    if op == "lineup_stat_patch":
        return client.patch(f"/events/{event}/lineup/{call['roster_entry_id']}", params=WS,
                            json={"name": call["name"], "value": call["value"]})
    if op == "delete":
        return client.delete(f"/events/{event}", params=WS)
    return client.delete(f"/events/{event}/competition", params=WS)


def wire_maps(client, event_id):
    res = client.get(f"/events/{event_id}")
    if res.status_code == 404:
        return None
    assert res.status_code == 200, res.text
    return {k: v for k, v in maps_of(res.json()).items() if v is not None}


def list_maps(client):
    """The three maps of every event of the old list route (no `include`), by event id."""
    res = client.get("/events", params={**WS, "limit": 200})
    assert res.status_code == 200, res.text
    body = res.json()
    assert not body.get("next_cursor")
    for item in body["items"]:
        assert "participations" not in item and "participation_summary" not in item
    return {item["id"]: {k: v for k, v in maps_of(item).items() if v is not None} for item in body["items"]}


# The legacy router answered a service validation error (EventValidationError is a ValueError) with 400.
LEGACY_ERROR_STATUS = {"EventValidationError": 400}


@pytest.mark.parametrize("event_id", sorted(GOLDEN["views"]))
def test_the_old_wire_of_a_folded_event_is_the_legacy_view(http, event_id):
    client, _ = http
    seed_folded()
    assert wire_maps(client, event_id) == normalize_legacy(GOLDEN["views"][event_id], ROSTER_BY_ID)


def test_the_old_list_route_without_include_is_the_legacy_view_of_every_event(http):
    client, _ = http
    seed_folded()
    listed = list_maps(client)
    assert set(listed) == set(GOLDEN["views"])
    for event_id, legacy in GOLDEN["views"].items():
        assert listed[event_id] == normalize_legacy(legacy, ROSTER_BY_ID), event_id


@pytest.mark.parametrize("name", sorted(n for n, o in GOLDEN["operations"].items() if o["call"]["op"] in ROUTE_OPS))
def test_every_operation_through_the_old_routes_leaves_the_legacy_maps(http, name):
    client, who = http
    outcome = GOLDEN["operations"][name]
    seed_folded()
    res = request(client, who, outcome["call"])
    status = 200 if outcome["error"] is None else LEGACY_ERROR_STATUS[outcome["error"]]
    assert res.status_code == status, (res.status_code, res.text, outcome["error"])
    for event_id, legacy in outcome["after"].items():
        assert wire_maps(client, event_id) == expected(name, event_id, legacy), event_id
    listed = list_maps(client)
    for event_id, legacy in outcome["after"].items():
        if legacy is None:
            assert event_id not in listed
        else:
            assert listed[event_id] == expected(name, event_id, legacy), event_id
    if status != 200:
        return
    event_id = outcome["call"].get("event")
    if outcome["call"]["op"] == "attendance_patch":  # the old answer: {"bookers": <the event's map>}
        body = res.json()
        assert set(body) == {"bookers"}
        assert body["bookers"] == expected(name, event_id, outcome["after"][event_id])["bookers"]
    if outcome["call"]["op"] == "lineup_stat_patch":  # the old answer: the event view
        body = res.json()
        assert body["id"] == event_id
        assert {k: v for k, v in maps_of(body).items() if v is not None} == expected(
            name, event_id, outcome["after"][event_id])


def test_every_route_operation_of_the_record_is_replayed():
    ops = {o["call"]["op"] for o in GOLDEN["operations"].values()}
    assert set(ROUTE_OPS) <= ops and ops - set(ROUTE_OPS) == {"strip_roster_entry", "rename_guest"}

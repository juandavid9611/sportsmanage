"""Golden capture of the legacy per-person event views (plan participation-fold-in, P1.1).

Fixed stored `ClubEvent` items (with the legacy `participants`, `bookers` and `lineup` maps: RSVPs, attendance
entries incl. a withdrawn user who keeps recorded data, call-ups of users and of a guest) and a list of operations
(RSVP yes/no, attendance patch, lineup save, lineup stat patch, delete cascades, roster strip and guest rename).
`capture()` runs them on the CURRENT EventService (moto) and returns, for each stored event, the three maps the
`/events` view returns, and for each operation the maps of the touched events after it (or the error class).

The output is `legacy_views.json` next to this file. It can only be regenerated while the old map-writing code
exists (develop before P1.1); afterwards `capture()` refuses and the JSON is the frozen golden record the compat
rendering (core/participation_compat.py) is tested against.

Regenerate (old code only), from `api/`:
    .venv/bin/python -m tests.fixtures.participation_fold.capture_legacy_views
"""
import copy
import json
import os
import pathlib
from contextlib import contextmanager
from typing import Any

ACC = "acc1"
WS = "ws1"
T0 = "2026-10-01T15:00:00+00:00"
NOW = "2026-11-25T10:00:00+00:00"
FIXTURE = pathlib.Path(__file__).with_name("legacy_views.json")
MAPS = ("participants", "bookers", "lineup")

USERS = {"u1": "Ana", "u2": "Beto", "u3": "Caro", "u5": "Eva", "u6": "Fede", "u7": "Gabi"}
COMPETITION = {"id": "ct1", "account_id": ACC, "workspace_id": WS, "name": "Liga"}
ROSTER = [
    {"id": "r1", "account_id": ACC, "workspace_id": WS, "tournament_id": "ct1", "user_id": "u1"},
    {"id": "r2", "account_id": ACC, "workspace_id": WS, "tournament_id": "ct1", "guest_name": "Invitado"},
    {"id": "r3", "account_id": ACC, "workspace_id": WS, "tournament_id": "ct1", "user_id": "u3"},
    {"id": "r6", "account_id": ACC, "workspace_id": WS, "tournament_id": "ct1", "user_id": "u6"},
    {"id": "r7", "account_id": ACC, "workspace_id": WS, "tournament_id": "ct1", "user_id": "u7"},
]


def _attendance(user_id: str, **over: Any) -> dict[str, Any]:
    """The legacy attendance entry exactly as a sign-up created it, with `over` recorded on it."""
    entry = {"id": user_id, "name": USERS[user_id], "avatarUrl": None, "guests": 1, "approved": True, "late": False,
             "yellowCard": False, "redCard": False, "mvp": False, "goals": 0, "assists": 0}
    entry.update(over)
    return entry


def _event(event_id: str, **over: Any) -> dict[str, Any]:
    item = {"id": event_id, "account_id": ACC, "workspace_id": WS, "all_day": False, "scores": {"home": 0, "away": 0},
            "images": [], "services": [], "content": "", "tags": [], "publish": "draft", "staff": [],
            "created_at": T0, "updated_at": T0, "app_written_at": T0}
    item.update(over)
    return item


_MATCH = {"type": "match", "category": "match", "competition_id": "ct1", "opponent": "Rojos"}

STORED_EVENTS = [
    # A competition match on the calendar with details: RSVPs, attendance (u3 withdrew and keeps recorded data),
    # a lineup with users (u1 conflicting goals, u7 without attendance) and a guest.
    _event("m1", title="vs Rojos", start_at="2026-10-04T15:00:00+00:00", calendar_event_id="m1", club_match_id="m1",
           has_details=True, **_MATCH,
           participants={"u1": "Ana", "u2": "Beto", "u6": "Fede"},
           bookers={"u1": _attendance("u1", goals=2, assists=1), "u2": _attendance("u2"),
                    "u3": _attendance("u3", goals=1, late=True), "u6": _attendance("u6")},
           lineup={"saved_at": T0, "entries": [
               {"roster_entry_id": "r1", "called_up": True, "status": "titular", "minutes": 90, "goals": 3,
                "assists": 1},
               {"roster_entry_id": "r2", "called_up": True, "status": "suplente", "minutes": 30, "goals": 1,
                "mvp": True},
               {"roster_entry_id": "r6", "called_up": True, "status": "suplente", "minutes": 20},
               {"roster_entry_id": "r7", "called_up": True, "status": "titular", "minutes": 90, "assists": 1,
                "yellow_card": True},
           ]}),
    # A training with details.
    _event("t1", type="training", category="training", title="Entrenamiento", start_at="2026-10-02T23:00:00+00:00",
           calendar_event_id="t1", has_details=True, participants={"u1": "Ana"}, bookers={"u1": _attendance("u1")}),
    # A calendar-only event (no details): RSVPs only.
    _event("c1", type="other", category="other", title="Asado", start_at="2026-10-03T23:00:00+00:00",
           calendar_event_id="c1", has_details=False, participants={"u2": "Beto"}),
    # A competition match off the calendar without details, with a saved lineup only.
    _event("m2", title="vs Azules", start_at="2026-10-11T15:00:00+00:00", club_match_id="m2", has_details=False,
           **_MATCH, participants={}, bookers={},
           lineup={"saved_at": T0, "entries": [
               {"roster_entry_id": "r2", "called_up": True, "status": "titular", "minutes": 90, "goals": 3},
               {"roster_entry_id": "r1", "called_up": False, "status": "", "minutes": 0},
           ]}),
    # A competition match on the calendar with details and nobody yet.
    _event("m3", title="vs Verdes", start_at="2026-10-18T15:00:00+00:00", calendar_event_id="m3", club_match_id="m3",
           has_details=True, **_MATCH, participants={}, bookers={}),
]


def _user(user_id: str) -> dict[str, str]:
    return {"sub": user_id, "name": USERS[user_id]}


# name -> (call, events whose maps are captured after it). A call is a plain description, run by `run_operation`.
OPERATIONS: dict[str, tuple[dict[str, Any], list[str]]] = {
    "rsvp_yes_new_user": ({"op": "rsvp", "event": "m1", "user": "u5", "value": True}, ["m1"]),
    "rsvp_yes_again": ({"op": "rsvp", "event": "m1", "user": "u1", "value": True}, ["m1"]),
    "rsvp_no_untouched": ({"op": "rsvp", "event": "m1", "user": "u2", "value": False}, ["m1"]),
    "rsvp_no_with_recorded_data": ({"op": "rsvp", "event": "m1", "user": "u1", "value": False}, ["m1"]),
    "rsvp_no_called_up": ({"op": "rsvp", "event": "m1", "user": "u6", "value": False}, ["m1"]),
    "rsvp_yes_without_details": ({"op": "rsvp", "event": "c1", "user": "u5", "value": True}, ["c1"]),
    "rsvp_yes_after_a_kept_withdrawal": ({"op": "rsvp", "event": "m1", "user": "u3", "value": True}, ["m1"]),
    "rsvp_no_not_signed_up": ({"op": "rsvp", "event": "t1", "user": "u2", "value": False}, ["t1"]),
    "rsvp_yes_training": ({"op": "rsvp", "event": "t1", "user": "u2", "value": True}, ["t1"]),
    "attendance_patch_counter": ({"op": "attendance_patch", "event": "m1", "user": "u2", "name": "goals",
                                  "value": "3"}, ["m1"]),
    "attendance_patch_flag": ({"op": "attendance_patch", "event": "m1", "user": "u2", "name": "yellowCard",
                               "value": "true"}, ["m1"]),
    "attendance_patch_present": ({"op": "attendance_patch", "event": "m1", "user": "u2", "name": "approved",
                                  "value": "false"}, ["m1"]),
    "attendance_patch_without_record": ({"op": "attendance_patch", "event": "m1", "user": "u5", "name": "goals",
                                         "value": "1"}, ["m1"]),
    "attendance_patch_unknown_field": ({"op": "attendance_patch", "event": "m1", "user": "u2", "name": "name",
                                        "value": "x"}, ["m1"]),
    "lineup_save": ({"op": "lineup_save", "event": "m1", "entries": [
        {"roster_entry_id": "r1", "called_up": True, "status": "titular", "minutes": 80},
        {"roster_entry_id": "r2", "called_up": False, "status": "", "minutes": 0},
        {"roster_entry_id": "r3", "called_up": True, "status": "suplente", "minutes": 10},
    ]}, ["m1"]),
    "lineup_save_new_match": ({"op": "lineup_save", "event": "m3", "entries": [
        {"roster_entry_id": "r2", "called_up": True, "status": "titular", "minutes": 90},
        {"roster_entry_id": "r1", "called_up": True, "status": "suplente", "minutes": 45},
    ]}, ["m3"]),
    "lineup_save_empty": ({"op": "lineup_save", "event": "m2", "entries": []}, ["m2"]),
    "lineup_save_unknown_entry": ({"op": "lineup_save", "event": "m1", "entries": [
        {"roster_entry_id": "r9", "called_up": True, "status": "", "minutes": 0}]}, ["m1"]),
    "lineup_save_duplicate_entry": ({"op": "lineup_save", "event": "m1", "entries": [
        {"roster_entry_id": "r1", "called_up": True, "status": "", "minutes": 0},
        {"roster_entry_id": "r1", "called_up": False, "status": "", "minutes": 0}]}, ["m1"]),
    "lineup_save_not_a_competition_match": ({"op": "lineup_save", "event": "t1", "entries": []}, ["t1"]),
    "lineup_stat_patch_guest": ({"op": "lineup_stat_patch", "event": "m2", "roster_entry_id": "r2", "name": "goals",
                                 "value": "2"}, ["m2"]),
    "lineup_stat_patch_guest_flag": ({"op": "lineup_stat_patch", "event": "m1", "roster_entry_id": "r2",
                                      "name": "mvp", "value": "false"}, ["m1"]),
    # u3 holds an attendance record but is not called up: only the "called up" rule refuses it.
    "lineup_stat_patch_not_called_up": ({"op": "lineup_stat_patch", "event": "m1", "roster_entry_id": "r3",
                                         "name": "goals", "value": "1"}, ["m1"]),
    "lineup_stat_patch_neither_called_up_nor_recorded": ({"op": "lineup_stat_patch", "event": "m2",
                                                          "roster_entry_id": "r1", "name": "goals", "value": "1"},
                                                         ["m2"]),
    # u7 is called up without an attendance record: the stat is stored (on his row since the fold-in).
    "lineup_stat_patch_called_up_user_without_record": ({"op": "lineup_stat_patch", "event": "m1",
                                                         "roster_entry_id": "r7", "name": "goals", "value": "2"},
                                                        ["m1"]),
    "lineup_stat_patch_attendance_name": ({"op": "lineup_stat_patch", "event": "m1", "roster_entry_id": "r7",
                                           "name": "approved", "value": "true"}, ["m1"]),
    # D4 cases (the new server rule "Convocado follows attendance"; the old server did not do it).
    "rsvp_yes_rostered_user": ({"op": "rsvp", "event": "m3", "user": "u1", "value": True}, ["m3"]),
    "attendance_patch_rostered_user": ({"op": "attendance_patch", "event": "m1", "user": "u3", "name": "approved",
                                        "value": "false"}, ["m1"]),
    # One copy: u7's call-up stats start counting as his attendance stats when he signs up later.
    "rsvp_yes_called_up_with_call_up_stats": ({"op": "rsvp", "event": "m1", "user": "u7", "value": True},
                                              ["m1"]),
    "lineup_stat_patch_out_of_range": ({"op": "lineup_stat_patch", "event": "m2", "roster_entry_id": "r2",
                                        "name": "goals", "value": "100"}, ["m2"]),
    "delete_event": ({"op": "delete", "event": "m1"}, ["m1"]),
    "remove_from_competition_on_the_calendar": ({"op": "remove_from_competition", "event": "m1"}, ["m1"]),
    "remove_from_competition_bare_match": ({"op": "remove_from_competition", "event": "m2"}, ["m2"]),
    "strip_roster_entry_guest": ({"op": "strip_roster_entry", "competition": "ct1", "roster_entry_id": "r2"},
                                 ["m1", "m2", "m3"]),
    "strip_roster_entry_user": ({"op": "strip_roster_entry", "competition": "ct1", "roster_entry_id": "r1"},
                                ["m1", "m2"]),
    "rename_guest": ({"op": "rename_guest", "competition": "ct1", "roster_entry_id": "r2", "name": "Nuevo"},
                     ["m1", "m2"]),
}


def maps_of(view: dict[str, Any] | None) -> dict[str, Any] | None:
    """The three legacy maps of an event view (None when the event is gone; a missing map is None)."""
    if view is None:
        return None
    return {name: view.get(name) for name in MAPS}


def _plain(value: Any) -> Any:
    from core.events import _plain as plain
    return plain(value)


# ── tables ──

def _clear_tables() -> None:
    from repositories.ddb_session import (
        club_event_table, club_roster_table, club_tournament_table, participation_table,
    )
    for table in (club_event_table(), club_roster_table(), club_tournament_table(), participation_table()):
        for item in table.scan().get("Items", []):
            table.delete_item(Key={"id": item["id"]})


def seed(events: list[dict[str, Any]] | None = None) -> None:
    """Fresh tables with the stored state (the events as given, default the legacy ones)."""
    from repositories.ddb_session import club_event_table, club_roster_table, club_tournament_table
    _clear_tables()
    club_tournament_table().put_item(Item=COMPETITION)
    for entry in ROSTER:
        club_roster_table().put_item(Item=entry)
    for item in copy.deepcopy(STORED_EVENTS if events is None else events):
        club_event_table().put_item(Item=item)


def run_operation(svc, call: dict[str, Any]) -> None:
    """Run one operation of OPERATIONS on an EventService (the legacy method names)."""
    op = call["op"]
    if op == "rsvp":
        svc.participate(call["event"], ACC, _user(call["user"]), call["value"])
    elif op == "attendance_patch":
        svc.patch_booker(call["event"], ACC, call["user"], call["name"], call["value"])
    elif op == "lineup_save":
        svc.save_lineup(call["event"], ACC, copy.deepcopy(call["entries"]))
    elif op == "lineup_stat_patch":
        svc.patch_lineup_entry_stat(call["event"], ACC, call["roster_entry_id"], call["name"], call["value"])
    elif op == "delete":
        svc.delete(call["event"], ACC)
    elif op == "remove_from_competition":
        svc.remove_from_competition(call["event"], ACC)
    elif op == "strip_roster_entry":
        svc.strip_roster_entry(call["competition"], call["roster_entry_id"], ACC)
    elif op == "rename_guest":
        from repositories.club_roster_repo_ddb import ClubRosterRepo
        ClubRosterRepo().update(call["roster_entry_id"], ACC, {"guest_name": call["name"]})
        svc.resync_lineups_of_entry(call["competition"], call["roster_entry_id"], ACC)
    else:
        raise ValueError(f"unknown operation {op}")


def _legacy_service():
    import core.events as events
    if not hasattr(events, "apply_rsvp"):
        raise RuntimeError("the legacy map-writing code is gone: legacy_views.json is frozen, do not regenerate")
    from repositories.club_roster_repo_ddb import ClubRosterRepo
    from repositories.club_tournament_repo_ddb import ClubTournamentRepo
    from repositories.event_repo_ddb import EventRepo
    from repositories.s3_adapter import S3Adapter
    from services.event_service import EventService
    from services.event_writes import EventWrites
    return EventService(EventRepo(), writes=EventWrites(), s3=S3Adapter(), competitions=ClubTournamentRepo(),
                        roster=ClubRosterRepo(), clock=lambda: NOW)


def capture() -> dict[str, Any]:
    """Run the legacy code on the stored state (needs the moto tables of tests/finance/conftest.py)."""
    svc = _legacy_service()
    seed()
    views = {item["id"]: maps_of(_plain(svc.view(svc.repo.get(item["id"], ACC)))) for item in STORED_EVENTS}
    operations = {}
    for name, (call, touched) in OPERATIONS.items():
        seed()
        error = None
        try:
            run_operation(svc, call)
        except Exception as exc:  # noqa: BLE001 - the error class is part of the outcome
            error = type(exc).__name__
        after = {}
        for event_id in touched:
            item = svc.repo.get(event_id, ACC)
            after[event_id] = maps_of(_plain(svc.view(item))) if item else None
        operations[name] = {"call": call, "error": error, "after": after}
    return _plain({
        "account_id": ACC, "now": NOW, "users": USERS, "competition": COMPETITION, "roster": ROSTER,
        "events": STORED_EVENTS, "views": views, "operations": operations,
    })


@contextmanager
def _moto_tables():
    """The moto tables of the finance fixture, outside pytest (regeneration only)."""
    saved_env = dict(os.environ)
    for name in ("AWS_PROFILE", "AWS_SESSION_TOKEN", "AWS_ENDPOINT_URL"):
        os.environ.pop(name, None)
    os.environ.update({"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing",
                       "AWS_DEFAULT_REGION": "us-west-2", "AWS_REGION": "us-west-2",
                       "AWS_SHARED_CREDENTIALS_FILE": os.devnull, "AWS_CONFIG_FILE": os.devnull,
                       "BUCKET_NAME": "jmanage-test-bucket", "ENV": "dev"})
    import boto3
    from moto import mock_aws

    import repositories.ddb_session as session
    from tests.finance.conftest import TABLES, _create_table
    saved_resource = session.dynamodb
    try:
        with mock_aws():
            client = boto3.client("dynamodb", region_name="us-west-2")
            for construct, (env_var, indexes) in TABLES.items():
                _create_table(client, f"test-{construct}", indexes)
                os.environ[env_var] = f"test-{construct}"
            session.dynamodb = boto3.resource("dynamodb", region_name="us-west-2")
            yield
    finally:
        session.dynamodb = saved_resource
        os.environ.clear()
        os.environ.update(saved_env)


def write_fixture() -> None:
    with _moto_tables():
        data = capture()
    FIXTURE.write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def load_fixture() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


if __name__ == "__main__":
    write_fixture()
    print(f"wrote {FIXTURE}")

"""End to end on moto: stored events of the old layout are folded by the P0 fold (fold_model.build), the fold's rows
are stored, and the LIVE service operations then act on them (sign-up yes/no, attendance patch, call-up save, guest
stat patch, delete cascade). Asserts the stored rows after each operation (the old maps are never read)."""
import copy

import pytest

from core.events import RETIRED_ATTRIBUTES
from migrations.participation_fold import fold_model
from repositories.club_roster_repo_ddb import ClubRosterRepo
from repositories.club_tournament_repo_ddb import ClubTournamentRepo
from repositories.ddb_session import club_event_table, club_roster_table, club_tournament_table, participation_table
from repositories.event_repo_ddb import EventRepo
from repositories.participation_repo_ddb import ParticipationRepo
from repositories.s3_adapter import S3Adapter
from services.event_service import EventService
from services.event_writes import EventWrites
from services.participation_service import ParticipationService

ACC, WS, NOW = "acc1", "ws1", "2026-11-25T10:00:00+00:00"
ATTENDANCE_MAP = RETIRED_ATTRIBUTES[1]  # the stored name of the old attendance map
ROSTER = [{"id": "r1", "account_id": ACC, "workspace_id": WS, "tournament_id": "ct1", "user_id": "u1"},
          {"id": "r2", "account_id": ACC, "workspace_id": WS, "tournament_id": "ct1", "guest_name": "Invitado"}]


def _entry(uid, name, **fields):
    return {"id": uid, "name": name, "approved": True, "late": False, "yellowCard": False, "redCard": False,
            "mvp": False, "goals": 0, "assists": 0, "avatarUrl": None, "guests": 1, **fields}


def _event(event_id, **fields):
    return {"id": event_id, "account_id": ACC, "workspace_id": WS, "type": "training", "category": "training",
            "title": "Entreno", "has_details": True, "calendar_event_id": event_id,
            "start_at": "2026-10-02T23:00:00+00:00", "created_at": NOW, "updated_at": NOW, **fields}


STORED = [
    # A training: Ana signed up with a goal, Caro withdrew and keeps her recorded data (attendance, no sign-up).
    _event("t1", participants={"u1": "Ana"},
           **{ATTENDANCE_MAP: {"u1": _entry("u1", "Ana", goals=1), "u3": _entry("u3", "Caro", late=True)}}),
    # A competition match with a saved call-up: Ana (r1) starter, the guest (r2) sub with a stat on the call-up.
    _event("m1", type="match", category="match", title="vs Rojos", competition_id="ct1", club_match_id="m1",
           participants={"u1": "Ana"}, **{ATTENDANCE_MAP: {"u1": _entry("u1", "Ana")}},
           lineup={"saved_at": NOW, "entries": [
               {"roster_entry_id": "r1", "called_up": True, "status": "titular", "minutes": 90},
               {"roster_entry_id": "r2", "called_up": True, "status": "suplente", "minutes": 20, "goals": 1}]}),
]


@pytest.fixture
def svc(finance_db, monkeypatch):
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.delenv("EVENT_WRITES", raising=False)
    club_tournament_table().put_item(Item={"id": "ct1", "account_id": ACC, "workspace_id": WS, "name": "Liga"})
    for entry in ROSTER:
        club_roster_table().put_item(Item=entry)
    plan = fold_model.build(copy.deepcopy(STORED), {r["id"]: r for r in ROSTER}, [], {}, NOW)
    events = {e["id"]: dict(e) for e in STORED}
    for write in plan.event_writes:
        events[write["id"]].update(write["set"])
    for item in events.values():
        club_event_table().put_item(Item=item)
    for target in plan.targets.values():
        participation_table().put_item(Item={**target, "created_at": NOW, "updated_at": NOW})
    people = ParticipationService(ParticipationRepo(), roster=ClubRosterRepo(), writes=EventWrites(), clock=lambda: NOW)
    return EventService(EventRepo(), writes=EventWrites(), s3=S3Adapter(), competitions=ClubTournamentRepo(),
                        roster=ClubRosterRepo(), participations=people, clock=lambda: NOW)


def rows(event_id):
    return {r["id"]: r for r in participation_table().scan(ConsistentRead=True)["Items"] if r["event_id"] == event_id}


def test_the_fold_leaves_one_row_per_person(svc):
    assert set(rows("t1")) == {"t1#u1", "t1#u3"} and set(rows("m1")) == {"m1#u1", "m1#guest#r2"}
    assert rows("t1")["t1#u1"]["rsvp"] == "yes" and rows("t1")["t1#u3"]["rsvp"] == "no"
    assert rows("m1")["m1#u1"]["lineup_status"] == "starter" and rows("m1")["m1#guest#r2"]["goals"] == 1
    assert svc.repo.get("m1", ACC)["lineup_saved_at"] == NOW


def test_sign_up_yes_and_no_on_folded_rows(svc):
    svc.rsvp("t1", ACC, {"sub": "u2", "name": "Beto"}, True)
    assert rows("t1")["t1#u2"]["rsvp"] == "yes" and rows("t1")["t1#u2"]["attended"] is True
    svc.rsvp("t1", ACC, {"sub": "u1", "name": "Ana"}, False)  # Ana has a goal: she keeps her record
    ana = rows("t1")["t1#u1"]
    assert ana["rsvp"] == "no" and ana["goals"] == 1 and ana["attended"] is True
    svc.rsvp("t1", ACC, {"sub": "u2", "name": "Beto"}, False)  # nothing recorded: the row goes
    assert "t1#u2" not in rows("t1")


def test_attendance_patch_on_a_folded_match_follows_the_call_up(svc):
    svc.patch_participation("m1", ACC, "u1", {"attended": False})
    ana = rows("m1")["m1#u1"]
    assert ana["attended"] is False and ana["called_up"] is False and ana["lineup_status"] == "" and ana["minutes"] == 0
    svc.patch_participation("t1", ACC, "u3", {"goals": 2})
    assert rows("t1")["t1#u3"]["goals"] == 2 and rows("t1")["t1#u3"]["late"] is True


def test_call_up_save_and_guest_patch_on_folded_rows(svc):
    svc.patch_participation("m1", ACC, "guest#r2", {"assists": 1})
    assert rows("m1")["m1#guest#r2"]["assists"] == 1 and rows("m1")["m1#guest#r2"]["goals"] == 1
    svc.save_lineup("m1", ACC, [{"roster_entry_id": "r2", "called_up": True, "lineup_status": "starter",
                                 "minutes": 45}])
    stored = rows("m1")
    assert stored["m1#guest#r2"]["lineup_status"] == "starter" and stored["m1#guest#r2"]["goals"] == 1  # stats stay
    assert "called_up" not in stored["m1#u1"] and stored["m1#u1"]["rsvp"] == "yes"  # off the call-up, kept
    svc.save_lineup("m1", ACC, [])
    assert "m1#guest#r2" not in rows("m1")  # a guest with nothing left goes with its call-up


def test_delete_cascades_to_every_folded_row(svc):
    assert svc.delete("m1", ACC) is True
    assert rows("m1") == {} and set(rows("t1")) == {"t1#u1", "t1#u3"}

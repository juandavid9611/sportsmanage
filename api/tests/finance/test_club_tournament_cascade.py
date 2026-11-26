"""ClubTournamentService keeps the competition's match Events consistent (moto): deleting a competition, removing a
roster entry, renaming a guest. Ported from the old match-repo hooks (test_lineup_hooks, test_event_hooks); the
call-ups are the Participation rows of the matches (plan participation-fold-in P1.3)."""
import pytest

from api.schemas.club_tournaments import RosterEntryUpdate
from repositories.event_repo_ddb import EventRepo
from repositories.club_roster_repo_ddb import ClubRosterRepo
from repositories.club_tournament_repo_ddb import ClubTournamentRepo
from repositories.ddb_session import club_roster_table, club_tournament_table, participation_table
from repositories.participation_repo_ddb import ParticipationRepo
from repositories.s3_adapter import S3Adapter
from services.event_service import EventService
from services.club_tournament_service import ClubTournamentService
from services.event_writes import EventWrites, WritesFrozen
from services.participation_service import ParticipationService
from tests.finance.test_event_service import legacy_view

ACC, WS, NOW = "acc1", "ws1", "2026-11-24T10:00:00+00:00"
ENTRIES = [{"roster_entry_id": "r1", "called_up": True}, {"roster_entry_id": "r2", "called_up": True}]


@pytest.fixture
def world(finance_db, monkeypatch):
    monkeypatch.delenv("EVENT_WRITES", raising=False)
    club_tournament_table().put_item(Item={"id": "ct1", "account_id": ACC, "workspace_id": WS, "name": "Liga"})
    club_roster_table().put_item(Item={"id": "r1", "account_id": ACC, "workspace_id": WS, "tournament_id": "ct1",
                                       "user_id": "u1"})
    club_roster_table().put_item(Item={"id": "r2", "account_id": ACC, "workspace_id": WS, "tournament_id": "ct1",
                                       "guest_name": "Invitado"})
    parts = ParticipationRepo()
    people = ParticipationService(parts, roster=ClubRosterRepo(), writes=EventWrites(), clock=lambda: NOW)
    events = EventService(
        EventRepo(), writes=EventWrites(), s3=S3Adapter(), competitions=ClubTournamentRepo(),
        roster=ClubRosterRepo(), participations=people, clock=lambda: NOW)
    base = {"account_id": ACC, "workspace_id": WS, "type": "match", "category": "match", "title": "vs X",
            "start_at": "2025-11-24T16:00:00+00:00", "competition_id": "ct1", "opponent": "X"}
    events.repo.create({**base, "id": "on_cal", "club_match_id": "on_cal", "calendar_event_id": "on_cal"})
    events.repo.create({**base, "id": "only_match", "club_match_id": "only_match"})
    for event_id in ("on_cal", "only_match"):
        events.save_lineup(event_id, ACC, ENTRIES)
    events.patch_lineup_entry_stat("on_cal", ACC, "r2", "goals", "1")
    svc = ClubTournamentService(ClubTournamentRepo(), ClubRosterRepo(), events=events)
    return svc, events, parts


def call_ups():
    """`{row id: roster entry}` of the rows that hold a call-up (read from the table: strongly consistent)."""
    return {r["id"]: r["roster_entry_id"] for r in participation_table().scan(ConsistentRead=True)["Items"]
            if r.get("roster_entry_id")}


def test_the_call_ups_exist_to_start_with(world):
    assert call_ups() == {"on_cal#u1": "r1", "on_cal#guest#r2": "r2", "only_match#u1": "r1",
                          "only_match#guest#r2": "r2"}


def test_deleting_a_competition_keeps_calendar_events_and_deletes_the_other_matches(world):
    svc, events, parts = world
    assert svc.delete_tournament("ct1", WS, ACC) is True
    kept = events.repo.get("on_cal", ACC)
    assert kept and not {"competition_id", "club_match_id", "opponent", "lineup_saved_at"} & kept.keys()
    assert events.repo.get("only_match", ACC) is None
    assert participation_table().scan(ConsistentRead=True)["Items"] == []  # call-up only rows go with the call-up
    assert ClubRosterRepo().list_by_tournament("ct1", ACC) == []


def test_deleting_a_competition_while_frozen_deletes_nothing(world, monkeypatch):
    svc, events, _ = world
    monkeypatch.setenv("EVENT_WRITES", "frozen")
    with pytest.raises(WritesFrozen):
        svc.delete_tournament("ct1", WS, ACC)
    assert events.repo.get("only_match", ACC) and ClubTournamentRepo().get("ct1", ACC)


def test_removing_a_roster_entry_strips_it_from_every_call_up(world):
    svc, events, _ = world
    assert svc.remove_roster_entry("ct1", "r2", WS, ACC) is True
    assert call_ups() == {"on_cal#u1": "r1", "only_match#u1": "r1"}  # the guest rows (and their stats) are gone
    for event_id in ("on_cal", "only_match"):
        assert [e["roster_entry_id"] for e in legacy_view(events, events.repo.get(event_id, ACC))["lineup"]["entries"]] == [
            "r1"]


def test_removing_a_roster_entry_while_frozen_changes_nothing(world, monkeypatch):
    svc, _, _ = world
    monkeypatch.setenv("EVENT_WRITES", "frozen")
    with pytest.raises(WritesFrozen):
        svc.remove_roster_entry("ct1", "r1", WS, ACC)
    assert len(call_ups()) == 4 and ClubRosterRepo().get("r1", ACC)


def test_renaming_a_guest_renames_its_rows(world):
    svc, _, _ = world
    svc.update_roster_entry("ct1", "r2", WS, ACC, RosterEntryUpdate(guest_name="Nuevo"))
    names = {r["id"]: r.get("name") for r in participation_table().scan(ConsistentRead=True)["Items"]}
    assert names["on_cal#guest#r2"] == "Nuevo" and names["only_match#guest#r2"] == "Nuevo"


def test_a_cascade_that_loses_the_race_twice_is_409():
    from fastapi import HTTPException
    from api.club_tournaments import _run
    from services.participation_service import ParticipationConflict

    def lost():
        raise ParticipationConflict("x")

    with pytest.raises(HTTPException) as exc:
        _run(lost)
    assert exc.value.status_code == 409

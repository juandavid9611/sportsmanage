"""ClubTournamentService keeps the competition's match Events consistent (moto): deleting a competition, removing a
roster entry, renaming a guest. Ported from the old match-repo hooks (test_lineup_hooks, test_event_hooks)."""
import pytest

from api.schemas.club_tournaments import RosterEntryUpdate
from repositories.event_repo_ddb import EventRepo
from repositories.club_roster_repo_ddb import ClubRosterRepo
from repositories.club_tournament_repo_ddb import ClubTournamentRepo
from repositories.ddb_session import club_roster_table, club_tournament_table
from repositories.participation_repo_ddb import ParticipationRepo
from repositories.s3_adapter import S3Adapter
from services.event_service import EventService
from services.club_tournament_service import ClubTournamentService
from services.event_lineup_sync import EventLineupSync
from services.event_writes import EventWrites, WritesFrozen
from services.participation_sync import ParticipationSync

ACC, WS, NOW = "acc1", "ws1", "2026-11-24T10:00:00+00:00"
LINEUP = {"saved_at": NOW, "entries": [{"roster_entry_id": "r1", "called_up": True, "goals": 1},
                                       {"roster_entry_id": "r2", "called_up": True}]}


@pytest.fixture
def world(finance_db, monkeypatch):
    monkeypatch.delenv("EVENT_WRITES", raising=False)
    club_tournament_table().put_item(Item={"id": "ct1", "account_id": ACC, "workspace_id": WS, "name": "Liga"})
    club_roster_table().put_item(Item={"id": "r1", "account_id": ACC, "workspace_id": WS, "tournament_id": "ct1",
                                       "user_id": "u1"})
    club_roster_table().put_item(Item={"id": "r2", "account_id": ACC, "workspace_id": WS, "tournament_id": "ct1",
                                       "guest_name": "Invitado"})
    parts = ParticipationRepo()
    events = EventService(
        EventRepo(), writes=EventWrites(), s3=S3Adapter(), competitions=ClubTournamentRepo(),
        roster=ClubRosterRepo(),
        participation_sync=ParticipationSync(parts, clock=lambda: NOW, alert=lambda **k: None),
        lineup_sync=EventLineupSync(parts, ClubRosterRepo(), clock=lambda: NOW, alert=lambda **k: None),
        clock=lambda: NOW)
    base = {"account_id": ACC, "workspace_id": WS, "type": "match", "category": "match", "title": "vs X",
            "start_at": "2025-11-24T16:00:00+00:00", "competition_id": "ct1", "opponent": "X", "lineup": LINEUP}
    events.repo.create({**base, "id": "on_cal", "club_match_id": "on_cal", "calendar_event_id": "on_cal"})
    events.repo.create({**base, "id": "only_match", "club_match_id": "only_match"})
    events.resync_lineups_of_entry("ct1", "r1", ACC)  # mirror the seeded lineups
    svc = ClubTournamentService(ClubTournamentRepo(), ClubRosterRepo(), events=events)
    return svc, events, parts


def stored_rows():
    """Every stored row, the old mirror's call-up rows included (the repo's reads hide those)."""
    from repositories.ddb_session import participation_table
    return participation_table().scan()["Items"]


def lineup_rows(parts):
    return sorted(r["id"] for r in stored_rows() if r.get("source") == "lineup")


def test_the_lineup_rows_exist_to_start_with(world):
    _, _, parts = world
    assert lineup_rows(parts) == ["lineup#on_cal#r1", "lineup#on_cal#r2", "lineup#only_match#r1",
                                  "lineup#only_match#r2"]


def test_deleting_a_competition_keeps_calendar_events_and_deletes_the_other_matches(world):
    svc, events, parts = world
    assert svc.delete_tournament("ct1", WS, ACC) is True
    kept = events.repo.get("on_cal", ACC)
    assert kept and not {"competition_id", "club_match_id", "opponent", "lineup"} & kept.keys()
    assert events.repo.get("only_match", ACC) is None
    assert lineup_rows(parts) == []
    assert ClubRosterRepo().list_by_tournament("ct1", ACC) == []


def test_deleting_a_competition_while_frozen_deletes_nothing(world, monkeypatch):
    svc, events, _ = world
    monkeypatch.setenv("EVENT_WRITES", "frozen")
    with pytest.raises(WritesFrozen):
        svc.delete_tournament("ct1", WS, ACC)
    assert events.repo.get("only_match", ACC) and ClubTournamentRepo().get("ct1", ACC)


def test_removing_a_roster_entry_strips_it_from_every_lineup_and_its_rows(world):
    svc, events, parts = world
    assert svc.remove_roster_entry("ct1", "r1", WS, ACC) is True
    for event_id in ("on_cal", "only_match"):
        assert [e["roster_entry_id"] for e in events.repo.get(event_id, ACC)["lineup"]["entries"]] == ["r2"]
    assert lineup_rows(parts) == ["lineup#on_cal#r2", "lineup#only_match#r2"]


def test_renaming_a_guest_resyncs_its_lineup_rows(world):
    svc, _, parts = world
    svc.update_roster_entry("ct1", "r2", WS, ACC, RosterEntryUpdate(guest_name="Nuevo"))
    names = {r["id"]: r.get("name") for r in stored_rows() if r.get("source") == "lineup"}
    assert names["lineup#on_cal#r2"] == "Nuevo" and names["lineup#only_match#r2"] == "Nuevo"

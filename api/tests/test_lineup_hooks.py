"""Lineup writes call the lineup mirror; the Event mirror forwards every match it rebuilt."""
from unittest.mock import MagicMock

from api.schemas.club_tournaments import LineupEntryStatPatch, LineupIn, RosterEntryUpdate
from services.club_tournament_service import ClubTournamentService
from services.event_sync import EventSync
from tests.test_event_sync import FakeSources, RecordingRepo, cal, match, tour


class RecordingLineups:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def sync_matches(self, account_id, match_ids):
        self.calls.append((account_id, sorted(m for m in match_ids if m)))
        if self.fail:
            raise RuntimeError("lineup mirror exploded")


def service(lineups):
    the_match = {"id": "m1", "account_id": "a1", "workspace_id": "w1", "tournament_id": "t1",
                 "lineup": {"saved_at": "x", "entries": [{"roster_entry_id": "r1", "called_up": True}]}}
    match_repo, roster_repo, tournaments = MagicMock(), MagicMock(), MagicMock()
    tournaments.get.return_value = {"id": "t1", "account_id": "a1", "workspace_id": "w1"}
    match_repo.get.return_value = the_match
    match_repo.list_by_tournament.return_value = [the_match]
    match_repo.set_lineup_entry_field.return_value = True
    roster_repo.list_by_tournament.return_value = [{"id": "r1"}]
    roster_repo.get.return_value = {"id": "r1", "tournament_id": "t1", "workspace_id": "w1", "guest_name": "G"}
    return ClubTournamentService(tournaments, roster_repo, match_repo, MagicMock(), lineup_sync=lineups)


def test_lineup_writes_reach_the_lineup_mirror():
    lineups = RecordingLineups()
    svc = service(lineups)
    svc.save_lineup("t1", "m1", "w1", "a1", LineupIn(entries=[{"rosterEntryId": "r1", "calledUp": True}]))
    svc.patch_lineup_entry_stat("t1", "m1", "r1", "w1", "a1", LineupEntryStatPatch(name="goals", value="1"))
    svc.update_roster_entry("t1", "r1", "w1", "a1", RosterEntryUpdate(guest_name="Nuevo"))
    svc.remove_roster_entry("t1", "r1", "w1", "a1")
    assert lineups.calls == [("a1", ["m1"])] * 4


def test_a_failing_lineup_mirror_never_blocks_the_lineup_write():
    svc = service(RecordingLineups(fail=True))
    out = svc.save_lineup("t1", "m1", "w1", "a1", LineupIn(entries=[{"rosterEntryId": "r1", "calledUp": True}]))
    assert out["id"] == "m1"


def test_event_sync_forwards_touched_and_resolved_matches_to_the_lineup_mirror():
    lineups = RecordingLineups()
    sources = FakeSources([cal(club_match_id="m1")], [tour()], [match(calendar_event_id="c1")])
    EventSync(RecordingRepo(), sources, alert=lambda **kw: None, clock=lambda: "now",
              lineup_sync=lineups).refresh("acc1", calendar_ids=["c1"], match_ids=["m9"])
    assert lineups.calls == [("acc1", ["m1", "m9"])]


def test_already_stripped_matches_are_still_resynced_when_a_later_update_fails():
    lineups = RecordingLineups()
    svc = service(lineups)
    first = {"id": "m1", "lineup": {"entries": [{"roster_entry_id": "r1"}]}}
    second = {"id": "m2", "lineup": {"entries": [{"roster_entry_id": "r1"}]}}
    svc.match_repo.list_by_tournament.return_value = [first, second]
    svc.match_repo.update.side_effect = [None, RuntimeError("ddb down")]
    try:
        svc.remove_roster_entry("t1", "r1", "w1", "a1")
    except RuntimeError:
        pass
    assert lineups.calls == [("a1", ["m1"])]


def test_the_lineup_hook_still_runs_when_an_event_write_fails():
    lineups = RecordingLineups()
    sources = FakeSources([cal(club_match_id="m1")], [tour()], [match(calendar_event_id="c1")])
    alerts = []
    EventSync(RecordingRepo(fail=True), sources, alert=lambda **kw: alerts.append(kw), clock=lambda: "now",
              lineup_sync=lineups).refresh("acc1", calendar_ids=["c1"])
    assert lineups.calls == [("acc1", ["m1"])] and len(alerts) == 1

"""The new per-person code serves the old web bundle exactly what the legacy code served (plan participation-fold-in,
P1.1/P1.3): for each stored event of the golden record (tests/fixtures/participation_fold/legacy_views.json,
captured from the code before the fold-in), folded into rows by the P0 fold, the EventService view equals the
legacy view; and every operation of the record (sign-up yes/no, attendance patch, call-up save, lineup stat
patch, delete cascades, roster strip, guest rename) run on the NEW code leaves the same maps as it left on the old
code (errors stay errors). Only the documented differences are applied (tests/test_participation_compat.py
normalize_legacy: defaults for missing keys, entry order, one copy of a user's stats)."""
import pytest

from repositories.club_roster_repo_ddb import ClubRosterRepo
from repositories.club_tournament_repo_ddb import ClubTournamentRepo
from repositories.ddb_session import club_event_table, participation_table
from repositories.event_repo_ddb import EventRepo
from repositories.participation_repo_ddb import ParticipationRepo
from repositories.s3_adapter import S3Adapter
from services.event_service import EventService
from services.event_writes import EventWrites
from services.participation_service import ParticipationService
from tests.fixtures.participation_fold.capture_legacy_views import ACC, NOW, maps_of, run_operation, seed
from tests.test_participation_compat import GOLDEN, ROSTER_BY_ID, folded, normalize_legacy


@pytest.fixture
def svc(finance_db, monkeypatch):
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.delenv("EVENT_WRITES", raising=False)
    people = ParticipationService(ParticipationRepo(), roster=ClubRosterRepo(), writes=EventWrites(),
                                  clock=lambda: NOW)
    return EventService(EventRepo(), writes=EventWrites(), s3=S3Adapter(), competitions=ClubTournamentRepo(),
                        roster=ClubRosterRepo(), participations=people, clock=lambda: NOW)


def seed_folded() -> None:
    """The stored state of the golden record after the fold: events with `lineup_saved_at`, one row per person."""
    events, rows = folded(GOLDEN["events"], GOLDEN["roster"])
    seed(list(events.values()))
    for event_rows in rows.values():
        for row in event_rows:
            participation_table().put_item(Item={**row, "created_at": GOLDEN["now"], "updated_at": GOLDEN["now"]})


def view_maps(svc, event_id):
    """The old maps of the event's view (None when the event is gone; no `lineup` key before a call-up save)."""
    item = svc.repo.get(event_id, ACC)
    if not item:
        return None
    return {k: v for k, v in maps_of(svc.view(item)).items() if v is not None}


@pytest.mark.parametrize("event_id", sorted(GOLDEN["views"]))
def test_the_view_of_a_folded_event_is_the_legacy_view(svc, event_id):
    seed_folded()
    assert view_maps(svc, event_id) == normalize_legacy(GOLDEN["views"][event_id], ROSTER_BY_ID)


@pytest.mark.parametrize("name", sorted(GOLDEN["operations"]))
def test_every_operation_leaves_the_legacy_maps(svc, name):
    outcome = GOLDEN["operations"][name]
    seed_folded()
    error = None
    try:
        run_operation(svc, outcome["call"])
    except Exception as exc:  # noqa: BLE001 - compared with the legacy outcome
        error = type(exc).__name__
    assert (error is None) == (outcome["error"] is None), (error, outcome["error"])
    for event_id, legacy in outcome["after"].items():
        assert view_maps(svc, event_id) == normalize_legacy(legacy, ROSTER_BY_ID), event_id


def test_a_deleted_event_leaves_no_row(svc):
    seed_folded()
    svc.delete("m1", ACC)
    assert [r for r in participation_table().scan(ConsistentRead=True)["Items"] if r["event_id"] == "m1"] == []
    assert "m1" not in {e["id"] for e in club_event_table().scan()["Items"]}

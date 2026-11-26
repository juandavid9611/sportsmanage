"""EventRepo on the moto ClubEvent table: tenant isolation on every read and conditional write, legacy id
resolution (D4), windows and cursors, atomic map and lineup writes, absent values never stored as None."""
import pytest

from core.events import RETIRED_ATTRIBUTES
from repositories.event_repo_ddb import EventRepo, InvalidStartKey

NOW = "2026-11-24T10:00:00+00:00"
LATER = "2026-11-24T11:00:00+00:00"
ATTENDANCE_MAP = RETIRED_ATTRIBUTES[1]  # the stored name of the old attendance map (frozen on folded items until C)


def event(event_id="e1", account_id="acc1", workspace_id="ws1", start="2026-12-01T15:00:00+00:00", **extra):
    item = {"id": event_id, "account_id": account_id, "workspace_id": workspace_id, "type": "match",
            "category": "match", "title": "vs Rojos", "all_day": False, "participants": {}, ATTENDANCE_MAP: {},
            "created_at": NOW, "updated_at": NOW}
    if start:
        item["start_at"] = start
    item.update(extra)
    return item


@pytest.fixture
def repo(finance_db):
    return EventRepo()


@pytest.fixture
def table(finance_db):
    return finance_db.Table("test-ClubEvent")


# ── get / create / delete ──

def test_create_is_create_only_and_get_is_tenant_checked(repo):
    assert repo.create(event(title="A")) is True
    assert repo.create(event(title="B")) is False
    assert repo.get("e1", "acc1")["title"] == "A"
    assert repo.get("e1", "acc2") is None
    assert repo.get("nope", "acc1") is None


def test_create_refuses_none_values_and_empty_index_keys(repo):
    for bad in ({"color": None}, {"competition_id": ""}, {"workspace_id": ""}):
        with pytest.raises(ValueError):
            repo.create(event(**bad))
    with pytest.raises(ValueError):
        repo.create({"id": "e9", "title": "no tenant"})


def test_delete_is_tenant_scoped(repo):
    repo.create(event())
    assert repo.delete("e1", "acc2") is False
    assert repo.get("e1", "acc1") is not None
    assert repo.delete("e1", "acc1") is True
    assert repo.delete("e1", "acc1") is False
    assert repo.get("e1", "acc1") is None


# ── resolve (D4) ──

def test_resolve_tries_the_event_id_then_the_calendar_id_then_the_match_id(repo):
    repo.create(event("t1", calendar_event_id="c1", club_match_id="m1"))
    repo.create(event("cm_m2", club_match_id="m2"))
    repo.create(event("e3", club_match_id="e3"))
    assert repo.resolve("t1", "acc1")["id"] == "t1"
    assert repo.resolve("c1", "acc1")["id"] == "t1"
    assert repo.resolve("m1", "acc1")["id"] == "t1"
    assert repo.resolve("m2", "acc1")["id"] == "cm_m2"
    assert repo.resolve("e3", "acc1")["id"] == "e3"
    assert repo.resolve("nope", "acc1") is None


def test_resolve_never_crosses_accounts(repo):
    repo.create(event("t1", account_id="acc2", calendar_event_id="c1", club_match_id="m1"))
    for any_id in ("t1", "c1", "m1"):
        assert repo.resolve(any_id, "acc1") is None
    assert repo.resolve("c1", "acc2")["id"] == "t1"


# ── lists ──

def test_list_by_account_follows_every_page_and_skips_other_accounts(repo, monkeypatch):
    for i in range(5):
        repo.create(event(f"e{i}"))
    repo.create(event("x", account_id="acc2"))
    no_start = event("e9", start=None)
    repo.create(no_start)
    assert sorted(e["id"] for e in repo.list_by_account("acc1", page_size=2)) == ["e0", "e1", "e2", "e3", "e4", "e9"]


def test_list_by_workspace_window_is_bounded_ordered_paginated_and_tenant_scoped(repo):
    for i, day in enumerate(("01", "02", "03", "04")):
        repo.create(event(f"t{i}", start=f"2026-12-{day}T15:00:00+00:00"))
    repo.create(event("foreign", account_id="acc2", start="2026-12-02T16:00:00+00:00"))
    repo.create(event("other_ws", workspace_id="ws2", start="2026-12-02T17:00:00+00:00"))
    since, until = "2026-12-02T00:00:00+00:00", "2026-12-31T00:00:00+00:00"
    seen, key = [], None
    for _ in range(10):
        items, key = repo.list_by_workspace("ws1", "acc1", since, until, limit=1, start_key=key)
        seen += [i["id"] for i in items]
        if not key:
            break
    assert seen == ["t1", "t2", "t3"]


def test_list_by_workspace_without_since_pages_the_whole_history(repo):
    repo.create(event("old", start="2020-01-01T15:00:00+00:00"))
    repo.create(event("new", start="2027-01-01T15:00:00+00:00"))
    items, key = repo.list_by_workspace("ws1", "acc1", None, None, limit=10)
    assert [i["id"] for i in items] == ["old", "new"] and key is None
    items, _ = repo.list_by_workspace("ws1", "acc1", None, "2026-01-01T00:00:00+00:00", limit=10)
    assert [i["id"] for i in items] == ["old"]
    items, _ = repo.list_by_workspace("ws1", "acc1", "2026-01-01T00:00:00+00:00", None, limit=10)
    assert [i["id"] for i in items] == ["new"]


def test_list_by_workspace_filters_the_type(repo):
    repo.create(event("m1"))
    repo.create(event("t1", type="training", category="training"))
    items, _ = repo.list_by_workspace("ws1", "acc1", None, None, limit=10, type="training")
    assert [i["id"] for i in items] == ["t1"]


def test_a_start_key_is_refused_unless_it_is_our_key_for_this_workspace_and_window(repo):
    repo.create(event("t1"))
    since, until = "2026-11-01T00:00:00+00:00", "2026-12-31T00:00:00+00:00"
    good = {"id": "t1", "workspace_id": "ws1", "start_at": "2026-12-01T15:00:00+00:00"}
    repo.list_by_workspace("ws1", "acc1", since, until, limit=1, start_key=good)
    for bad in ({**good, "workspace_id": "ws2"}, {**good, "start_at": "2027-06-01T00:00:00+00:00"},
                {**good, "account_id": "acc2"}, {"id": "t1"}, {**good, "id": ""}, "t1"):
        with pytest.raises(InvalidStartKey):
            repo.list_by_workspace("ws1", "acc1", since, until, limit=1, start_key=bad)


def test_list_all_of_workspace_includes_events_without_a_start_and_filters_type(repo):
    repo.create(event("m1"))
    repo.create(event("t1", type="training", category="training", start=None))
    repo.create(event("other_ws", workspace_id="ws2"))
    repo.create(event("foreign", account_id="acc2"))
    assert sorted(e["id"] for e in repo.list_all_of_workspace("ws1", "acc1")) == ["m1", "t1"]
    assert [e["id"] for e in repo.list_all_of_workspace("ws1", "acc1", type="training")] == ["t1"]


def test_list_by_competition_is_newest_first_and_tenant_scoped(repo):
    repo.create(event("a", competition_id="ct1", start="2026-12-01T15:00:00+00:00"))
    repo.create(event("b", competition_id="ct1", start="2026-12-08T15:00:00+00:00"))
    repo.create(event("c", competition_id="ct2"))
    repo.create(event("x", account_id="acc2", competition_id="ct1"))
    assert [e["id"] for e in repo.list_by_competition("ct1", "acc1")] == ["b", "a"]


# ── update ──

def test_update_sets_removes_and_marks_the_app_write(repo):
    repo.create(event(competition_id="ct1", opponent="Rojos", migration_digest="d"))
    after = repo.update("e1", "acc1", {"title": "Final", "competition_id": None, "opponent": None}, now=LATER)
    assert after["title"] == "Final" and "competition_id" not in after and "opponent" not in after
    assert after["updated_at"] == LATER and after["app_written_at"] == LATER
    assert after["migration_digest"] == "d" and after["created_at"] == NOW
    assert repo.get("e1", "acc1") == after


def test_update_of_a_missing_or_foreign_event_writes_nothing(repo, table):
    repo.create(event(account_id="acc2"))
    assert repo.update("e1", "acc1", {"title": "hijack"}, now=LATER) is None
    assert repo.update("nope", "acc1", {"title": "x"}, now=LATER) is None
    assert table.get_item(Key={"id": "e1"})["Item"]["title"] == "vs Rojos"
    assert "Item" not in table.get_item(Key={"id": "nope"})


def test_update_refuses_the_key_the_tenant_and_empty_index_keys(repo):
    repo.create(event())
    for bad in ({"id": "e2"}, {"account_id": "acc2"}, {"workspace_id": ""}, {"start_at": ""}):
        with pytest.raises(ValueError):
            repo.update("e1", "acc1", bad, now=LATER)


def test_the_repo_has_no_writer_of_the_retired_per_person_maps(repo):
    # Sign-ups, attendance and call-ups are Participation rows (plan participation-fold-in): the event item's
    # frozen maps are never written.
    assert not hasattr(repo, "set_map_entry") and not hasattr(repo, "set_lineup_entry_field")


def test_list_for_public_overview_projects_and_bounds(repo):
    for i in range(4):
        repo.create(event(f"m{i}", scores={"home": 1, "away": 0}, **{ATTENDANCE_MAP: {"u1": {"approved": True}}},
                          has_details=True))
    repo.create(event("o1", type="other", category="money"))
    repo.create(event("x", account_id="acc2"))
    items = repo.list_for_public_overview("acc1", 3)
    assert len(items) == 3
    # The overview counts only events with details (core.events.has_details): the marker must be projected. The
    # per-person facts are Participation rows, never read from the item.
    assert set(items[0]) == {"id", "type", "title", "start_at", "scores", "has_details"}
    assert {i["type"] for i in repo.list_for_public_overview("acc1")} == {"match"}


def test_the_public_overview_counts_the_stored_events_with_details(repo):
    from core.participation import Op
    from repositories.participation_repo_ddb import ParticipationRepo
    from services.participation_service import ParticipationService
    from services.public_club_service import PublicClubService
    from tests.services.test_public_club_service import (
        FakeAccountRepo, FakeMembershipRepo, FakeS3, FakeTournamentRepo, FakeWorkspaceRepo, account,
    )
    repo.create(event("m1", account_id="vittoriacd", start="2026-01-10T15:00:00+00:00",
                      scores={"home": 2, "away": 1}, has_details=True))
    repo.create(event("m2", account_id="vittoriacd", start="2026-01-11T15:00:00+00:00",
                      scores={"home": 5, "away": 0}))  # a competition match without details: never counted
    rows = ParticipationRepo()
    for person, attended in (("u1", True), ("u2", False)):
        rows.apply(f"m1#{person}", "vittoriacd", Op(set={"account_id": "vittoriacd", "event_id": "m1",
                                                          "user_id": person, "attended": attended,
                                                          "updated_at": NOW}))
    svc = PublicClubService(
        account_repo=FakeAccountRepo({"vittoriacd": account()}), membership_repo=FakeMembershipRepo([]),
        workspace_repo=FakeWorkspaceRepo(1), event_repo=repo, tournament_repo=FakeTournamentRepo([]), s3=FakeS3(),
        clock=lambda: 1_800_000_000.0, participations=ParticipationService(rows, roster=None, writes=None))
    stats = svc.get_overview("vittoriacd")["stats"]
    assert (stats["matchesPlayed"], stats["wins"], stats["goalsFor"]) == (1, 1, 2)
    assert stats["averageAttendancePct"] == 50.0


def test_list_by_account_window_is_bounded_and_tenant_scoped(repo):
    repo.create(event("a", start="2026-11-01T15:00:00+00:00"))
    repo.create(event("b", start="2026-11-20T15:00:00+00:00"))
    repo.create(event("c", start=None))
    repo.create(event("x", account_id="acc2", start="2026-11-20T15:00:00+00:00"))
    got = repo.list_by_account_window("acc1", "2026-11-10T00:00:00+00:00", "2026-11-30T00:00:00+00:00")
    assert [e["id"] for e in got] == ["b"]

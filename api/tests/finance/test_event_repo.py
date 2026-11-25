import pytest

from core.events import Sources, build_event
from repositories.ddb_session import calendar_table, tour_table
from repositories.event_repo_ddb import EventRepo, EventSources

NOW = "2026-11-24T10:00:00+00:00"
LATER = "2026-11-24T11:00:00+00:00"


def match_event(event_id="t1", account_id="acc1", start="2026-11-20T15:00:00+00:00", **extra):
    item = {"id": event_id, "account_id": account_id, "origin": "calendar", "type": "match", "all_day": False,
            "title": "vs Rojos", "start_at": start, "opponent": "Rojos", "competition_id": "ct1", "synced_at": NOW}
    item.update(extra)
    return item


@pytest.fixture
def repo(finance_db):
    return EventRepo()


def test_upsert_creates_then_replaces_and_removes_dropped_optional_fields(repo):
    repo.upsert(match_event())
    unlinked = match_event(synced_at=LATER, title="Partido")
    del unlinked["opponent"], unlinked["competition_id"]
    repo.upsert(unlinked)
    stored = repo.get("t1", "acc1")
    assert stored["title"] == "Partido" and "opponent" not in stored and "competition_id" not in stored
    assert stored["created_at"] == NOW and stored["synced_at"] == LATER


def test_upsert_keeps_attributes_the_mirror_does_not_own(repo, finance_db):
    repo.upsert(match_event())
    finance_db.Table("test-Event").update_item(Key={"id": "t1"}, UpdateExpression="SET archived = :t",
                                               ExpressionAttributeValues={":t": True})
    repo.upsert(match_event(title="Otro"))
    assert repo.get("t1", "acc1")["archived"] is True


def test_upsert_cannot_take_over_another_accounts_row(repo):
    repo.upsert(match_event(account_id="acc1"))
    with pytest.raises(Exception):
        repo.upsert(match_event(account_id="other", title="hijack"))
    assert repo.get("t1", "acc1")["title"] == "vs Rojos"
    assert repo.get("t1", "other") is None


def test_create_if_absent_never_overwrites(repo):
    assert repo.create_if_absent(match_event(title="A")) is True
    assert repo.create_if_absent(match_event(title="B")) is False
    assert repo.get("t1", "acc1")["title"] == "A"


def test_delete_is_idempotent_and_tenant_scoped(repo):
    repo.upsert(match_event())
    repo.delete("t1", "other")
    assert repo.get("t1", "acc1") is not None
    repo.delete("t1", "acc1")
    repo.delete("t1", "acc1")
    assert repo.get("t1", "acc1") is None


def test_lists_by_account_and_by_window(repo):
    repo.upsert(match_event("t1", start="2026-11-01T15:00:00+00:00"))
    repo.upsert(match_event("t2", start="2026-11-20T15:00:00+00:00"))
    no_start = match_event("cm_m1")
    del no_start["start_at"]
    repo.upsert(no_start)
    repo.upsert(match_event("t9", account_id="other"))
    assert sorted(e["id"] for e in repo.list_by_account("acc1")) == ["cm_m1", "t1", "t2"]
    window = repo.list_by_account_window("acc1", "2026-11-10T00:00:00+00:00", "2026-11-24T00:00:00+00:00")
    assert [e["id"] for e in window] == ["t2"]


def test_a_built_event_round_trips(repo):
    item = build_event(Sources(tour={"id": "t5", "account_id": "acc1", "event_type": "training",
                                     "available": {"startDate": 1764000000000}}), NOW)
    repo.upsert(item)
    stored = repo.get("t5", "acc1")
    assert stored["type"] == "training" and stored["start_at"] == "2025-11-24T16:00:00+00:00"


def test_sources_read_fresh_and_tenant_checked(finance_db):
    calendar_table().put_item(Item={"id": "c1", "account_id": "acc1", "tour_id": "t1"})
    tour_table().put_item(Item={"id": "t1", "account_id": "acc2"})
    sources = EventSources()
    assert sources.get("calendar", "c1", "acc1")["tour_id"] == "t1"
    assert sources.get("tour", "t1", "acc1") is None
    assert sources.get("match", "nope", "acc1") is None


def test_upsert_removes_the_rsvp_fields_when_the_calendar_no_longer_has_them(repo):
    repo.upsert(match_event(participants={"u1": "Ana"}, color="#00AB55", description="Traer peto"))
    repo.upsert(match_event(synced_at=LATER))
    stored = repo.get("t1", "acc1")
    assert not {"participants", "color", "description"} & stored.keys()


def ws_event(event_id, start, account_id="acc1", workspace_id="ws1"):
    return match_event(event_id=event_id, account_id=account_id, start=start, workspace_id=workspace_id)


def test_page_by_workspace_window_is_bounded_ordered_paginated_and_tenant_scoped(repo):
    for i, day in enumerate(("01", "02", "03", "04")):
        repo.upsert(ws_event(f"t{i}", f"2026-12-{day}T15:00:00+00:00"))
    repo.upsert(ws_event("foreign", "2026-12-02T16:00:00+00:00", account_id="acc2"))
    repo.upsert(ws_event("other_ws", "2026-12-02T17:00:00+00:00", workspace_id="ws2"))
    since, until = "2026-12-02T00:00:00+00:00", "2026-12-31T00:00:00+00:00"
    seen, key = [], None
    for _ in range(10):
        items, key = repo.page_by_workspace_window("ws1", "acc1", since, until, limit=1, start_key=key)
        seen += [i["id"] for i in items]
        if not key:
            break
    assert seen == ["t1", "t2", "t3"]


def test_list_by_workspace_skips_other_accounts_and_events_without_a_start(repo):
    repo.upsert(ws_event("t1", "2026-12-01T15:00:00+00:00"))
    repo.upsert(ws_event("foreign", "2026-12-01T15:00:00+00:00", account_id="acc2"))
    no_start = ws_event("t2", "2026-12-01T15:00:00+00:00")
    del no_start["start_at"]
    repo.upsert(no_start)
    assert [i["id"] for i in repo.list_by_workspace("ws1", "acc1")] == ["t1"]

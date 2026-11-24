"""backfill_events.py and reconcile_events.py against the moto tables (no AWS)."""
import importlib
from unittest import mock

import pytest

from repositories.ddb_session import calendar_table, club_match_table, event_table, tour_table

with mock.patch("dotenv.load_dotenv"):  # never read a developer's real api/.env
    backfill = importlib.import_module("migrations.backfill_events")
    reconcile = importlib.import_module("migrations.reconcile_events")


@pytest.fixture
def sources(finance_db):
    calendar_table().put_item(Item={"id": "c1", "account_id": "acc1", "title": "vs Rojos", "category": "match",
                                    "event_start": 1764000000000, "user_group": "ws1", "tour_id": "t1",
                                    "club_match_id": "m1"})
    tour_table().put_item(Item={"id": "t1", "account_id": "acc1", "event_type": "match", "calendar_event_id": "c1",
                                "scores": {"home": 2, "away": 1}})
    tour_table().put_item(Item={"id": "t2", "account_id": "acc1", "event_type": "training"})  # no calendar event
    club_match_table().put_item(Item={"id": "m1", "account_id": "acc1", "workspace_id": "ws1",
                                      "tournament_id": "ct1", "date": "2025-11-24", "calendar_event_id": "c1"})
    club_match_table().put_item(Item={"id": "m2", "account_id": "acc1", "workspace_id": "ws1",
                                      "tournament_id": "ct1", "date": "2025-12-01"})
    return finance_db


def stored_ids():
    return sorted(i["id"] for i in event_table().scan()["Items"])


def test_dry_run_writes_nothing(sources):
    assert backfill.run(execute=False) == 0
    assert stored_ids() == []


def test_backfill_then_reconcile_is_clean(sources):
    assert backfill.run(execute=True) == 0
    assert stored_ids() == ["cm_m2", "t1", "t2"]
    assert reconcile.run(do_repair=False) == 0


def test_backfill_is_create_only(sources):
    event_table().put_item(Item={"id": "t1", "account_id": "acc1", "title": "newer, from the live mirror"})
    backfill.run(execute=True)
    assert event_table().get_item(Key={"id": "t1"})["Item"]["title"] == "newer, from the live mirror"


def test_reconcile_reports_then_repairs_only_the_event_table(sources):
    backfill.run(execute=True)
    event_table().update_item(Key={"id": "t1"}, UpdateExpression="SET title = :t",
                              ExpressionAttributeValues={":t": "drifted"})
    event_table().put_item(Item={"id": "cm_m1", "account_id": "acc1", "type": "match"})  # stale match-only row
    event_table().delete_item(Key={"id": "t2"})
    before = {t: table().scan()["Items"] for t, table in (("cal", calendar_table), ("tour", tour_table),
                                                          ("match", club_match_table))}
    assert reconcile.run(do_repair=False) == 1
    assert reconcile.run(do_repair=True) == 0
    assert stored_ids() == ["cm_m2", "t1", "t2"]
    assert event_table().get_item(Key={"id": "t1"})["Item"]["title"] == "vs Rojos"
    after = {t: table().scan()["Items"] for t, table in (("cal", calendar_table), ("tour", tour_table),
                                                         ("match", club_match_table))}
    assert after == before


def test_scripts_refuse_mixed_environments(sources, monkeypatch):
    monkeypatch.setenv("EVENT_TABLE_NAME", "jmanage-dev-Event")
    assert backfill.run(execute=True) == 2
    assert reconcile.run(do_repair=True) == 2

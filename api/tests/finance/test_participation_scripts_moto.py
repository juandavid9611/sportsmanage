"""backfill_participation.py and reconcile_participation.py on the moto ClubEvent table (no AWS)."""
import importlib
from unittest import mock

import pytest

from repositories.ddb_session import club_event_table, participation_table

with mock.patch("dotenv.load_dotenv"):  # never read a developer's real api/.env
    backfill = importlib.import_module("migrations.backfill_participation")
    reconcile = importlib.import_module("migrations.reconcile_participation")


@pytest.fixture
def events(finance_db):
    club_event_table().put_item(Item={"id": "t1", "account_id": "acc1", "workspace_id": "ws1", "type": "match",
                                      "calendar_event_id": "c1",
                                      "bookers": {"u1": {"id": "u1", "name": "Ana", "approved": True, "goals": 2}}})
    club_event_table().put_item(Item={"id": "cal_c2", "account_id": "acc1", "workspace_id": "ws1", "type": "other"})
    return finance_db


def rows():
    return {i["id"]: i for i in participation_table().scan()["Items"]}


def test_backfill_mirrors_the_event_bookers_with_the_same_row_ids(events):
    assert backfill.run(execute=False) == 0 and rows() == {}
    assert backfill.run(execute=True) == 0
    row = rows()["t1#u1"]
    assert row["event_id"] == "t1" and row["calendar_event_id"] == "c1" and row["goals"] == 2
    assert reconcile.run(do_repair=False) == 0


def test_reconcile_repairs_from_the_event_bookers(events):
    backfill.run(execute=True)
    participation_table().update_item(Key={"id": "t1#u1"}, UpdateExpression="SET goals = :g",
                                      ExpressionAttributeValues={":g": 9})
    assert reconcile.run(do_repair=False) == 1
    assert reconcile.run(do_repair=True) == 0 and rows()["t1#u1"]["goals"] == 2

"""backfill_lineups.py and reconcile_lineups.py against the moto tables (no AWS)."""
import importlib
from unittest import mock

import pytest

from repositories.ddb_session import club_event_table, club_roster_table, participation_table

with mock.patch("dotenv.load_dotenv"):  # never read a developer's real api/.env
    backfill = importlib.import_module("migrations.backfill_lineups")
    reconcile = importlib.import_module("migrations.reconcile_lineups")


@pytest.fixture
def sources(finance_db):
    club_roster_table().put_item(Item={"id": "r1", "account_id": "acc1", "tournament_id": "ct1", "user_id": "u1"})
    club_event_table().put_item(Item={"id": "cm_m1", "club_match_id": "m1", "account_id": "acc1",
                                      "workspace_id": "ws1", "competition_id": "ct1", "type": "match",
                                      "start_at": "2025-11-24T05:00:00+00:00", "lineup": {"entries": [
                                          {"roster_entry_id": "r1", "called_up": True, "status": "titular",
                                           "minutes": 90, "goals": 1}]}})
    participation_table().put_item(Item={"id": "t1#u1", "account_id": "acc1", "event_id": "t1", "user_id": "u1"})
    return finance_db


def lineup_rows():
    return {i["id"]: i for i in participation_table().scan()["Items"] if i.get("source") == "lineup"}


def test_dry_run_writes_nothing(sources):
    assert backfill.run(execute=False) == 0
    assert lineup_rows() == {}


def test_backfill_then_reconcile_is_clean_and_bookers_are_untouched(sources):
    assert backfill.run(execute=True) == 0
    assert lineup_rows()["lineup#m1#r1"]["event_id"] == "cm_m1"
    assert reconcile.run(do_repair=False) == 0
    assert participation_table().get_item(Key={"id": "t1#u1"})["Item"] == {
        "id": "t1#u1", "account_id": "acc1", "event_id": "t1", "user_id": "u1"}


def test_reconcile_repairs_drift(sources):
    backfill.run(execute=True)
    participation_table().update_item(Key={"id": "lineup#m1#r1"}, UpdateExpression="SET minutes = :m",
                                      ExpressionAttributeValues={":m": 5})
    participation_table().put_item(Item={"id": "lineup#m1#gone", "account_id": "acc1", "source": "lineup",
                                         "club_match_id": "m1"})
    assert reconcile.run(do_repair=False) == 1
    assert reconcile.run(do_repair=True) == 0
    assert sorted(lineup_rows()) == ["lineup#m1#r1"] and lineup_rows()["lineup#m1#r1"]["minutes"] == 90


def test_dry_run_reports_how_many_rows_would_be_created_and_deleted(sources, capsys):
    participation_table().put_item(Item={"id": "lineup#m1#gone", "account_id": "acc1", "source": "lineup",
                                         "club_match_id": "m1"})
    assert backfill.run(execute=False) == 0
    out = capsys.readouterr().out
    assert "would create 1 lineup rows, update 0, delete 1" in out
    assert sorted(lineup_rows()) == ["lineup#m1#gone"]


def test_rows_without_an_account_are_skipped_and_reported_not_raised(sources, capsys):
    club_event_table().put_item(Item={"id": "m_bad", "club_match_id": "m_bad", "competition_id": "ct1",
                                      "lineup": {"entries": [{"roster_entry_id": "r1", "called_up": True}]}})
    participation_table().put_item(Item={"id": "lineup#m1#orphan", "source": "lineup", "club_match_id": "m1"})
    assert backfill.run(execute=False) == 0
    assert "m_bad" in capsys.readouterr().out
    assert backfill.run(execute=True) == 0
    assert reconcile.run(do_repair=False) == 1  # the account-less lineup row is reported as extra
    out = capsys.readouterr().out
    assert "m_bad" in out and "lineup#m1#orphan" in out
    assert reconcile.run(do_repair=True) == 1  # skipped (reported), never raised: it stays
    assert "lineup#m1#orphan" in lineup_rows()


def test_reconcile_deletes_the_rows_of_a_match_event_that_is_gone(sources):
    backfill.run(execute=True)
    club_event_table().delete_item(Key={"id": "cm_m1"})
    assert reconcile.run(do_repair=False) == 1
    assert reconcile.run(do_repair=True) == 0
    assert lineup_rows() == {}

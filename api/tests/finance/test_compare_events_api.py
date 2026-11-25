"""compare_events_api.py against the moto tables (no AWS)."""
import importlib
from unittest import mock

from repositories.ddb_session import calendar_table, event_table

with mock.patch("dotenv.load_dotenv"):  # never read a developer's real api/.env
    compare_script = importlib.import_module("migrations.compare_events_api")


def put_calendar(**over):
    item = {"id": "c1", "account_id": "acc1", "user_group": "ws1", "title": "vs Rojos",
            "event_start": 1764000000000, "color": "#00AB55", "participants": {"u1": "Ana"}}
    item.update(over)
    calendar_table().put_item(Item=item)


def put_event(**over):
    item = {"id": "cal_c1", "account_id": "acc1", "workspace_id": "ws1", "calendar_event_id": "c1",
            "title": "vs Rojos", "start_at": "2025-11-24T16:00:00+00:00", "color": "#00AB55",
            "participants": {"u1": "Ana"}, "origin": "calendar", "type": "other", "all_day": False}
    item.update(over)
    event_table().put_item(Item=item)


def test_matching_workspaces_exit_0(finance_db, capsys):
    put_calendar()
    put_event()
    assert compare_script.run(None) == 0
    assert "acc1/ws1: 1 calendar, 1 events, OK" in capsys.readouterr().out


def test_drift_exits_1_and_prints_field_names_not_values(finance_db, capsys):
    put_calendar()
    put_event(participants={"u2": "Luis"})
    assert compare_script.run(["acc1"]) == 1
    out = capsys.readouterr().out
    assert "c1 fields=['participants']" in out and "Luis" not in out and "Ana" not in out


def test_other_accounts_are_skipped_when_filtered(finance_db):
    put_calendar(account_id="acc2", id="c9")
    assert compare_script.run(["acc1"]) == 0


def test_mixed_environments_exit_2(finance_db, monkeypatch):
    monkeypatch.setenv("EVENT_TABLE_NAME", "sportsmanage-dev-Event")
    assert compare_script.run(None) == 2


def test_orphan_event_in_a_workspace_without_calendar_items_is_reported(finance_db, capsys):
    put_event(id="cal_gone", calendar_event_id="gone", workspace_id="wsX")
    assert compare_script.run(None) == 1
    assert "EXTRA in Event gone" in capsys.readouterr().out

"""The participation fold package skeleton (plan participation-fold-in, P0.1): the shared plumbing (environment and
PITR guards, scans, private files) and the frozen copies of the legacy row rules the fold, its report and the
rollback still need after P1 deletes the originals."""
import os
import stat
from decimal import Decimal

import pytest

from migrations.participation_fold import common, legacy_rows
from tests.finance.conftest import finance_db  # noqa: F401


# ── common ──

def test_exit_codes_and_tables_are_the_plan_ones():
    assert (common.EXIT_OK, common.EXIT_DRIFT, common.EXIT_ENV, common.EXIT_PITR, common.EXIT_NOT_FROZEN,
            common.EXIT_DECISIONS) == (0, 1, 2, 3, 4, 5)
    assert common.TABLES == {"ClubEvent": "CLUB_EVENT_TABLE_NAME", "Participation": "PARTICIPATION_TABLE_NAME",
                             "ClubRosterEntry": "CLUB_ROSTER_TABLE_NAME",
                             "ClubTournament": "CLUB_TOURNAMENT_TABLE_NAME"}


def test_the_table_env_vars_are_the_ones_the_app_reads():
    import inspect
    from repositories import ddb_session
    source = inspect.getsource(ddb_session)
    for env_var in common.TABLES.values():
        assert f'os.getenv("{env_var}")' in source, env_var


def test_check_environment_prints_names_and_refuses_missing_mixed_or_mismatched(capsys):
    dev = {"A": "JmanageInfraStack-dev-A", "B": "JmanageInfraStack-dev-B"}
    assert common.check_environment(dev, "dev") == common.EXIT_OK
    assert "A table: JmanageInfraStack-dev-A" in capsys.readouterr().out
    assert common.check_environment(dev, "prod") == common.EXIT_ENV
    assert common.check_environment({"A": "JmanageInfraStack-dev-A", "B": "Prod-B"}, None) == common.EXIT_ENV
    assert "mix dev and prod" in capsys.readouterr().out
    assert common.check_environment({"A": "x", "B": None}, "prod") == common.EXIT_ENV
    assert "missing" in capsys.readouterr().out
    assert common.check_environment({"A": "Prod-A"}, "prod") == common.EXIT_OK


def test_pitr_and_scan_on_moto(finance_db):  # noqa: F811
    client = finance_db.meta.client
    assert common.check_pitr(["test-ClubEvent"]) == common.EXIT_PITR
    client.update_continuous_backups(TableName="test-ClubEvent",
                                     PointInTimeRecoverySpecification={"PointInTimeRecoveryEnabled": True})
    assert common.check_pitr(["test-ClubEvent"]) == common.EXIT_OK
    for i in range(30):
        finance_db.Table("test-ClubEvent").put_item(Item={"id": f"e{i}", "account_id": "acc1", "pad": "x" * 40000})
    assert len(common.scan_all("test-ClubEvent")) == 30  # several pages


def test_show_prints_ids_up_to_the_limit(capsys):
    common.show("orphan_row", [f"r{i}" for i in range(5)], limit=2)
    out = capsys.readouterr().out
    assert "orphan_row: 5" in out and "r1" in out and "r2" not in out and "3 more" in out


def test_private_folder_and_file(tmp_path):
    folder = common.private_folder(str(tmp_path / "a" / "report"))
    assert stat.S_IMODE(os.stat(folder).st_mode) == 0o700
    path = os.path.join(folder, "x.txt")
    common.write_private(path, "hola")
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600 and open(path).read() == "hola"
    with pytest.raises(FileExistsError):
        common.write_private(path, "again")  # never overwrites


def test_to_plain_turns_decimals_into_numbers():
    assert common.to_plain({"a": [Decimal("2"), Decimal("1.5")], "b": True}) == {"a": [2, 1.5], "b": True}


# ── legacy rows (frozen copies) ──

EVENT = {"id": "e1", "account_id": "acc1", "calendar_event_id": "c1"}
BOOKER = {"id": "u1", "name": "Ana", "approved": True, "late": False, "yellowCard": "", "redCard": True,
          "mvp": False, "goals": Decimal("2"), "assists": "x"}
MATCH = {"id": "m1", "account_id": "acc1", "tournament_id": "ct1",
         "lineup": {"entries": [{"roster_entry_id": "r1", "called_up": True, "status": "titular", "minutes": 70,
                                 "goals": 1},
                                {"roster_entry_id": "r2", "called_up": True, "status": "suplente"},
                                {"roster_entry_id": "gone", "called_up": True}]}}
ROSTER = {"r1": {"id": "r1", "user_id": "u1", "tournament_id": "ct1"},
          "r2": {"id": "r2", "guest_name": "Invitado", "tournament_id": "ct1"}}


def test_booker_core_and_from_booker_golden():
    assert legacy_rows.booker_core(BOOKER) == {"attended": True, "late": False, "yellow_card": False,
                                               "red_card": True, "mvp": False, "goals": 2, "assists": 0}
    assert legacy_rows.booker_core("garbage")["goals"] == 0
    item = legacy_rows.from_booker(EVENT, "u1", BOOKER, "T")
    assert item["id"] == "e1#u1" and item["name"] == "Ana" and item["calendar_event_id"] == "c1"
    assert item["created_at"] == item["updated_at"] == "T" and "source" not in item


def test_plan_lineup_rows_and_stat_conflicts_golden():
    rows = legacy_rows.plan_lineup_rows(MATCH, ROSTER, "e1", "T")
    assert [r["id"] for r in rows] == ["lineup#m1#r1", "lineup#m1#r2"]
    assert rows[0]["lineup_status"] == "starter" and rows[0]["goals"] == 1 and rows[0]["user_id"] == "u1"
    assert rows[1]["user_id"] == "guest#r2" and rows[1]["guest"] and rows[1]["name"] == "Invitado"
    assert legacy_rows.STATUS == {"titular": "starter", "suplente": "sub"}
    booker_row = legacy_rows.from_booker(EVENT, "u1", {**BOOKER, "goals": 0}, "T")
    assert legacy_rows.stat_conflicts(rows, [booker_row]) == [("e1", "u1", ["goals", "red_card"])]


def test_write_all_turns_floats_into_decimals_and_reports_every_failure(finance_db, monkeypatch):  # noqa: F811
    table = "test-Participation"
    finance_db.Table(table).put_item(Item={"id": "r1", "account_id": "acc1"})
    out = common.write_all(table, [
        ("r1", "update", common.update_kwargs("r1", {"minutes": 1.5, "nested": {"x": [2.25]}}, (),
                                              {"id": "r1", "account_id": "acc1"})),
        ("r2", "update", common.update_kwargs("r2", {"goals": 1}, (), {"id": "r2", "account_id": "acc1"})),
    ])
    assert out == {"ok": ["r1"], "conflict": ["r2"], "error": []}
    stored = finance_db.Table(table).get_item(Key={"id": "r1"})["Item"]
    assert stored["minutes"] == Decimal("1.5") and stored["nested"] == {"x": [Decimal("2.25")]}

    class Broken:
        def put_item(self, **kwargs):
            raise RuntimeError("boom with a value Ana")

    monkeypatch.setattr(common, "thread_table", lambda name: Broken())
    out = common.write_all(table, [("r3", "put", {"Item": {"id": "r3"}}), ("r4", "put", {"Item": {"id": "r4"}})])
    assert out == {"ok": [], "conflict": [], "error": ["r3 RuntimeError", "r4 RuntimeError"]}

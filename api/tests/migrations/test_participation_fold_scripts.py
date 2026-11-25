"""The participation fold scripts on moto (no AWS): environment and PITR guards, the export and the dry run
(plan participation-fold-in, P0.3 and P0.4)."""
import gzip
import hashlib
import json
import os
import stat
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from migrations.participation_fold import common, export_tables
from tests.finance.conftest import finance_db  # noqa: F401

STAMP = datetime(2026, 12, 1, tzinfo=timezone.utc)


def enable_pitr(resource, labels=tuple(common.TABLES)):
    for label in labels:
        resource.meta.client.update_continuous_backups(
            TableName=f"test-{label}", PointInTimeRecoverySpecification={"PointInTimeRecoveryEnabled": True})


def snapshot(resource):
    """Every item of the four tables (to prove a script wrote nothing)."""
    return {label: sorted(resource.Table(f"test-{label}").scan()["Items"], key=lambda i: i["id"])
            for label in common.TABLES}


@pytest.fixture
def db(finance_db):  # noqa: F811
    enable_pitr(finance_db)
    t = finance_db.Table
    t("test-ClubTournament").put_item(Item={"id": "ct1", "account_id": "acc1", "workspace_id": "ws1",
                                            "name": "Liga Bogotá"})
    t("test-ClubRosterEntry").put_item(Item={"id": "r1", "account_id": "acc1", "tournament_id": "ct1",
                                             "user_id": "u1"})
    t("test-ClubEvent").put_item(Item={"id": "e1", "account_id": "acc1", "workspace_id": "ws1", "title": "Práctica",
                                       "start_at": "2026-11-20T01:00:00+00:00", "has_details": True,
                                       "participants": {"u1": "Ana Pérez"}})
    t("test-Participation").put_item(Item={"id": "gone#u1", "account_id": "acc1", "event_id": "gone",
                                           "user_id": "u1", "goals": Decimal(1)})
    return finance_db


# ── export ──

def test_export_refuses_a_mismatched_environment(db, tmp_path, capsys):
    assert export_tables.run("dev", str(tmp_path)) == common.EXIT_ENV  # prod-like names with --env dev
    assert list(tmp_path.iterdir()) == []


def test_export_refuses_without_pitr_before_reading(finance_db, tmp_path):  # noqa: F811
    enable_pitr(finance_db, [label for label in common.TABLES if label != "Participation"])
    assert export_tables.run("prod", str(tmp_path)) == common.EXIT_PITR
    assert list(tmp_path.iterdir()) == []


def test_export_backs_up_and_writes_private_files_with_a_manifest(db, tmp_path, capsys):
    before = snapshot(db)
    assert export_tables.run("prod", str(tmp_path), now=STAMP) == common.EXIT_OK
    folder = tmp_path / "prod-20261201T000000Z"
    assert stat.S_IMODE(os.stat(folder).st_mode) == 0o700
    manifest = json.loads((folder / "manifest.json").read_text())
    assert set(manifest["tables"]) == set(common.TABLES)
    events = manifest["tables"]["ClubEvent"]
    assert events["items"] == 1 and events["backup_arn"] and events["table_name"] == "test-ClubEvent"
    assert hashlib.sha256((folder / "ClubEvent.jsonl.gz").read_bytes()).hexdigest() == events["sha256"]
    line = json.loads(gzip.open(folder / "ClubEvent.jsonl.gz", "rt").read().splitlines()[0])
    assert line["participants"] == {"M": {"u1": {"S": "Ana Pérez"}}}  # DynamoDB JSON
    for path in folder.iterdir():
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600, path.name
    backups = db.meta.client.list_backups(TableName="test-Participation")["BackupSummaries"]
    assert [b["BackupName"] for b in backups] == ["pre-participation-fold-Participation-20261201T000000Z"]
    assert snapshot(db) == before  # read-only
    assert "Ana" not in capsys.readouterr().out


# ── dry run (fold_participation) ──

NAMES = ("Ana Pérez", "Beto Gómez", "Carla Ruiz", "Invitado Uno", "Dario Paz")


def attendance(name, **fields):
    """A stored legacy attendance entry (the event's `bookers` map value)."""
    return {"id": name, "name": name, "avatarUrl": None, "guests": Decimal(1), "approved": True, "late": False,
            "yellowCard": False, "redCard": False, "mvp": False, "goals": Decimal(0), "assists": Decimal(0),
            **fields}


def legacy_row(event_id, user_id, entry):
    from migrations.participation_fold.legacy_rows import from_booker
    return from_booker({"id": event_id, "account_id": "acc1"}, user_id, entry, "2026-01-01T00:00:00+00:00")


@pytest.fixture
def fold_db(db):
    """Every case of section 3 on moto: RSVP only, attendance only (withdrawn with data), both, a lineup merged
    with equal stats, differing stats (a conflict to review), a lineup user without attendance, a guest, an orphan
    lineup entry, an orphan row, a non-dict attendance entry and an event without details."""
    t = db.Table
    for entry_id, fields in {"r2": {"user_id": "u2"}, "r3": {"user_id": "u3"}, "r4": {"guest_name": "Invitado Uno"},
                             "rx": {"user_id": "u5", "tournament_id": "ct2"}}.items():
        t("test-ClubRosterEntry").put_item(Item={"id": entry_id, "account_id": "acc1", "tournament_id": "ct1",
                                                 **fields})
    base = {"account_id": "acc1", "workspace_id": "ws1", "has_details": True, "start_at": "2026-11-20T01:00:00+00:00"}
    withdrawn = attendance("Beto Gómez", goals=Decimal(2))
    both = attendance("Ana Pérez", approved=False)
    m_ana, m_beto = attendance("Ana Pérez", goals=Decimal(1)), attendance("Beto Gómez")
    events = [
        {"id": "e_withdrawn", "title": "Práctica jueves", "participants": {}, "bookers": {"u2": withdrawn}},
        {"id": "e_both", "title": "Práctica sábado", "participants": {"u1": "Ana Pérez"}, "bookers": {"u1": both}},
        {"id": "e_match", "title": "Vs Rojos FC", "type": "match", "competition_id": "ct1", "club_match_id": "m1",
         "participants": {"u1": "Ana Pérez", "u2": "Beto Gómez"}, "bookers": {"u1": m_ana, "u2": m_beto},
         "lineup": {"saved_at": "2026-11-20T03:00:00+00:00", "entries": [
             {"roster_entry_id": "r1", "called_up": True, "status": "titular", "minutes": Decimal(90),
              "goals": Decimal(1)},
             {"roster_entry_id": "r2", "called_up": True, "status": "suplente", "minutes": Decimal(20), "mvp": True},
             {"roster_entry_id": "r3", "called_up": True, "status": "titular", "goals": Decimal(2)},
             {"roster_entry_id": "r4", "called_up": True, "status": "suplente", "assists": Decimal(1)},
             {"roster_entry_id": "rx", "called_up": True, "status": ""}]}},
        {"id": "e_bad", "title": "Amistoso", "participants": {"u4": "Dario Paz"}, "bookers": {"u4": "garbage"}},
        {"id": "e_train", "title": "Entreno", "has_details": False, "participants": {"u3": "Carla Ruiz"}},
    ]
    for item in events:
        t("test-ClubEvent").put_item(Item={**base, **item})
    for event_id, user_id, entry in (("e_withdrawn", "u2", withdrawn), ("e_both", "u1", both),
                                     ("e_match", "u1", m_ana), ("e_match", "u2", m_beto)):
        t("test-Participation").put_item(Item=legacy_row(event_id, user_id, entry))
    for entry_id, user_id in (("r1", "u1"), ("r2", "u2"), ("r4", "guest#r4")):
        t("test-Participation").put_item(Item={"id": f"lineup#m1#{entry_id}", "source": "lineup",
                                               "account_id": "acc1", "event_id": "e_match", "club_match_id": "m1",
                                               "roster_entry_id": entry_id, "user_id": user_id})
    return db


def no_pii(out):
    for name in NAMES:
        assert name not in out, name


def test_execute_is_refused_in_p0(fold_db, capsys):
    from migrations.participation_fold import fold_participation
    before = snapshot(fold_db)
    assert fold_participation.run("prod", execute=True) == common.EXIT_ENV
    assert "available from P1" in capsys.readouterr().out
    assert snapshot(fold_db) == before


def test_dry_run_guards(fold_db, monkeypatch, tmp_path):
    from migrations.participation_fold import fold_participation
    assert fold_participation.run("dev") == common.EXIT_ENV
    monkeypatch.setenv("CLUB_ROSTER_TABLE_NAME", "JmanageInfraStack-dev-ClubRosterEntry")
    assert fold_participation.run("prod") == common.EXIT_ENV
    monkeypatch.setenv("CLUB_ROSTER_TABLE_NAME", "test-ClubRosterEntry")
    fold_db.meta.client.update_continuous_backups(
        TableName="test-ClubTournament", PointInTimeRecoverySpecification={"PointInTimeRecoveryEnabled": False})
    assert fold_participation.run("prod", report=str(tmp_path / "r")) == common.EXIT_PITR
    assert not (tmp_path / "r").exists()


def test_dry_run_prints_counts_and_ids_and_writes_nothing(fold_db, capsys):
    from migrations.participation_fold import fold_participation
    before = snapshot(fold_db)
    assert fold_participation.run("prod", now="2026-12-01T03:00:00+00:00") == common.EXIT_OK
    out = capsys.readouterr().out
    assert snapshot(fold_db) == before
    assert out.index("ClubEvent table: test-ClubEvent") < out.index("rsvp_only")
    for line in ("rsvp_only: 3",  # e1 of the base fixture, e_bad, e_train
                  "booker_only: 1", "rsvp_and_booker: 3", "lineup_merged_into_booker: 2",
                 "lineup_user_without_booker: 1", "guest: 1", "conflict_pairs: 1", "deletes_lineup_row: 3",
                 "deletes_orphan_row: 1", "event_writes: 1"):
        assert line in out, line
    for item_id in ("gone#u1", "e_bad#u4", "e_match#rx", "e_match#u2 mvp review"):
        assert item_id in out, item_id
    assert "digest=" in out and "[DRY RUN] Nothing written." in out
    no_pii(out)


def test_dry_run_report_files_are_private_and_readable(fold_db, tmp_path, capsys):
    from migrations.participation_fold import fold_participation
    before = snapshot(fold_db)
    folder = tmp_path / "prod-20261201T0300"
    assert fold_participation.run("prod", report=str(folder), now="2026-12-01T03:00:00+00:00") == common.EXIT_OK
    out = capsys.readouterr().out
    assert snapshot(fold_db) == before
    no_pii(out)
    assert stat.S_IMODE(os.stat(folder).st_mode) == 0o700
    assert sorted(p.name for p in folder.iterdir()) == ["conflicts.md", "decisions.json", "plan.json"]
    for path in folder.iterdir():
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600, path.name
    assert json.loads((folder / "decisions.json").read_text()) == {"e_match#u2": "booker"}
    plan = json.loads((folder / "plan.json").read_text())
    assert f"digest={plan['digest']}" in out and plan["counts"]["conflict_pairs"] == 1
    assert {d["id"] for d in plan["deletes"]} == {"lineup#m1#r1", "lineup#m1#r2", "lineup#m1#r4", "gone#u1"}
    report = (folder / "conflicts.md").read_text()
    for text in ("# ", "## Resumen", "## Cómo decidir", "Reportes (asistencia)", "Convocatoria", "revisar",
                 "Beto Gómez", "Vs Rojos FC", "2026-11-19 20:00", "`e_match#u2`", "MVP", "decisions.json",
                 "Liga Bogotá", "| Pares jugador-partido con diferencias | 1 |"):
        assert text in report, text
    assert "Ana Pérez" not in report  # equal stats: not a conflict


def test_report_refuses_the_repo_and_existing_files(fold_db, tmp_path):
    from migrations.participation_fold import fold_participation
    inside = os.path.join(fold_participation.REPO_ROOT, "tmp-report-never-written")
    assert fold_participation.run("prod", report=inside) == common.EXIT_ENV
    assert not os.path.exists(inside)
    folder = tmp_path / "r"
    folder.mkdir()
    (folder / "plan.json").write_text("{}")
    assert fold_participation.run("prod", report=str(folder)) == common.EXIT_ENV
    assert (folder / "plan.json").read_text() == "{}"

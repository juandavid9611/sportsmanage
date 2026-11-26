"""The participation fold scripts on moto (no AWS): environment and PITR guards, the export, the dry run, the
execute side, the reconcile and the rollback (plan participation-fold-in, P0.3, P0.4 and P1.7)."""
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


def test_execute_needs_the_expected_digest(fold_db, capsys):
    from migrations.participation_fold import fold_participation
    before = snapshot(fold_db)
    assert fold_participation.run("prod", execute=True, owner_ok=True) == common.EXIT_ENV
    assert "--expect-digest" in capsys.readouterr().out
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


# ── execute (P1.7) ──

FROZEN = {"EVENT_WRITES": "frozen", "CLUB_EVENT_TABLE_NAME": "test-ClubEvent",
          "PARTICIPATION_TABLE_NAME": "test-Participation"}
FOLD_AT = "2026-12-01T03:00:00+00:00"


def frozen(_function):
    return dict(FROZEN)


def decisions_file(tmp_path, decisions, name="decisions.json"):
    path = tmp_path / name
    path.write_text(json.dumps(decisions))
    return str(path)


def dry_digest(capsys, decisions_path=None):
    from migrations.participation_fold import fold_participation
    assert fold_participation.run("prod", decisions_file=decisions_path, now=FOLD_AT) == common.EXIT_OK
    out = capsys.readouterr().out
    return out.split("digest=")[1].split()[0]


def execute(decisions_path, digest, read_lambda_env=frozen, function="jmanage-api-prod", owner_ok=True):
    from migrations.participation_fold import fold_participation
    return fold_participation.run("prod", execute=True, decisions_file=decisions_path, function=function,
                                  expect_digest=digest, owner_ok=owner_ok, read_lambda_env=read_lambda_env,
                                  now=FOLD_AT)


def test_execute_refuses_unless_frozen_and_serving_these_tables(fold_db, tmp_path, capsys):
    path = decisions_file(tmp_path, {"e_match#u2": "booker"})
    digest = dry_digest(capsys, path)
    before = snapshot(fold_db)
    assert execute(path, digest, read_lambda_env=lambda f: {**FROZEN, "EVENT_WRITES": "on"}) == \
        common.EXIT_NOT_FROZEN
    assert execute(path, digest, read_lambda_env=lambda f: {}) == common.EXIT_NOT_FROZEN
    other = {**FROZEN, "PARTICIPATION_TABLE_NAME": "JmanageInfraStack-ParticipationXYZ"}
    assert execute(path, digest, read_lambda_env=lambda f: other) == common.EXIT_ENV
    assert execute(path, digest, function=None) == common.EXIT_ENV
    assert execute(path, digest, owner_ok=False) == common.EXIT_ENV
    assert "owner" in capsys.readouterr().out
    assert snapshot(fold_db) == before


def test_execute_refuses_a_missing_or_invalid_decision(fold_db, tmp_path, capsys):
    before = snapshot(fold_db)
    empty = decisions_file(tmp_path, {})
    digest = dry_digest(capsys, empty)
    assert execute(empty, digest) == common.EXIT_DECISIONS
    assert "e_match#u2" in capsys.readouterr().out
    assert execute(None, digest) == common.EXIT_DECISIONS
    assert execute(decisions_file(tmp_path, {"e_match#u2": "maybe"}, "bad.json"), digest) == common.EXIT_DECISIONS
    assert snapshot(fold_db) == before


def test_execute_refuses_when_the_plan_changed_since_the_dry_run(fold_db, tmp_path, capsys):
    path = decisions_file(tmp_path, {"e_match#u2": "booker"})
    digest = dry_digest(capsys, path)
    assert digest != dry_digest(capsys)  # the digest covers the decisions: the dry run must use the same file
    fold_db.Table("test-ClubEvent").update_item(
        Key={"id": "e_both"}, UpdateExpression="SET participants.#u = :n",
        ExpressionAttributeNames={"#u": "u9"}, ExpressionAttributeValues={":n": "Nuevo"})
    before = snapshot(fold_db)
    assert execute(path, digest) == common.EXIT_DRIFT
    assert "plan changed" in capsys.readouterr().out
    assert snapshot(fold_db) == before


def rows_by_id(resource):
    return {r["id"]: r for r in resource.Table("test-Participation").scan()["Items"]}


def test_execute_writes_the_plan_and_a_rerun_writes_nothing(fold_db, tmp_path, capsys):
    path = decisions_file(tmp_path, {"e_match#u2": "booker"})
    digest = dry_digest(capsys, path)
    assert execute(path, digest) == common.EXIT_OK
    out = capsys.readouterr().out
    assert out.rstrip().endswith(f"done digest={digest}")
    assert "rows deleted" in out
    no_pii(out)
    rows = rows_by_id(fold_db)
    assert not any(rid.startswith("lineup#") or "source" in r for rid, r in rows.items())
    assert "gone#u1" not in rows
    assert rows["e_match#guest#r4"]["guest"] is True and rows["e_match#guest#r4"]["assists"] == 1
    assert rows["e_match#u2"]["rsvp"] == "yes" and rows["e_match#u2"]["mvp"] is False  # D8: attendance wins
    assert rows["e_match#u2"]["lineup_status"] == "sub" and rows["e_match#u2"]["created_at"] == \
        "2026-01-01T00:00:00+00:00"
    assert rows["e_withdrawn#u2"]["rsvp"] == "no" and rows["e_train#u3"] == {
        "id": "e_train#u3", "account_id": "acc1", "workspace_id": "ws1", "event_id": "e_train", "user_id": "u3",
        "name": "Carla Ruiz", "rsvp": "yes", "created_at": FOLD_AT, "updated_at": FOLD_AT}
    event = fold_db.Table("test-ClubEvent").get_item(Key={"id": "e_match"})["Item"]
    assert event["lineup_saved_at"] == "2026-11-20T03:00:00+00:00" and "app_written_at" not in event
    assert "bookers" in event and "participants" in event  # the maps stay (frozen, unread) until C

    before = snapshot(fold_db)
    fresh = dry_digest(capsys, path)
    assert execute(path, fresh) == common.EXIT_OK
    out = capsys.readouterr().out
    assert "written: 0 rows updated or created, 0 events (lineup_saved_at, or rollback marks removed), 0 rows deleted" in out
    assert snapshot(fold_db) == before


def test_execute_never_overwrites_a_row_written_after_the_scan(fold_db, tmp_path, capsys):
    from migrations.participation_fold import fold_model, fold_participation
    names = common.table_names(common.TABLES)
    rows = {r["id"]: r for r in common.scan_all(names["Participation"])}
    events = common.scan_all(names["ClubEvent"])
    roster = {r["id"]: r for r in common.scan_all(names["ClubRosterEntry"])}
    plan = fold_model.build(events, roster, list(rows.values()), {}, FOLD_AT)
    fold_db.Table("test-Participation").update_item(  # an app write between the read and the fold's write
        Key={"id": "e_both#u1"}, UpdateExpression="SET goals = :g, updated_at = :t",
        ExpressionAttributeValues={":g": 7, ":t": "2026-12-01T03:00:30+00:00"})
    fold_db.Table("test-Participation").put_item(Item={"id": "e_train#u3", "account_id": "acc1",
                                                       "event_id": "e_train", "user_id": "u3", "rsvp": "no"})
    results = fold_participation.execute_plan(plan, names, rows, {e["id"]: e for e in events})
    assert {"e_both#u1", "e_train#u3"} <= set(results["rows"]["conflict"])
    after = rows_by_id(fold_db)
    assert after["e_both#u1"]["goals"] == 7 and after["e_train#u3"]["rsvp"] == "no"


def test_an_incomplete_run_exits_1_and_a_rerun_with_a_fresh_digest_finishes(fold_db, tmp_path, capsys,
                                                                            monkeypatch):
    """One update loses its condition (the row changed after the scan) and one create fails with a non-AWS error:
    the run still writes the rest, lists both and exits 1; the deletes still run; a fresh dry run and rerun
    complete the fold."""
    path = decisions_file(tmp_path, {"e_match#u2": "booker"})
    digest = dry_digest(capsys, path)
    real_scan, real_table = common.scan_all, common.thread_table

    def stale_scan(name):
        items = real_scan(name)
        return [{**i, "updated_at": "stale"} if i.get("id") == "e_both#u1" else i for i in items]

    class Flaky:
        def __init__(self, table):
            self._table = table

        def put_item(self, **kwargs):
            if kwargs["Item"]["id"] == "e_train#u3":
                raise RuntimeError("network down")
            return self._table.put_item(**kwargs)

        def __getattr__(self, name):
            return getattr(self._table, name)

    monkeypatch.setattr(common, "scan_all", stale_scan)
    monkeypatch.setattr(common, "thread_table", lambda name: Flaky(real_table(name)))
    assert execute(path, digest) == common.EXIT_DRIFT
    out = capsys.readouterr().out
    assert "rows conflict: 1" in out and "e_both#u1" in out and "rows error: 1" in out
    assert "e_train#u3 RuntimeError" in out and "INCOMPLETE" in out and "done digest" not in out
    no_pii(out)
    rows = rows_by_id(fold_db)
    assert "e_train#u3" not in rows and "rsvp" not in rows["e_both#u1"]  # nothing written for those two
    assert "lineup#m1#r1" not in rows and rows["e_match#u2"]["rsvp"] == "yes"  # the rest is written
    monkeypatch.setattr(common, "scan_all", real_scan)
    monkeypatch.setattr(common, "thread_table", real_table)
    fresh = dry_digest(capsys, path)
    assert fresh != digest
    assert execute(path, fresh) == common.EXIT_OK
    assert "written: 2 rows updated or created, 0 events (lineup_saved_at, or rollback marks removed), 0 rows deleted" in \
        capsys.readouterr().out
    assert reconcile(decisions_file=path) == common.EXIT_OK


# ── reconcile (P1.7) ──

def reconcile(**kwargs):
    from migrations.participation_fold import reconcile_fold
    return reconcile_fold.run("prod", **kwargs)


def test_reconcile_finds_the_unfolded_state_and_is_clean_after_execute(fold_db, tmp_path, capsys):
    path = decisions_file(tmp_path, {"e_match#u2": "booker"})
    before = snapshot(fold_db)
    assert reconcile(decisions_file=path) == common.EXIT_DRIFT
    out = capsys.readouterr().out
    for text in ("lineup_row: 3", "has_source: 3", "orphan_row: 1", "gone#u1", "lineup_saved_at: 1", "Drift found."):
        assert text in out, text
    assert snapshot(fold_db) == before  # read-only
    assert execute(path, dry_digest(capsys, path)) == common.EXIT_OK
    capsys.readouterr()
    assert reconcile(decisions_file=path) == common.EXIT_OK
    out = capsys.readouterr().out
    assert "No drift." in out
    no_pii(out)


def test_reconcile_lists_app_writes_after_since_apart_and_checks_invariants(fold_db, tmp_path, capsys):
    path = decisions_file(tmp_path, {"e_match#u2": "booker"})
    assert execute(path, dry_digest(capsys, path)) == common.EXIT_OK
    t = fold_db.Table("test-Participation")
    t.update_item(Key={"id": "e_both#u1"}, UpdateExpression="SET goals = :g, updated_at = :t",
                  ExpressionAttributeValues={":g": 3, ":t": "2026-12-01T04:00:00+00:00"})
    t.delete_item(Key={"id": "e_train#u3"})  # a withdrawal after the unfreeze
    capsys.readouterr()
    assert reconcile(decisions_file=path) == common.EXIT_DRIFT
    out = capsys.readouterr().out
    assert "e_both#u1 fields=['goals']" in out and "missing: 1" in out
    assert reconcile(decisions_file=path, since="2026-12-01T03:30:00+00:00") == common.EXIT_OK
    out = capsys.readouterr().out
    assert "app_written" in out and "e_both#u1" in out and "gone_since" in out
    t.put_item(Item={"id": "e_both#x", "account_id": "acc2", "workspace_id": "ws1", "event_id": "e_both",
                     "user_id": "u1", "updated_at": "2026-12-01T04:00:00+00:00"})
    assert reconcile(decisions_file=path, since="2026-12-01T03:30:00+00:00") == common.EXIT_DRIFT
    out = capsys.readouterr().out
    for text in ("bad_id: 1", "duplicate_person: 1", "account_mismatch: 1"):
        assert text in out, text


def test_reconcile_finds_a_missing_lineup_saved_at(fold_db, tmp_path, capsys):
    path = decisions_file(tmp_path, {"e_match#u2": "booker"})
    assert execute(path, dry_digest(capsys, path)) == common.EXIT_OK
    events = fold_db.Table("test-ClubEvent")
    events.update_item(Key={"id": "e_match"}, UpdateExpression="REMOVE lineup_saved_at")
    capsys.readouterr()
    assert reconcile(decisions_file=path) == common.EXIT_DRIFT
    assert "lineup_saved_at: 1" in capsys.readouterr().out
    events.update_item(Key={"id": "e_match"}, UpdateExpression="SET app_written_at = :t",  # the app's save
                       ExpressionAttributeValues={":t": "2026-12-01T04:00:00+00:00"})
    assert reconcile(decisions_file=path, since="2026-12-01T03:30:00+00:00") == common.EXIT_OK
    assert "app_written_events" in capsys.readouterr().out


def test_reconcile_repairs_orphans_only_with_the_owner_ok(fold_db, capsys):
    assert reconcile(repair_orphans=True) == common.EXIT_ENV
    assert "gone#u1" in rows_by_id(fold_db)
    reconcile(repair_orphans=True, owner_ok=True)
    assert "gone#u1" not in rows_by_id(fold_db)
    assert "1 orphan rows deleted" in capsys.readouterr().out


# ── reverse (P1.7): reverse(fold(state)) == state on the old attributes ──

OLD_ATTRS = ("participants", "bookers", "lineup", "lineup_saved_at")
CREATED = "2026-01-01T00:00:00+00:00"


@pytest.fixture
def legacy_db(db):
    """A consistent pre-fold state as the old code wrote it: the maps and their mirror rows (attendance rows from
    `from_booker`, `lineup#` rows from `plan_lineup_rows`), with a D8 conflict, a guest, a withdrawn user with data
    and a training with sign-ups only."""
    from migrations.participation_fold.legacy_rows import from_booker, plan_lineup_rows
    t = db.Table
    db.Table("test-Participation").delete_item(Key={"id": "gone#u1"})
    db.Table("test-ClubEvent").delete_item(Key={"id": "e1"})
    for entry_id, fields in {"r2": {"user_id": "u2"}, "r4": {"guest_name": "Invitado Uno"}}.items():
        t("test-ClubRosterEntry").put_item(Item={"id": entry_id, "account_id": "acc1", "tournament_id": "ct1",
                                                 **fields})
    base = {"account_id": "acc1", "workspace_id": "ws1", "has_details": True, "start_at": "2026-11-20T01:00:00+00:00",
            "updated_at": "2026-11-20T00:00:00+00:00"}
    events = [
        {"id": "e_train", "title": "Entreno", "calendar_event_id": "c1",
         "participants": {"u1": "Ana Pérez", "u3": "Carla Ruiz"},
         "bookers": {"u1": attendance("Ana Pérez"), "u2": attendance("Beto Gómez", goals=Decimal(2))}},
        {"id": "e_match", "title": "Vs Rojos FC", "type": "match", "competition_id": "ct1", "club_match_id": "m1",
         "participants": {"u1": "Ana Pérez", "u2": "Beto Gómez"},
         "bookers": {"u1": attendance("Ana Pérez", goals=Decimal(1)), "u2": attendance("Beto Gómez")},
         "lineup": {"saved_at": "2026-11-20T03:00:00+00:00", "entries": [
             {"roster_entry_id": "r1", "called_up": True, "status": "titular", "minutes": Decimal(90),
              "goals": Decimal(1), "assists": Decimal(0), "mvp": False, "late": False, "yellow_card": False,
              "red_card": False},
             {"roster_entry_id": "r2", "called_up": True, "status": "suplente", "minutes": Decimal(20),
              "goals": Decimal(0), "assists": Decimal(0), "mvp": True, "late": False, "yellow_card": False,
              "red_card": False},
             {"roster_entry_id": "r4", "called_up": True, "status": "suplente", "minutes": Decimal(10),
              "goals": Decimal(0), "assists": Decimal(1), "mvp": False, "late": False, "yellow_card": False,
              "red_card": False}]}},
    ]
    for item in events:
        item = {**base, **item}
        t("test-ClubEvent").put_item(Item=item)
        for user_id, entry in item["bookers"].items():
            t("test-Participation").put_item(Item=from_booker(item, user_id, entry, CREATED))
    match = {**base, **events[1], "id": "m1", "tournament_id": "ct1"}
    roster = {r["id"]: r for r in t("test-ClubRosterEntry").scan()["Items"]}
    for row in plan_lineup_rows(match, roster, "e_match", CREATED):
        t("test-Participation").put_item(Item=row)
    return db


def old_state(resource):
    events = {e["id"]: {k: e.get(k) for k in OLD_ATTRS} for e in resource.Table("test-ClubEvent").scan()["Items"]}
    rows = {r["id"]: {k: v for k, v in r.items() if k not in ("created_at", "updated_at")}
            for r in resource.Table("test-Participation").scan()["Items"]}
    return events, rows


def reverse(since, **kwargs):
    from migrations.participation_fold import reverse_fold
    kwargs.setdefault("read_lambda_env", frozen)
    kwargs.setdefault("function", "jmanage-api-prod")
    kwargs.setdefault("now", "2026-12-02T00:00:00+00:00")
    return reverse_fold.run("prod", since, **kwargs)


def test_reverse_round_trip_restores_the_old_attributes(legacy_db, tmp_path, capsys):
    original = old_state(legacy_db)
    path = decisions_file(tmp_path, {"e_match#u2": "booker"})
    assert execute(path, dry_digest(capsys, path)) == common.EXIT_OK
    assert old_state(legacy_db) != original
    for rows_only in (True, False):  # before the unfreeze, and after it with no app write since
        if not rows_only:
            assert execute(path, dry_digest(capsys, path)) == common.EXIT_OK
        assert reverse("2026-12-01T02:59:00+00:00", owner_ok=True, execute=True, rows_only=rows_only,
                       decisions_file=path) == common.EXIT_OK
        out = capsys.readouterr().out
        no_pii(out)
        assert old_state(legacy_db) == original, rows_only
    before = snapshot(legacy_db)
    assert reverse("2026-12-01T02:59:00+00:00", owner_ok=True, execute=True, decisions_file=path) == common.EXIT_OK
    assert snapshot(legacy_db) == before  # a rerun writes nothing


def test_reverse_writes_the_app_changes_since_the_unfreeze_back_into_the_maps(legacy_db, tmp_path, capsys):
    path = decisions_file(tmp_path, {"e_match#u2": "booker"})
    assert execute(path, dry_digest(capsys, path)) == common.EXIT_OK
    t = legacy_db.Table("test-Participation")
    later = "2026-12-01T05:00:00+00:00"
    t.put_item(Item={"id": "e_train#u5", "account_id": "acc1", "workspace_id": "ws1", "event_id": "e_train",
                     "user_id": "u5", "name": "Dario Paz", "rsvp": "yes", "attended": True, "updated_at": later})
    t.delete_item(Key={"id": "e_train#u3"})  # Carla withdrew
    t.update_item(Key={"id": "e_match#u2"}, UpdateExpression="SET goals = :g, updated_at = :t",
                  ExpressionAttributeValues={":g": 4, ":t": later})
    t.update_item(Key={"id": "e_match#u1"}, UpdateExpression="SET goals = :g",  # no stamp: still an app write
                  ExpressionAttributeValues={":g": 9})
    assert reverse("2026-12-01T04:00:00+00:00", owner_ok=True, decisions_file=path) == common.EXIT_OK
    out = capsys.readouterr().out
    assert "[DRY RUN]" in out and "changed_before_since: 1" in out and "e_match#u1" in out
    assert reverse("2026-12-01T04:00:00+00:00", owner_ok=True, execute=True, decisions_file=path) == common.EXIT_OK
    events = {e["id"]: e for e in legacy_db.Table("test-ClubEvent").scan()["Items"]}
    train, match = events["e_train"], events["e_match"]
    assert train["participants"] == {"u1": "Ana Pérez", "u5": "Dario Paz"}
    assert train["bookers"]["u5"]["approved"] is True and train["bookers"]["u5"]["id"] == "u5"
    assert match["bookers"]["u2"]["goals"] == 4 and match["bookers"]["u2"]["id"] == "Beto Gómez"  # extra keys kept
    assert [e["goals"] for e in match["lineup"]["entries"]] == [9, 4, 0]
    assert match["bookers"]["u1"]["goals"] == 9  # never lost
    assert "lineup_saved_at" not in match
    rows = rows_by_id(legacy_db)
    assert "e_train#u5" in rows and "e_train#u3" not in rows and rows["lineup#m1#r2"]["goals"] == 4
    assert not any(r.get("rsvp") for r in rows.values())


def test_reverse_round_trip_on_a_dirty_state_documents_what_it_cannot_restore(fold_db, tmp_path, capsys):
    """The P0 fixture as stored: an orphan row (gone#u1), a non-dict attendance entry, an orphan lineup entry,
    minimal old lineup# rows, plus a sign-up name that differs from the attendance name, a drifted attendance row
    and a stale row. The frozen rollback (--rows-only) gives the maps back exactly. The rows come back in the old
    layout rebuilt FROM THE MAPS: the fold's deletes of the orphan and stale rows are not restored (only the step 1
    export holds them), a drifted row reads as its map (the maps win), and the lineup# rows are rebuilt in the old
    mirror's full shape for every entry with a roster entry (also an orphan one, as the old mirror did)."""
    t = fold_db.Table
    t("test-ClubEvent").update_item(Key={"id": "e_both"}, UpdateExpression="SET participants.#u = :n",
                                    ExpressionAttributeNames={"#u": "u1"}, ExpressionAttributeValues={":n": "Ana P."})
    t("test-Participation").update_item(Key={"id": "e_withdrawn#u2"}, UpdateExpression="SET goals = :g",
                                        ExpressionAttributeValues={":g": 5})
    t("test-Participation").put_item(Item={"id": "e_both#u9", "account_id": "acc1", "event_id": "e_both",
                                           "user_id": "u9", "attended": True})
    original_events, original_rows = old_state(fold_db)
    path = decisions_file(tmp_path, {"e_match#u2": "booker"})
    digest = dry_digest(capsys, path)
    assert execute(path, digest) == common.EXIT_OK
    assert reverse("2026-12-01T02:59:00+00:00", owner_ok=True, execute=True, rows_only=True,
                   decisions_file=path) == common.EXIT_OK
    no_pii(capsys.readouterr().out)
    events, rows = old_state(fold_db)
    assert {k: {m: v for m, v in e.items() if m != "lineup_saved_at"} for k, e in events.items()} == \
        {k: {m: v for m, v in e.items() if m != "lineup_saved_at"} for k, e in original_events.items()}
    assert all(e["lineup_saved_at"] is None for e in events.values())
    assert events["e_both"]["participants"]["u1"] == "Ana P." and events["e_bad"]["bookers"]["u4"] == "garbage"
    not_restored = {"gone#u1", "e_both#u9"}
    assert not_restored <= set(original_rows) and not not_restored & set(rows)
    assert original_rows["e_withdrawn#u2"]["goals"] == 5 and rows["e_withdrawn#u2"]["goals"] == 2
    lineup_rows = {rid for rid in rows if rid.startswith("lineup#")}
    assert lineup_rows == {"lineup#m1#r1", "lineup#m1#r2", "lineup#m1#r3", "lineup#m1#r4", "lineup#m1#rx"}
    assert rows["lineup#m1#r2"]["source"] == "lineup" and rows["lineup#m1#r2"]["mvp"] is True
    same = set(original_rows) - not_restored - lineup_rows - {"e_withdrawn#u2"}
    assert {rid: rows[rid] for rid in same} == {rid: original_rows[rid] for rid in same}
    assert set(rows) - lineup_rows == set(original_rows) - not_restored - lineup_rows


def test_reverse_guards(legacy_db, capsys):
    before = snapshot(legacy_db)
    assert reverse("2026-12-01T00:00:00+00:00", owner_ok=False) == common.EXIT_ENV
    assert reverse("yesterday", owner_ok=True) == common.EXIT_ENV
    assert reverse("2026-12-01T00:00:00+00:00", owner_ok=True, execute=True,
                   read_lambda_env=lambda f: {**FROZEN, "EVENT_WRITES": ""}) == common.EXIT_NOT_FROZEN
    legacy_db.meta.client.update_continuous_backups(
        TableName="test-ClubEvent", PointInTimeRecoverySpecification={"PointInTimeRecoveryEnabled": False})
    assert reverse("2026-12-01T00:00:00+00:00", owner_ok=True) == common.EXIT_PITR
    assert snapshot(legacy_db) == before


# ── a half-done rollback, then its rerun: no person or call-up is lost from the maps ──

def _match_with_two_call_ups(db):
    """The reviewer's repro: u1 signed up with attendance and call-up r1, u2 called up only (r2)."""
    t = db.Table
    db.Table("test-ClubEvent").delete_item(Key={"id": "e1"})
    db.Table("test-Participation").delete_item(Key={"id": "gone#u1"})
    t("test-ClubRosterEntry").put_item(Item={"id": "r2", "account_id": "acc1", "tournament_id": "ct1",
                                             "user_id": "u2"})
    t("test-ClubEvent").put_item(Item={
        "id": "e", "account_id": "acc1", "workspace_id": "ws1", "has_details": True, "competition_id": "ct1",
        "club_match_id": "m", "participants": {"u1": "Ana Pérez"}, "bookers": {"u1": attendance("Ana Pérez")},
        "lineup": {"saved_at": "S", "entries": [
            {"roster_entry_id": "r1", "called_up": True, "status": "titular"},
            {"roster_entry_id": "r2", "called_up": True, "status": "suplente"}]}})
    return db


def _maps(db):
    item = db.Table("test-ClubEvent").get_item(Key={"id": "e"})["Item"]
    return item["participants"], sorted(e["roster_entry_id"] for e in item["lineup"]["entries"]), item


@pytest.mark.parametrize("fail_at", ["row put", "event write"])
def test_a_half_done_default_reverse_and_its_rerun_lose_nobody(db, tmp_path, capsys, monkeypatch, fail_at):
    _match_with_two_call_ups(db)
    path = decisions_file(tmp_path, {})
    assert execute(path, dry_digest(capsys, path)) == common.EXIT_OK
    real_table = common.thread_table

    class Flaky:
        def __init__(self, table):
            self._table = table

        def put_item(self, **kwargs):
            if fail_at == "row put" and kwargs["Item"]["id"] == "lineup#m#r2":
                raise RuntimeError("network down")
            return self._table.put_item(**kwargs)

        def update_item(self, **kwargs):
            if fail_at == "event write" and kwargs["Key"]["id"] == "e":
                raise RuntimeError("network down")
            return self._table.update_item(**kwargs)

        def __getattr__(self, name):
            return getattr(self._table, name)

    monkeypatch.setattr(common, "thread_table", lambda name: Flaky(real_table(name)))
    since = "2026-12-01T04:00:00+00:00"
    assert reverse(since, owner_ok=True, execute=True, decisions_file=path) == common.EXIT_DRIFT
    out = capsys.readouterr().out
    if fail_at == "event write":
        assert "STOPPED before the rows" in out
        assert any(r.get("rsvp") for r in rows_by_id(db).values())  # no row was touched
    else:
        assert "INCOMPLETE" in out and "rows error: 1" in out
    monkeypatch.setattr(common, "thread_table", real_table)
    assert reverse(since, owner_ok=True, execute=True, decisions_file=path) == common.EXIT_OK
    participants, entries, item = _maps(db)
    assert participants == {"u1": "Ana Pérez"} and entries == ["r1", "r2"] and "u1" in item["bookers"]
    assert "lineup_saved_at" not in item
    assert {rid for rid in rows_by_id(db)} == {"e#u1", "lineup#m#r1", "lineup#m#r2"}
    before = snapshot(db)
    assert reverse(since, owner_ok=True, execute=True, decisions_file=path) == common.EXIT_OK
    assert snapshot(db) == before


def test_rows_only_refuses_to_overwrite_an_app_write(legacy_db, tmp_path, capsys):
    path = decisions_file(tmp_path, {"e_match#u2": "booker"})
    assert execute(path, dry_digest(capsys, path)) == common.EXIT_OK
    legacy_db.Table("test-Participation").update_item(
        Key={"id": "e_match#u2"}, UpdateExpression="SET goals = :g, updated_at = :t",
        ExpressionAttributeValues={":g": 4, ":t": "2026-12-01T05:00:00+00:00"})
    before = snapshot(legacy_db)
    assert reverse("2026-12-01T02:59:00+00:00", owner_ok=True, execute=True, rows_only=True,
                   decisions_file=path) == common.EXIT_DRIFT
    out = capsys.readouterr().out
    assert "app_written_rows: 1" in out and "e_match#u2" in out and "ABORT" in out
    assert snapshot(legacy_db) == before
    assert reverse("2026-12-01T02:59:00+00:00", owner_ok=True, execute=True, rows_only=True,
                   discard_app_writes=True, decisions_file=path) == common.EXIT_OK
    assert rows_by_id(legacy_db)["e_match#u2"]["goals"] == 0


def test_reverse_refuses_maps_holding_a_dynamodb_set():
    from migrations.participation_fold import reverse_model
    item = {"id": "e", "account_id": "acc1", "participants": {"u1": "Ana"}, "bookers": {"u1": {"tags": {"a", "b"}}}}
    with pytest.raises(ValueError, match="DynamoDB set"):
        reverse_model.build([item], {}, [], {}, "2026-12-01T00:00:00+00:00", "now")


def _half_done_reverse(db, tmp_path, capsys, monkeypatch, since="2026-12-01T04:00:00+00:00"):
    """The third review's probe: a default-mode reverse that fails on one row put (lineup#m#r2)."""
    _match_with_two_call_ups(db)
    path = decisions_file(tmp_path, {})
    assert execute(path, dry_digest(capsys, path)) == common.EXIT_OK
    real = common.thread_table

    class Flaky:
        def __init__(self, table):
            self._table = table

        def put_item(self, **kwargs):
            if kwargs["Item"]["id"] == "lineup#m#r2":
                raise RuntimeError("down")
            return self._table.put_item(**kwargs)

        def __getattr__(self, name):
            return getattr(self._table, name)

    monkeypatch.setattr(common, "thread_table", lambda name: Flaky(real(name)))
    assert reverse(since, owner_ok=True, execute=True, decisions_file=path) == common.EXIT_DRIFT
    monkeypatch.setattr(common, "thread_table", real)
    capsys.readouterr()
    return path


def test_a_rerun_with_another_since_is_refused_before_any_write(db, tmp_path, capsys, monkeypatch):
    path = _half_done_reverse(db, tmp_path, capsys, monkeypatch)
    before = snapshot(db)
    for execute_it in (False, True):  # the dry run shows the refusal too
        assert reverse("2026-12-01T04:01:00+00:00", owner_ok=True, execute=execute_it,
                       decisions_file=path) == common.EXIT_ENV
        out = capsys.readouterr().out
        assert "1 events carry the mark" in out and "2026-12-01T04:00:00+00:00" in out
    assert snapshot(db) == before
    participants, entries, _ = _maps(db)
    assert participants == {"u1": "Ana Pérez"} and entries == ["r1", "r2"]
    assert reverse("2026-12-01T04:00:00+00:00", owner_ok=True, execute=True, decisions_file=path) == common.EXIT_OK


def test_a_rerun_refuses_rows_written_after_the_half_done_run(db, tmp_path, capsys, monkeypatch):
    path = _half_done_reverse(db, tmp_path, capsys, monkeypatch)
    db.Table("test-Participation").update_item(  # P1 served a write while the rollback was half done
        Key={"id": "e#u1"}, UpdateExpression="SET goals = :g, updated_at = :t",
        ExpressionAttributeValues={":g": 3, ":t": "2026-12-02T01:00:00+00:00"})
    before = snapshot(db)
    assert reverse("2026-12-01T04:00:00+00:00", owner_ok=True, execute=True, decisions_file=path) == common.EXIT_DRIFT
    out = capsys.readouterr().out
    assert "app_written_after_partial: 1" in out and "e#u1" in out and snapshot(db) == before
    assert reverse("2026-12-01T04:00:00+00:00", owner_ok=True, execute=True, decisions_file=path,
                   discard_app_writes=True) == common.EXIT_OK


def test_rows_only_refuses_an_app_delete(legacy_db, tmp_path, capsys):
    path = decisions_file(tmp_path, {"e_match#u2": "booker"})
    assert execute(path, dry_digest(capsys, path)) == common.EXIT_OK
    legacy_db.Table("test-Participation").delete_item(Key={"id": "e_train#u2"})
    before = snapshot(legacy_db)
    assert reverse("2026-12-01T02:59:00+00:00", owner_ok=True, execute=True, rows_only=True,
                   decisions_file=path) == common.EXIT_DRIFT
    assert "e_train#u2 (gone)" in capsys.readouterr().out and snapshot(legacy_db) == before


def test_a_re_fold_after_a_rollback_clears_its_marks(legacy_db, tmp_path, capsys):
    path = decisions_file(tmp_path, {"e_match#u2": "booker"})
    assert execute(path, dry_digest(capsys, path)) == common.EXIT_OK
    assert reverse("2026-12-01T02:59:00+00:00", owner_ok=True, execute=True, rows_only=True,
                   decisions_file=path) == common.EXIT_OK
    marked = legacy_db.Table("test-ClubEvent").get_item(Key={"id": "e_train"})["Item"]
    assert marked["participation_reversed_since"] and marked["participation_reversed_at"]
    capsys.readouterr()
    assert reconcile(decisions_file=path) == common.EXIT_DRIFT
    assert "marks_removed: 2" in capsys.readouterr().out
    assert execute(path, dry_digest(capsys, path)) == common.EXIT_OK
    assert reconcile(decisions_file=path) == common.EXIT_OK  # marks_removed: 0
    for item in legacy_db.Table("test-ClubEvent").scan()["Items"]:
        assert "participation_reversed_since" not in item and "participation_reversed_at" not in item
    assert reverse("2026-12-01T05:00:00+00:00", owner_ok=True, decisions_file=path) == common.EXIT_OK  # no mark left


@pytest.mark.parametrize("rows_only", [False, True])
def test_a_half_done_rollback_rerun_later_then_checked_later_still_passes(db, tmp_path, capsys, monkeypatch,
                                                                          rows_only):
    """Each run has a later clock (the fourth review's probe): the rerun's own row puts are not app writes, so the
    runbook's closing dry run lists nothing and exits 0, in both modes."""
    _match_with_two_call_ups(db)
    path = decisions_file(tmp_path, {})
    assert execute(path, dry_digest(capsys, path)) == common.EXIT_OK
    real = common.thread_table

    class Flaky:
        def __init__(self, table):
            self._table = table

        def put_item(self, **kwargs):
            if kwargs["Item"]["id"] == "lineup#m#r2":
                raise RuntimeError("down")
            return self._table.put_item(**kwargs)

        def __getattr__(self, name):
            return getattr(self._table, name)

    since = "2026-12-01T04:00:00+00:00"
    monkeypatch.setattr(common, "thread_table", lambda name: Flaky(real(name)))
    assert reverse(since, owner_ok=True, execute=True, rows_only=rows_only, decisions_file=path,
                   now="2026-12-02T00:00:00+00:00") == common.EXIT_DRIFT
    monkeypatch.setattr(common, "thread_table", real)
    assert reverse(since, owner_ok=True, execute=True, rows_only=rows_only, decisions_file=path,
                   now="2026-12-02T00:05:00+00:00") == common.EXIT_OK
    capsys.readouterr()
    assert reverse(since, owner_ok=True, rows_only=rows_only, decisions_file=path,
                   now="2026-12-02T00:10:00+00:00") == common.EXIT_OK
    out = capsys.readouterr().out
    for line in ("events to write: 0", "old-layout rows to put: 0", "rows to delete: 0",
                 "app_written_after_partial: 0"):
        assert line in out, line
    participants, entries, _ = _maps(db)
    assert participants == {"u1": "Ana Pérez"} and entries == ["r1", "r2"]
    db.Table("test-Participation").update_item(  # a REAL app write after the rollback is still refused
        Key={"id": "e#u1"}, UpdateExpression="SET goals = :g, updated_at = :t",
        ExpressionAttributeValues={":g": 3, ":t": "2026-12-02T00:20:00+00:00"})
    assert reverse(since, owner_ok=True, rows_only=rows_only, decisions_file=path,
                   now="2026-12-02T00:30:00+00:00") == common.EXIT_DRIFT


def test_a_withdrawal_between_the_runs_is_refused(db, tmp_path, capsys, monkeypatch):
    path = _half_done_reverse(db, tmp_path, capsys, monkeypatch)
    db.Table("test-Participation").delete_item(Key={"id": "e#u1"})  # the API deleted the attendance row
    before = snapshot(db)
    assert reverse("2026-12-01T04:00:00+00:00", owner_ok=True, execute=True, decisions_file=path,
                   now="2026-12-02T00:05:00+00:00") == common.EXIT_DRIFT
    assert "e#u1 (gone)" in capsys.readouterr().out and snapshot(db) == before

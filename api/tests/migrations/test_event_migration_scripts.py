"""The event migration scripts on moto (no AWS): environment and PITR guards, dry run, create-only copy, the delta
refresh rules, the reconcile, the export, the rollback copy and the merge."""
import gzip
import hashlib
import json

import pytest

from migrations.event_migration import (
    export_tables, merge_events, migrate_events, reconcile_event_migration, reverse_events,
)
from migrations.event_migration.legacy_model import invert
from tests.finance.conftest import TABLES, finance_db  # noqa: F401

NOW = "2026-12-01T03:00:00+00:00"
LATER = "2026-12-01T04:00:00+00:00"


def enable_pitr(resource, labels=None):
    client = resource.meta.client
    for construct in labels or TABLES:
        client.update_continuous_backups(TableName=f"test-{construct}",
                                         PointInTimeRecoverySpecification={"PointInTimeRecoveryEnabled": True})


@pytest.fixture
def db(finance_db, monkeypatch):  # noqa: F811
    enable_pitr(finance_db)
    t = finance_db.Table
    t("test-Calendar").put_item(Item={"id": "c1", "account_id": "acc1", "title": "vs Rojos", "category": "match",
                                      "event_start": 1764000000000, "event_end": 1764007200000, "user_group": "ws1",
                                      "tour_id": "t1", "club_match_id": "m1", "participants": {"u1": "Ana"},
                                      "create_tour": True})
    t("test-Tour").put_item(Item={"id": "t1", "account_id": "acc1", "tour_name": "vs Rojos", "event_type": "match",
                                  "calendar_event_id": "c1", "user_group": "ws1",
                                  "available": {"startDate": 1764000000000, "endDate": 1764007200000},
                                  "bookers": {"u1": {"id": "u1", "goals": 1}}, "scores": {"home": 2, "away": 1}})
    t("test-Tour").put_item(Item={"id": "t2", "account_id": "acc1", "tour_name": "Amistoso", "event_type": "match",
                                  "user_group": "ws1", "available": {"startDate": 1764100000000}})
    t("test-ClubMatch").put_item(Item={"id": "m1", "account_id": "acc1", "workspace_id": "ws1",
                                       "tournament_id": "ct1", "date": "2025-11-24", "rival": "vs Rojos",
                                       "calendar_event_id": "c1"})
    t("test-ClubMatch").put_item(Item={"id": "m2", "account_id": "acc1", "workspace_id": "ws1",
                                       "tournament_id": "ct1", "date": "2026-12-15", "rival": "Azules"})
    t("test-Calendar").put_item(Item={"id": "c3", "account_id": "acc1", "title": "Sin fecha", "category": "money",
                                      "event_start": "garbage", "user_group": "ws1"})
    return finance_db


def club_events(db):
    return {i["id"]: i for i in db.Table("test-ClubEvent").scan()["Items"]}


def frozen(_function):
    """The API Lambda's env (read-only get_function_configuration in production)."""
    return {"EVENT_WRITES": "frozen", "CLUB_EVENT_TABLE_NAME": "test-ClubEvent"}


# ── guards ──

def test_mixed_or_mismatched_environments_exit_2(db, monkeypatch, capsys):
    assert migrate_events.run("dev") == 2  # prod-like names with --env dev
    monkeypatch.setenv("TOUR_TABLE_NAME", "JmanageInfraStack-dev-Tour")
    assert migrate_events.run("prod") == 2
    assert reconcile_event_migration.run("prod") == 2
    assert export_tables.run("prod", "/tmp/never-written") == 2
    assert "mix dev and prod" in capsys.readouterr().out
    assert club_events(db) == {}


def test_pitr_disabled_exits_3_before_reading(finance_db, monkeypatch, tmp_path):  # noqa: F811
    enable_pitr(finance_db, [c for c in TABLES if c != "Tour"])
    assert migrate_events.run("prod", execute=True) == 3
    assert export_tables.run("prod", str(tmp_path)) == 3
    assert club_events(finance_db) == {} and list(tmp_path.iterdir()) == []


# ── copy ──

def test_dry_run_reports_and_writes_nothing(db, capsys):
    assert migrate_events.run("prod", now=NOW) == 0
    out = capsys.readouterr().out
    assert "calendar: 2" in out and "detail_only: 1" in out and "match_only: 1" in out
    assert "no_start: 1" in out and "cal_c3" in out
    # cm_m2 (2026-12-15) is in the future of NOW: a match-only event, no details (no bookers until it is put on the
    # calendar); the owner sees how many there are.
    assert "match_only with a future start (no details until put on the calendar): 1" in out
    assert "vs Rojos" not in out  # ids and field names only, never values
    assert club_events(db) == {}


def test_execute_is_create_only_and_a_rerun_creates_nothing(db, capsys):
    assert migrate_events.run("prod", execute=True, now=NOW) == 0
    stored = club_events(db)
    assert sorted(stored) == ["cal_c3", "cm_m2", "t1", "t2"]
    assert stored["t1"]["calendar_event_id"] == "c1" and stored["t1"]["club_match_id"] == "m1"
    assert stored["t1"]["migrated_at"] == NOW and len(stored["t1"]["migration_digest"]) == 64
    db.Table("test-ClubEvent").update_item(Key={"id": "t2"}, UpdateExpression="SET title = :t",
                                           ExpressionAttributeValues={":t": "kept"})
    capsys.readouterr()
    assert migrate_events.run("prod", execute=True, now=LATER) == 0
    assert "created 0" in capsys.readouterr().out
    assert club_events(db)["t2"]["title"] == "kept"


def test_the_copy_never_writes_the_old_tables(db):
    before = {c: db.Table(f"test-{c}").scan()["Items"] for c in ("Calendar", "Tour", "ClubMatch")}
    migrate_events.run("prod", execute=True, now=NOW)
    assert {c: db.Table(f"test-{c}").scan()["Items"] for c in ("Calendar", "Tour", "ClubMatch")} == before


# ── refresh ──

def test_refresh_needs_the_freeze(db, capsys):
    on = {"EVENT_WRITES": "on", "CLUB_EVENT_TABLE_NAME": "test-ClubEvent"}
    assert migrate_events.run("prod", execute=True, refresh=True, read_lambda_env=lambda f: on) == 4
    assert migrate_events.run("prod", execute=True, refresh=True, read_lambda_env=lambda f: {}) == 4
    assert club_events(db) == {}


def test_refresh_refuses_a_lambda_that_serves_another_club_event_table(db, capsys):
    other = {"EVENT_WRITES": "frozen", "CLUB_EVENT_TABLE_NAME": "JmanageInfraStack-ClubEventXYZ"}
    assert migrate_events.run("prod", execute=True, refresh=True, read_lambda_env=lambda f: other) == 2
    assert "serves another ClubEvent table" in capsys.readouterr().out and club_events(db) == {}


def test_refresh_without_execute_previews_the_plan_and_writes_nothing(db, capsys):
    migrate_events.run("prod", execute=True, now=NOW)
    db.Table("test-Tour").update_item(Key={"id": "t2"}, UpdateExpression="SET tour_name = :n",
                                      ExpressionAttributeValues={":n": "Amistoso 2"})
    before = club_events(db)
    capsys.readouterr()
    assert migrate_events.run("prod", refresh=True, now=LATER) == 0
    out = capsys.readouterr().out
    assert "refresh plan" in out and "overwrite: 1" in out and "t2" in out and "[DRY RUN]" in out
    assert club_events(db) == before


def legacy_ids_are_unique(db):
    items = list(club_events(db).values())
    for key in ("calendar_event_id", "club_match_id"):
        values = [i[key] for i in items if i.get(key)]
        assert len(values) == len(set(values)), key


def test_refresh_replaces_a_calendar_only_copy_that_gained_a_tour(db, capsys):
    """(a) Old code paired a new tour with a calendar-only event between the copy and the refresh."""
    migrate_events.run("prod", execute=True, now=NOW)
    db.Table("test-Calendar").update_item(Key={"id": "c3"}, UpdateExpression="SET tour_id = :t",
                                          ExpressionAttributeValues={":t": "t7"})
    db.Table("test-Tour").put_item(Item={"id": "t7", "account_id": "acc1", "tour_name": "Sin fecha",
                                         "event_type": "money", "calendar_event_id": "c3", "user_group": "ws1"})
    capsys.readouterr()
    assert migrate_events.run("prod", refresh=True, now=LATER) == 0
    out = capsys.readouterr().out
    assert "delete_stale: 1" in out and "cal_c3" in out and "t7" in out
    assert migrate_events.run("prod", execute=True, refresh=True, read_lambda_env=frozen, now=LATER) == 0
    stored = club_events(db)
    assert "t7" in stored and "cal_c3" not in stored and stored["t7"]["calendar_event_id"] == "c3"
    legacy_ids_are_unique(db)


def test_refresh_replaces_a_match_only_copy_when_old_code_put_the_match_on_the_calendar(db):
    """(b) The old code created calendar C + tour T linked to match M while cm_M was already copied."""
    migrate_events.run("prod", execute=True, now=NOW)
    t = db.Table
    t("test-Calendar").put_item(Item={"id": "c8", "account_id": "acc1", "title": "vs Azules", "category": "match",
                                      "event_start": 1764100000000, "user_group": "ws1", "tour_id": "t8",
                                      "club_match_id": "m2"})
    t("test-Tour").put_item(Item={"id": "t8", "account_id": "acc1", "tour_name": "vs Azules", "event_type": "match",
                                  "calendar_event_id": "c8", "user_group": "ws1"})
    t("test-ClubMatch").update_item(Key={"id": "m2"}, UpdateExpression="SET calendar_event_id = :c",
                                    ExpressionAttributeValues={":c": "c8"})
    assert migrate_events.run("prod", execute=True, refresh=True, read_lambda_env=frozen, now=LATER) == 0
    stored = club_events(db)
    assert "cm_m2" not in stored and stored["t8"]["club_match_id"] == "m2" and stored["t8"]["has_details"] is True
    legacy_ids_are_unique(db)


def test_refresh_replaces_a_copy_whose_tour_was_deleted(db):
    """(c) The old code deleted tour t1: its calendar c1 (and match m1) become the calendar-only event cal_c1."""
    migrate_events.run("prod", execute=True, now=NOW)
    db.Table("test-Tour").delete_item(Key={"id": "t1"})
    assert migrate_events.run("prod", execute=True, refresh=True, read_lambda_env=frozen, now=LATER) == 0
    stored = club_events(db)
    assert "t1" not in stored and stored["cal_c1"]["calendar_event_id"] == "c1"
    assert stored["cal_c1"]["club_match_id"] == "m1" and stored["cal_c1"]["has_details"] is False
    legacy_ids_are_unique(db)


def test_an_overwrite_that_takes_a_legacy_id_from_a_stale_copy_leaves_one_item_per_id(db):
    """Stored t2 (detail-only) gains match m2 through a new calendar event; cm_m2 was copied: one item per id."""
    migrate_events.run("prod", execute=True, now=NOW)
    t = db.Table
    t("test-Calendar").put_item(Item={"id": "c9", "account_id": "acc1", "title": "Amistoso", "category": "match",
                                      "event_start": 1764100000000, "user_group": "ws1", "tour_id": "t2",
                                      "club_match_id": "m2"})
    t("test-Tour").update_item(Key={"id": "t2"}, UpdateExpression="SET calendar_event_id = :c",
                               ExpressionAttributeValues={":c": "c9"})
    t("test-ClubMatch").update_item(Key={"id": "m2"}, UpdateExpression="SET calendar_event_id = :c",
                                    ExpressionAttributeValues={":c": "c9"})
    assert migrate_events.run("prod", execute=True, refresh=True, read_lambda_env=frozen, now=LATER) == 0
    stored = club_events(db)
    assert "cm_m2" not in stored and stored["t2"]["club_match_id"] == "m2"
    legacy_ids_are_unique(db)


def test_a_stale_copy_written_by_the_app_or_with_an_unclaimed_live_id_stays_a_conflict(db, capsys):
    migrate_events.run("prod", execute=True, now=NOW)
    db.Table("test-Calendar").update_item(Key={"id": "c3"}, UpdateExpression="SET tour_id = :t",
                                          ExpressionAttributeValues={":t": "t7"})
    db.Table("test-Tour").put_item(Item={"id": "t7", "account_id": "acc1", "tour_name": "Sin fecha",
                                         "event_type": "money", "calendar_event_id": "c3", "user_group": "ws1"})
    db.Table("test-ClubEvent").update_item(Key={"id": "cal_c3"}, UpdateExpression="SET app_written_at = :w",
                                           ExpressionAttributeValues={":w": LATER})
    capsys.readouterr()
    assert migrate_events.run("prod", execute=True, refresh=True, read_lambda_env=frozen, now=LATER) == 1
    stored = club_events(db)
    assert "cal_c3" in stored and "t7" not in stored
    assert "cal_c3" in capsys.readouterr().out


def test_missing_accounts_duplicates_and_malformed_values_are_reported_not_raised(db, capsys):
    db.Table("test-Tour").put_item(Item={"id": "t-noacc", "tour_name": "x"})
    db.Table("test-Tour").put_item(Item={"id": "cal_c9", "account_id": "acc1", "tour_name": "dup"})
    db.Table("test-Calendar").put_item(Item={"id": "c9", "account_id": "acc1", "title": "dup", "user_group": "ws1"})
    db.Table("test-Tour").put_item(Item={"id": "t-bad", "account_id": "acc1", "tour_name": "x",
                                         "bookers": "oops", "images": "a.jpg", "created_at": 5})
    assert migrate_events.run("prod", now=NOW) == 0
    out = capsys.readouterr().out
    assert "no_account: 1" in out and "t-noacc" in out
    assert "duplicate_id: 1" in out and "cal_c9" in out
    assert "tour.bookers" in out and "tour.images" in out and "tour.created_at" in out and "t-bad" in out
    assert migrate_events.run("prod", execute=True, now=NOW) == 0
    assert "t-noacc" not in club_events(db)


def test_refresh_rules(db):
    migrate_events.run("prod", execute=True, now=NOW)
    t = db.Table
    # changed source, no app write -> overwritten
    t("test-Tour").update_item(Key={"id": "t2"}, UpdateExpression="SET tour_name = :n",
                               ExpressionAttributeValues={":n": "Amistoso 2"})
    # source gone, no app write -> deleted
    t("test-ClubMatch").delete_item(Key={"id": "m2"})
    # a brand new source -> created
    t("test-Tour").put_item(Item={"id": "t9", "account_id": "acc1", "tour_name": "Nuevo", "event_type": "training",
                                  "user_group": "ws1"})
    # an app-created event (no digest) -> never touched
    t("test-ClubEvent").put_item(Item={"id": "app1", "account_id": "acc1", "title": "app", "app_written_at": NOW})
    unchanged = club_events(db)["t1"]
    assert migrate_events.run("prod", execute=True, refresh=True, read_lambda_env=frozen, now=LATER) == 0
    stored = club_events(db)
    assert stored["t1"] == unchanged
    assert stored["t2"]["title"] == "Amistoso 2" and stored["t2"]["migrated_at"] == LATER
    assert "cm_m2" not in stored and "t9" in stored and stored["app1"]["title"] == "app"


def test_refresh_reports_app_written_events_as_conflicts(db, capsys):
    migrate_events.run("prod", execute=True, now=NOW)
    db.Table("test-ClubEvent").update_item(Key={"id": "t2"}, UpdateExpression="SET app_written_at = :w, title = :t",
                                           ExpressionAttributeValues={":w": LATER, ":t": "app"})
    db.Table("test-Tour").update_item(Key={"id": "t2"}, UpdateExpression="SET tour_name = :n",
                                      ExpressionAttributeValues={":n": "old code wrote this"})
    db.Table("test-ClubEvent").update_item(Key={"id": "cm_m2"}, UpdateExpression="SET app_written_at = :w",
                                           ExpressionAttributeValues={":w": LATER})
    db.Table("test-ClubMatch").delete_item(Key={"id": "m2"})
    capsys.readouterr()
    assert migrate_events.run("prod", execute=True, refresh=True, read_lambda_env=frozen, now=LATER) == 1
    out = capsys.readouterr().out
    assert "conflict: 2" in out and "t2" in out and "cm_m2" in out
    stored = club_events(db)
    assert stored["t2"]["title"] == "app" and "cm_m2" in stored


# ── reconcile ──

def test_reconcile_is_clean_after_the_copy_and_ignores_app_writes(db, capsys):
    migrate_events.run("prod", execute=True, now=NOW)
    assert reconcile_event_migration.run("prod") == 0
    db.Table("test-ClubEvent").update_item(Key={"id": "t1"}, UpdateExpression="SET title = :t, app_written_at = :w",
                                           ExpressionAttributeValues={":t": "app", ":w": LATER})
    db.Table("test-ClubEvent").put_item(Item={"id": "app1", "account_id": "acc1", "title": "x"})
    assert reconcile_event_migration.run("prod") == 0
    db.Table("test-Tour").update_item(Key={"id": "t2"}, UpdateExpression="SET tour_name = :n",
                                      ExpressionAttributeValues={":n": "valor-secreto"})
    db.Table("test-ClubEvent").delete_item(Key={"id": "cm_m2"})
    capsys.readouterr()
    assert reconcile_event_migration.run("prod") == 1
    out = capsys.readouterr().out
    assert "t2 fields=" in out and "'title'" in out and "cm_m2" in out and "valor-secreto" not in out


# ── export ──

def test_export_backs_up_and_writes_dynamodb_json_with_a_manifest(db, tmp_path):
    from datetime import datetime, timezone
    assert export_tables.run("prod", str(tmp_path), now=datetime(2026, 12, 1, tzinfo=timezone.utc)) == 0
    folder = tmp_path / "prod-20261201T000000Z"
    manifest = json.loads((folder / "manifest.json").read_text())
    assert set(manifest["tables"]) == set(export_tables.common.EXPORT_TABLES)
    tour = manifest["tables"]["Tour"]
    assert tour["items"] == 2 and tour["backup_arn"]
    assert hashlib.sha256((folder / "Tour.jsonl.gz").read_bytes()).hexdigest() == tour["sha256"]
    lines = gzip.open(folder / "Tour.jsonl.gz", "rt").read().splitlines()
    assert {json.loads(line)["id"]["S"] for line in lines} == {"t1", "t2"}
    assert db.Table("test-Tour").scan()["Count"] == 2  # read-only


# ── rollback copy and merge ──

def test_reverse_needs_the_owner_and_writes_the_inverted_items(db, capsys):
    migrate_events.run("prod", execute=True, now=NOW)
    db.Table("test-ClubEvent").update_item(Key={"id": "t2"}, UpdateExpression="SET title = :t, app_written_at = :w",
                                           ExpressionAttributeValues={":t": "renamed in the app", ":w": LATER})
    assert reverse_events.run("prod", NOW, owner_ok=False, execute=True) == 2
    assert reverse_events.run("prod", NOW, owner_ok=True) == 0
    assert db.Table("test-Tour").get_item(Key={"id": "t2"})["Item"]["tour_name"] == "Amistoso"  # dry run
    assert reverse_events.run("prod", NOW, owner_ok=True, execute=True) == 0
    tour = db.Table("test-Tour").get_item(Key={"id": "t2"})["Item"]
    assert tour == invert(club_events(db)["t2"]).tour and tour["tour_name"] == "renamed in the app"
    assert db.Table("test-Tour").get_item(Key={"id": "t1"})["Item"]["tour_name"] == "vs Rojos"  # not app-written


def test_merge_needs_the_owner_and_repoints_the_rows(db):
    migrate_events.run("prod", execute=True, now=NOW)
    parts = db.Table("test-Participation")
    parts.put_item(Item={"id": "t2#u2", "account_id": "acc1", "event_id": "t2", "user_id": "u2", "goals": 3})
    db.Table("test-ClubEvent").update_item(Key={"id": "t2"}, UpdateExpression="SET bookers = :b",
                                           ExpressionAttributeValues={":b": {"u2": {"id": "u2", "goals": 3}}})
    assert merge_events.run("prod", "t1", "t2", owner_ok=False, execute=True) == 2
    assert merge_events.run("prod", "t1", "t2", owner_ok=True, now=LATER) == 0 and "t2" in club_events(db)
    assert merge_events.run("prod", "t1", "t2", owner_ok=True, execute=True, now=LATER) == 0
    stored = club_events(db)
    assert "t2" not in stored and set(stored["t1"]["bookers"]) == {"u1", "u2"}
    assert stored["t1"]["app_written_at"] == LATER
    ids = {i["id"]: i for i in parts.scan()["Items"]}
    assert "t2#u2" not in ids and ids["t1#u2"]["event_id"] == "t1"
    assert merge_events.run("prod", "t1", "cm_m2", owner_ok=True, execute=True) == 2  # two matches: by hand


def test_merge_of_a_tour_only_and_a_calendar_only_pair_keeps_every_useful_field(db, capsys):
    """The one-sided pointer case: tour t5 and calendar c5 meant to be one event, copied as t5 and cal_c5."""
    db.Table("test-Tour").put_item(Item={"id": "t5", "account_id": "acc1", "tour_name": "Detalle", "event_type": "training",
                                         "user_group": "ws1", "available": {"startDate": 1764100000000},
                                         "bookers": {"u1": {"id": "u1", "goals": 1}}, "scores": {"home": 1, "away": 0}})
    db.Table("test-Calendar").put_item(Item={"id": "c5", "account_id": "acc1", "title": "Entreno", "category": "training",
                                             "event_start": 1764200000000, "event_end": 1764203600000, "all_day": False,
                                             "user_group": "ws1", "description": "Traer peto", "color": "#00AB55",
                                             "participants": {"u2": "Beto"}, "tour_id": "t5"})
    migrate_events.run("prod", execute=True, now=NOW)
    db.Table("test-Participation").put_item(Item={"id": "cal_c5#u2", "account_id": "acc1", "event_id": "cal_c5",
                                                  "user_id": "u2"})
    capsys.readouterr()
    assert merge_events.run("prod", "t5", "cal_c5", owner_ok=True, now=LATER) == 0
    out = capsys.readouterr().out
    assert "ClubEvent put t5" in out and "calendar_event_id" in out and "ClubEvent delete cal_c5" in out
    assert "Participation repoint cal_c5#u2 -> t5#u2" in out
    assert merge_events.run("prod", "t5", "cal_c5", owner_ok=True, execute=True, now=LATER) == 0
    merged = club_events(db)["t5"]
    # D12: the calendar's scheduling; a training's title is generated from that start (owner decision 1)
    assert merged["calendar_event_id"] == "c5"
    assert merged["title"] == "Entrenamiento Miércoles 26 de Noviembre de 2025 - 6:33 PM"
    assert merged["start_at"] == "2025-11-26T23:33:20+00:00" and merged["description"] == "Traer peto"
    assert merged["color"] == "#00AB55" and merged["all_day"] is False and merged["category"] == "training"
    assert merged["has_details"] is True and merged["scores"] == {"home": 1, "away": 0}
    assert merged["participants"] == {"u2": "Beto"} and "u1" in merged["bookers"]
    assert "cal_c5" not in club_events(db)
    rows = {i["id"] for i in db.Table("test-Participation").scan()["Items"]}
    assert "t5#u2" in rows and "cal_c5#u2" not in rows


def test_merge_refuses_two_calendar_events(db):
    migrate_events.run("prod", execute=True, now=NOW)
    assert merge_events.run("prod", "t1", "cal_c3", owner_ok=True, execute=True) == 2
    assert "cal_c3" in club_events(db)


def test_reverse_and_merge_need_pitr_on_what_they_write(finance_db):  # noqa: F811
    enable_pitr(finance_db, [c for c in TABLES if c not in ("Tour", "Participation")])
    assert reverse_events.run("prod", NOW, owner_ok=True, execute=True) == 3
    assert merge_events.run("prod", "a", "b", owner_ok=True, execute=True) == 3


def test_reverse_dry_run_prints_what_it_writes_and_never_crosses_accounts(db, capsys):
    migrate_events.run("prod", execute=True, now=NOW)
    db.Table("test-ClubEvent").update_item(Key={"id": "t2"}, UpdateExpression="SET app_written_at = :w",
                                           ExpressionAttributeValues={":w": LATER})
    capsys.readouterr()
    assert reverse_events.run("prod", NOW, owner_ok=True) == 0
    out = capsys.readouterr().out
    assert "Tour put t2:" in out and "tour_name" in out and "Amistoso" not in out
    db.Table("test-Tour").put_item(Item={"id": "t2", "account_id": "acc-other", "tour_name": "otra cuenta"})
    assert reverse_events.run("prod", NOW, owner_ok=True, execute=True) == 1
    assert db.Table("test-Tour").get_item(Key={"id": "t2"})["Item"]["tour_name"] == "otra cuenta"


def test_export_is_private_incremental_and_binary_safe(db, tmp_path, monkeypatch):
    import os
    import stat
    from datetime import datetime, timezone
    from boto3.dynamodb.types import Binary
    db.Table("test-Tour").put_item(Item={"id": "tb", "account_id": "acc1", "blob": Binary(b"\x00\xff")})
    real_scan = export_tables.common.scan_all
    calls = []

    def crash_on_the_third(name):
        calls.append(name)
        if len(calls) == 3:
            raise RuntimeError("network down")
        return real_scan(name)

    monkeypatch.setattr(export_tables.common, "scan_all", crash_on_the_third)
    with pytest.raises(RuntimeError):
        export_tables.run("prod", str(tmp_path), now=datetime(2026, 12, 1, tzinfo=timezone.utc))
    folder = tmp_path / "prod-20261201T000000Z"
    assert stat.S_IMODE(os.stat(folder).st_mode) == 0o700
    manifest = json.loads((folder / "manifest.json").read_text())
    assert list(manifest["tables"]) == ["Calendar", "Tour"]  # what was exported before the crash is kept
    for path in folder.iterdir():
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600, path.name
    lines = [json.loads(line) for line in gzip.open(folder / "Tour.jsonl.gz", "rt").read().splitlines()]
    blob = next(line for line in lines if line["id"]["S"] == "tb")["blob"]
    assert blob == {"B": "AP8="}  # base64 of the bytes


def test_merge_writes_nothing_when_a_changes_between_the_read_and_the_write(db, monkeypatch):
    migrate_events.run("prod", execute=True, now=NOW)
    real = merge_events.merged

    def app_writes_a_meanwhile(keep, absorb, now):
        db.Table("test-ClubEvent").update_item(Key={"id": "t1"}, UpdateExpression="SET updated_at = :u, title = :t",
                                               ExpressionAttributeValues={":u": "2026-12-01T03:30:00+00:00",
                                                                          ":t": "app"})
        return real(keep, absorb, now)

    monkeypatch.setattr(merge_events, "merged", app_writes_a_meanwhile)
    db.Table("test-Participation").put_item(Item={"id": "t2#u2", "account_id": "acc1", "event_id": "t2",
                                                  "user_id": "u2"})
    assert merge_events.run("prod", "t1", "t2", owner_ok=True, execute=True, now=LATER) == 1
    stored = club_events(db)
    assert "t2" in stored and stored["t1"]["title"] == "app"
    assert {i["id"] for i in db.Table("test-Participation").scan()["Items"]} == {"t2#u2"}


def test_merge_is_resumable_when_b_changes_before_its_delete(db, monkeypatch):
    migrate_events.run("prod", execute=True, now=NOW)
    db.Table("test-Participation").put_item(Item={"id": "t2#u2", "account_id": "acc1", "event_id": "t2",
                                                  "user_id": "u2"})
    from repositories.participation_repo_ddb import ParticipationRepo
    real_transact = ParticipationRepo.transact
    touched = []

    def app_writes_b_meanwhile(self, ops, event_update=None):
        if not touched:
            touched.append(ops)
            db.Table("test-ClubEvent").update_item(Key={"id": "t2"}, UpdateExpression="SET updated_at = :u",
                                                   ExpressionAttributeValues={":u": "2026-12-01T03:45:00+00:00"})
        return real_transact(self, ops, event_update)

    monkeypatch.setattr(ParticipationRepo, "transact", app_writes_b_meanwhile)
    assert merge_events.run("prod", "t1", "t2", owner_ok=True, execute=True, now=LATER) == 1
    assert "t2" in club_events(db)  # B changed: not deleted; rerun
    assert merge_events.run("prod", "t1", "t2", owner_ok=True, execute=True, now=LATER) == 0
    assert "t2" not in club_events(db)
    assert {i["id"] for i in db.Table("test-Participation").scan()["Items"]} >= {"t1#u2"}


def test_merge_repoints_every_kind_of_row_to_the_kept_event(db):
    """Plan participation-fold-in D11: sign-up, attendance, call-up and guest rows of B become A's rows."""
    migrate_events.run("prod", execute=True, now=NOW)
    parts = db.Table("test-Participation")
    b_rows = [
        {"id": "t2#u2", "account_id": "acc1", "workspace_id": "ws1", "event_id": "t2", "user_id": "u2", "name": "Beto",
         "rsvp": "yes", "rsvp_at": NOW, "attended": True, "goals": 2, "calendar_event_id": "c2", "created_at": NOW,
         "updated_at": NOW},
        {"id": "t2#u3", "account_id": "acc1", "event_id": "t2", "user_id": "u3", "rsvp": "yes", "updated_at": NOW},
        {"id": "t2#guest#r2", "account_id": "acc1", "event_id": "t2", "user_id": "guest#r2", "guest": True,
         "name": "Invitado", "roster_entry_id": "r2", "called_up": True, "lineup_status": "sub", "minutes": 10,
         "updated_at": NOW},
    ]
    for item in b_rows:
        parts.put_item(Item=item)
    assert merge_events.run("prod", "t1", "t2", owner_ok=True, execute=True, now=LATER) == 0
    stored = {i["id"]: i for i in parts.scan()["Items"]}
    assert set(stored) == {"t1#u2", "t1#u3", "t1#guest#r2"}
    assert stored["t1#u2"]["rsvp"] == "yes" and stored["t1#u2"]["attended"] is True and stored["t1#u2"]["goals"] == 2
    assert stored["t1#u2"]["event_id"] == "t1" and stored["t1#u2"]["updated_at"] == LATER
    assert stored["t1#u2"]["workspace_id"] == club_events(db)["t1"]["workspace_id"]
    assert "calendar_event_id" not in stored["t1#u2"]
    guest = stored["t1#guest#r2"]
    assert guest["guest"] is True and guest["roster_entry_id"] == "r2" and guest["lineup_status"] == "sub"


def test_merge_refuses_before_the_participation_fold(db, capsys):
    migrate_events.run("prod", execute=True, now=NOW)
    parts = db.Table("test-Participation")
    parts.put_item(Item={"id": "lineup#m9#r1", "source": "lineup", "account_id": "acc1", "event_id": "t2",
                         "user_id": "u1"})
    before = club_events(db)
    assert merge_events.run("prod", "t1", "t2", owner_ok=True, execute=True, now=LATER) == 2
    assert "lineup#m9#r1" in capsys.readouterr().out and club_events(db) == before


def test_merge_refuses_and_lists_a_person_with_a_row_on_both_events(db, capsys):
    migrate_events.run("prod", execute=True, now=NOW)
    parts = db.Table("test-Participation")
    parts.put_item(Item={"id": "t2#u2", "account_id": "acc1", "event_id": "t2", "user_id": "u2", "rsvp": "yes",
                         "updated_at": NOW})
    parts.put_item(Item={"id": "t1#u2", "account_id": "acc1", "event_id": "t1", "user_id": "u2", "attended": True,
                         "updated_at": NOW})
    before = club_events(db)
    assert merge_events.run("prod", "t1", "t2", owner_ok=True, execute=True, now=LATER) == 2
    assert "t1#u2" in capsys.readouterr().out
    assert club_events(db) == before and {i["id"] for i in parts.scan()["Items"]} == {"t1#u2", "t2#u2"}


def test_merge_refuses_to_move_a_competition_match_to_another_workspace(db):
    migrate_events.run("prod", execute=True, now=NOW)
    db.Table("test-ClubEvent").update_item(Key={"id": "cm_m2"}, UpdateExpression="REMOVE calendar_event_id")
    db.Table("test-ClubEvent").put_item(Item={"id": "cal_x", "account_id": "acc1", "workspace_id": "ws9",
                                              "calendar_event_id": "x", "title": "otro", "migration_digest": "d"})
    assert merge_events.run("prod", "cm_m2", "cal_x", owner_ok=True, execute=True) == 2
    assert "cal_x" in club_events(db)


def link_c3_to_new_tour_and_match(db):
    """Old code: calendar-only c3 gets tour t7 and match m2 (both pointers both ways)."""
    t = db.Table
    t("test-Calendar").update_item(Key={"id": "c3"}, UpdateExpression="SET tour_id = :t, club_match_id = :m",
                                   ExpressionAttributeValues={":t": "t7", ":m": "m2"})
    t("test-Tour").put_item(Item={"id": "t7", "account_id": "acc1", "tour_name": "Sin fecha", "event_type": "match",
                                  "calendar_event_id": "c3", "user_group": "ws1"})
    t("test-ClubMatch").update_item(Key={"id": "m2"}, UpdateExpression="SET calendar_event_id = :c",
                                    ExpressionAttributeValues={":c": "c3"})


def test_a_stale_copy_is_never_deleted_when_its_claimer_is_a_conflict(db, capsys):
    """Built t7 claims c3 and m2; stored cal_c3 has no app write, stored cm_m2 was written by the app: t7 is a
    conflict, so cal_c3 must stay and nothing is written for the group."""
    migrate_events.run("prod", execute=True, now=NOW)
    db.Table("test-ClubEvent").update_item(Key={"id": "cm_m2"}, UpdateExpression="SET app_written_at = :w",
                                           ExpressionAttributeValues={":w": LATER})
    link_c3_to_new_tour_and_match(db)
    before = club_events(db)
    plan = migrate_events.plan_refresh(*migrate_events.load(
        {**migrate_events.common.table_names(migrate_events.common.SOURCE_TABLES),
         **migrate_events.common.table_names(migrate_events.common.CLUB_EVENT)}, LATER)[0:1],
        before, migrate_events.load(
            {**migrate_events.common.table_names(migrate_events.common.SOURCE_TABLES),
             **migrate_events.common.table_names(migrate_events.common.CLUB_EVENT)}, LATER)[3])
    assert "t7" in plan["conflict"] and "cal_c3" in plan["conflict"] and plan["delete_stale"] == []
    assert migrate_events.run("prod", execute=True, refresh=True, read_lambda_env=frozen, now=LATER) == 1
    after = club_events(db)
    assert "t7" not in after and after["cal_c3"] == before["cal_c3"] and after["cm_m2"] == before["cm_m2"]


def test_a_stale_copy_survives_when_its_claimers_write_fails(db, monkeypatch):
    migrate_events.run("prod", execute=True, now=NOW)
    db.Table("test-Calendar").update_item(Key={"id": "c3"}, UpdateExpression="SET tour_id = :t",
                                          ExpressionAttributeValues={":t": "t7"})
    db.Table("test-Tour").put_item(Item={"id": "t7", "account_id": "acc1", "tour_name": "Sin fecha",
                                         "event_type": "money", "calendar_event_id": "c3", "user_group": "ws1"})
    real = migrate_events.plan_refresh

    def someone_writes_t7_meanwhile(*args, **kwargs):
        plan = real(*args, **kwargs)
        db.Table("test-ClubEvent").put_item(Item={"id": "t7", "account_id": "acc1", "title": "app"})
        return plan

    monkeypatch.setattr(migrate_events, "plan_refresh", someone_writes_t7_meanwhile)
    assert migrate_events.run("prod", execute=True, refresh=True, read_lambda_env=frozen, now=LATER) == 1
    stored = club_events(db)
    assert "cal_c3" in stored and stored["t7"]["title"] == "app"


def test_create_only_never_writes_an_event_next_to_the_copy_it_replaces(db, capsys):
    migrate_events.run("prod", execute=True, now=NOW)
    db.Table("test-Calendar").update_item(Key={"id": "c3"}, UpdateExpression="SET tour_id = :t",
                                          ExpressionAttributeValues={":t": "t7"})
    db.Table("test-Tour").put_item(Item={"id": "t7", "account_id": "acc1", "tour_name": "Sin fecha",
                                         "event_type": "money", "calendar_event_id": "c3", "user_group": "ws1"})
    capsys.readouterr()
    assert migrate_events.run("prod", execute=True, now=LATER) == 0
    out = capsys.readouterr().out
    assert "created 0" in out and "needs_refresh: 1" in out and "t7" in out
    assert "t7" not in club_events(db)


def test_merge_refuses_a_match_whose_workspace_would_change_in_either_direction(db):
    migrate_events.run("prod", execute=True, now=NOW)
    db.Table("test-ClubEvent").put_item(Item={"id": "cal_x", "account_id": "acc1", "workspace_id": "ws9",
                                              "calendar_event_id": "x", "title": "otro", "migration_digest": "d",
                                              "updated_at": NOW})
    # keep = calendar-only A (ws9), absorb = match B (ws1): the merged item would be a ws9 competition match.
    assert merge_events.run("prod", "cal_x", "cm_m2", owner_ok=True, execute=True) == 2
    assert {"cal_x", "cm_m2"} <= set(club_events(db))


def copy_with_version_1(db):
    """Store every built event as the R2 release copied it: the version-1 digest (sources only)."""
    import hashlib
    from migrations.event_migration.legacy_model import _canonical
    migrate_events.run("prod", execute=True, now=NOW)
    built, groups, _, _ = migrate_events.load(
        {**migrate_events.common.table_names(migrate_events.common.SOURCE_TABLES),
         **migrate_events.common.table_names(migrate_events.common.CLUB_EVENT)}, NOW)
    table = db.Table("test-ClubEvent")
    for event_id, group in groups.items():
        payload = json.dumps(_canonical(group.items()), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        table.update_item(Key={"id": event_id}, UpdateExpression="SET migration_digest = :d, title = :t",
                          ExpressionAttributeValues={":d": hashlib.sha256(payload.encode()).hexdigest(),
                                                     ":t": "titulo v1"})


def test_rows_copied_with_build_version_1_are_rewritten_by_the_refresh(db, capsys):
    copy_with_version_1(db)
    db.Table("test-ClubEvent").update_item(Key={"id": "t2"}, UpdateExpression="SET app_written_at = :w",
                                           ExpressionAttributeValues={":w": LATER})
    capsys.readouterr()
    assert migrate_events.run("prod", execute=True, now=LATER) == 0  # create-only never touches them
    assert club_events(db)["t1"]["title"] == "titulo v1"
    assert migrate_events.run("prod", refresh=True, now=LATER) == 1  # preview: the app-written t2 is a conflict
    out = capsys.readouterr().out
    assert "overwrite: 3" in out and "conflict: 1" in out
    assert migrate_events.run("prod", execute=True, refresh=True, read_lambda_env=frozen, now=LATER) == 1
    stored = club_events(db)
    assert stored["t1"]["title"] == "vs Rojos" and stored["t1"]["migrated_at"] == LATER
    assert stored["t2"]["title"] == "titulo v1"  # app-written: stays, listed as a conflict


def test_the_dry_run_counts_every_owner_decision(db, capsys):
    t = db.Table
    t("test-Calendar").put_item(Item={"id": "c4", "account_id": "acc1", "title": "Entreno de porteros",
                                      "category": "training", "event_start": 1764172800000, "user_group": "ws1"})
    t("test-Calendar").put_item(Item={"id": "c5", "account_id": "acc1", "title": "Amistoso interno",
                                      "category": "training", "event_start": 1764172800000, "user_group": "ws1",
                                      "description": "ya escrita"})
    t("test-Tour").update_item(Key={"id": "t2"}, UpdateExpression="SET tour_name = :n",
                               ExpressionAttributeValues={":n": "Amistoso vs Azules"})
    assert migrate_events.run("prod", now=NOW) == 0
    out = capsys.readouterr().out
    for line in ("friendly_reclassified: 1", "amistoso_in_training: 1", "title_not_preserved: 1",
                 "description_from_title: 1", "category_mapped: 1"):
        assert line in out, line

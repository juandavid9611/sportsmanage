"""strip_event_maps on moto (no AWS): the safety rule, the conditional writes, idempotence, the calendar_event_id rule
on Participation rows and the guards (plan participation-fold-in, section 11, C step 2)."""
import json
import os
import stat
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from migrations.participation_fold import common, export_tables, strip_event_maps
from tests.finance.conftest import TABLES as FIXTURE_TABLES
from tests.finance.conftest import finance_db  # noqa: F401

FOLD_AT = "2026-12-01T03:00:00+00:00"
UNFREEZE = "2026-12-01T03:30:00+00:00"
EXPORT_AT = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
NOW = EXPORT_AT + timedelta(hours=1)
NAMES = ("Ana Pérez", "Beto Gómez", "Carla Ruiz", "Invitado Uno")
FROZEN = {"EVENT_WRITES": "frozen", "CLUB_EVENT_TABLE_NAME": "test-ClubEvent",
          "PARTICIPATION_TABLE_NAME": "test-Participation"}


def attendance(name, **fields):
    return {"id": name, "name": name, "avatarUrl": None, "guests": Decimal(1), "approved": True, "late": False,
            "yellowCard": False, "redCard": False, "mvp": False, "goals": Decimal(0), "assists": Decimal(0),
            **fields}


def snapshot(resource):
    return {label: sorted(resource.Table(f"test-{label}").scan()["Items"], key=lambda i: i["id"])
            for label in ("ClubEvent", "Participation")}


def item(resource, label, item_id):
    return resource.Table(f"test-{label}").get_item(Key={"id": item_id}).get("Item")


def no_pii(text):
    for name in NAMES:
        assert name not in text, name


@pytest.fixture
def folded_db(finance_db, tmp_path, capsys):  # noqa: F811
    """The pre-fold state as the old code wrote it (maps, attendance rows with `calendar_event_id`, `lineup#` rows),
    folded with fold_participation --execute: the state the strip runs on. Plus an event created after the fold
    (no maps) and an old event whose maps are empty."""
    from migrations.participation_fold import fold_participation
    from migrations.participation_fold.legacy_rows import from_booker, plan_lineup_rows
    for label in common.TABLES:
        finance_db.meta.client.update_continuous_backups(
            TableName=f"test-{label}", PointInTimeRecoverySpecification={"PointInTimeRecoveryEnabled": True})
    t = finance_db.Table
    t("test-ClubTournament").put_item(Item={"id": "ct1", "account_id": "acc1", "workspace_id": "ws1", "name": "Liga"})
    for entry_id, fields in {"r1": {"user_id": "u1"}, "r2": {"user_id": "u2"},
                             "r4": {"guest_name": "Invitado Uno"}}.items():
        t("test-ClubRosterEntry").put_item(Item={"id": entry_id, "account_id": "acc1", "tournament_id": "ct1",
                                                 **fields})
    base = {"account_id": "acc1", "workspace_id": "ws1", "has_details": True, "start_at": "2026-11-20T01:00:00+00:00",
            "updated_at": "2026-11-20T00:00:00+00:00"}
    entry = {"assists": Decimal(0), "mvp": False, "late": False, "yellow_card": False, "red_card": False}
    events = [
        {"id": "e_train", "title": "Entreno", "calendar_event_id": "c1",
         "participants": {"u1": "Ana Pérez", "u3": "Carla Ruiz"},
         "bookers": {"u1": attendance("Ana Pérez"), "u2": attendance("Beto Gómez", goals=Decimal(2))}},
        {"id": "e_match", "title": "Vs Rojos FC", "type": "match", "competition_id": "ct1", "club_match_id": "m1",
         "participants": {"u1": "Ana Pérez", "u2": "Beto Gómez"},
         "bookers": {"u1": attendance("Ana Pérez", goals=Decimal(1)), "u2": attendance("Beto Gómez")},
         "lineup": {"saved_at": "2026-11-20T03:00:00+00:00", "entries": [
             {**entry, "roster_entry_id": "r1", "called_up": True, "status": "titular", "minutes": Decimal(90),
              "goals": Decimal(1)},
             {**entry, "roster_entry_id": "r2", "called_up": True, "status": "suplente", "minutes": Decimal(20),
              "goals": Decimal(0), "mvp": True},
             {**entry, "roster_entry_id": "r4", "called_up": True, "status": "suplente", "minutes": Decimal(10),
              "goals": Decimal(0), "assists": Decimal(1)}]}},
        {"id": "e_empty", "title": "Sin gente", "participants": {}, "bookers": {}},
    ]
    for event in events:
        event = {**base, **event}
        t("test-ClubEvent").put_item(Item=event)
        for user_id, booker in event["bookers"].items():
            t("test-Participation").put_item(Item=from_booker(event, user_id, booker, "2026-01-01T00:00:00+00:00"))
    match = {**base, **events[1], "id": "m1", "tournament_id": "ct1"}
    roster = {r["id"]: r for r in t("test-ClubRosterEntry").scan()["Items"]}
    for row in plan_lineup_rows(match, roster, "e_match", "2026-01-01T00:00:00+00:00"):
        t("test-Participation").put_item(Item=row)
    path = tmp_path / "decisions.json"
    path.write_text(json.dumps({"e_match#u2": "booker"}))
    assert fold_participation.run("prod", decisions_file=str(path), now=FOLD_AT) == common.EXIT_OK
    digest = capsys.readouterr().out.split("digest=")[1].split()[0]
    assert fold_participation.run("prod", execute=True, decisions_file=str(path), function="jmanage-api-prod",
                                  expect_digest=digest, owner_ok=True, read_lambda_env=lambda f: dict(FROZEN),
                                  now=FOLD_AT) == common.EXIT_OK
    t("test-ClubEvent").put_item(Item={**base, "id": "e_new", "title": "Nuevo", "lineup_saved_at": FOLD_AT})
    capsys.readouterr()
    finance_db.decisions = str(path)
    return finance_db


@pytest.fixture
def manifest(folded_db, tmp_path, capsys):
    """A fresh export_tables manifest (backups on moto), one hour before NOW."""
    assert export_tables.run("prod", str(tmp_path / "exports"), now=EXPORT_AT) == common.EXIT_OK
    capsys.readouterr()
    return str(tmp_path / "exports" / "prod-20261215T100000Z" / "manifest.json")


def strip(db, **kwargs):
    kwargs.setdefault("decisions_file", db.decisions)
    kwargs.setdefault("now", NOW)
    return strip_event_maps.run("prod", **kwargs)


def execute(db, manifest_path, **kwargs):
    return strip(db, execute=True, owner_ok=True, export_manifest=manifest_path, **kwargs)


# ── dry run ──

def test_a_dry_run_lists_the_plan_and_writes_nothing(folded_db, capsys):
    before = snapshot(folded_db)
    assert strip(folded_db) == common.EXIT_OK
    out = capsys.readouterr().out
    assert snapshot(folded_db) == before
    assert out.index("ClubEvent table: test-ClubEvent") < out.index("Scanned")
    assert "events to strip: 3" in out and "skipped (not stripped): 0" in out
    assert "e_match remove=['participants', 'bookers', 'lineup']" in out
    assert "e_empty remove=['participants', 'bookers']" in out and "e_new" not in out
    assert "rows to strip (calendar_event_id): 2" in out and "e_train#u1" in out and "e_train#u2" in out
    assert "[DRY RUN] Nothing written." in out
    no_pii(out)


# ── execute ──

def test_execute_strips_the_folded_events_and_a_rerun_has_nothing_to_strip(folded_db, manifest, tmp_path, capsys):
    events_before = {e["id"]: e for e in snapshot(folded_db)["ClubEvent"]}
    rows_before = {r["id"]: r for r in snapshot(folded_db)["Participation"]}
    report = tmp_path / "report"
    assert execute(folded_db, manifest, report=str(report)) == common.EXIT_OK
    out = capsys.readouterr().out
    assert "written: 3 events stripped, 2 rows stripped" in out and out.rstrip().endswith("done")
    assert "Export manifest: env=prod created_at=20261215T100000Z (age 1.0 h)" in out
    assert "ClubEvent: table test-ClubEvent, 4 items, backup arn:" in out
    no_pii(out)
    for event_id, before in events_before.items():
        after = item(folded_db, "ClubEvent", event_id)
        assert not set(strip_event_maps.MAPS) & set(after), event_id
        # Everything else is as it was: updated_at and app_written_at are not bumped, calendar_event_id stays.
        assert after == {k: v for k, v in before.items() if k not in strip_event_maps.MAPS}, event_id
    assert item(folded_db, "ClubEvent", "e_train")["calendar_event_id"] == "c1"
    for row_id, before in rows_before.items():
        assert item(folded_db, "Participation", row_id) == {k: v for k, v in before.items()
                                                            if k != "calendar_event_id"}, row_id
    assert stat.S_IMODE(os.stat(report).st_mode) == 0o700
    assert sorted(p.name for p in report.iterdir()) == ["plan.json", "stripped.json"]
    for path in report.iterdir():
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600, path.name
        no_pii(path.read_text())
    plan = json.loads((report / "plan.json").read_text())
    assert [s["id"] for s in plan["strip"]] == ["e_empty", "e_match", "e_train"]
    assert all(len(s["map_digest"]) == 64 for s in plan["strip"])
    assert json.loads((report / "stripped.json").read_text())["events"]["ok"] == ["e_empty", "e_match", "e_train"]

    after = snapshot(folded_db)
    assert execute(folded_db, manifest) == common.EXIT_OK
    out = capsys.readouterr().out
    assert "nothing to strip" in out and "written:" not in out
    assert snapshot(folded_db) == after


def test_the_conditional_write_loses_to_a_concurrent_app_write_and_the_rerun_strips_it(folded_db, manifest, capsys,
                                                                                       monkeypatch):
    from repositories.event_repo_ddb import EventRepo
    real_write_all = common.write_all

    def app_writes_first(table_name, writes, **kwargs):
        if table_name == "test-ClubEvent":  # the app edits e_train between the plan and the strip
            EventRepo().update("e_train", "acc1", {"title": "Entreno movido"}, now="2026-12-15T11:00:01+00:00")
        return real_write_all(table_name, writes, **kwargs)

    monkeypatch.setattr(common, "write_all", app_writes_first)
    assert execute(folded_db, manifest) == common.EXIT_DRIFT
    out = capsys.readouterr().out
    assert "events conflict: 1" in out and "e_train" in out and "INCOMPLETE" in out
    event = item(folded_db, "ClubEvent", "e_train")
    assert event["title"] == "Entreno movido" and "participants" in event and "bookers" in event  # nothing lost
    assert "participants" not in item(folded_db, "ClubEvent", "e_match")  # the others are stripped
    monkeypatch.setattr(common, "write_all", real_write_all)
    assert execute(folded_db, manifest) == common.EXIT_OK
    assert "written: 1 events stripped, 0 rows stripped" in capsys.readouterr().out
    event = item(folded_db, "ClubEvent", "e_train")
    assert event["title"] == "Entreno movido" and "participants" not in event and "bookers" not in event
    assert event["updated_at"] == "2026-12-15T11:00:01+00:00"


def test_an_event_whose_maps_changed_presence_is_a_conflict(folded_db):
    """The condition also checks each map's presence (a write that adds or drops a map without updated_at)."""
    stored = item(folded_db, "ClubEvent", "e_empty")
    kwargs = strip_event_maps.event_strip_kwargs(stored, ["participants", "bookers"])
    folded_db.Table("test-ClubEvent").update_item(Key={"id": "e_empty"}, UpdateExpression="SET lineup = :l",
                                                  ExpressionAttributeValues={":l": {"entries": []}})
    out = common.write_all("test-ClubEvent", [("e_empty", "update", kwargs)])
    assert out["conflict"] == ["e_empty"]
    assert "participants" in item(folded_db, "ClubEvent", "e_empty")


# ── the safety rule ──

def test_an_event_whose_rows_drifted_is_refused(folded_db, manifest, capsys):
    rows = folded_db.Table("test-Participation")
    rows.update_item(Key={"id": "e_match#u1"}, UpdateExpression="SET goals = :g",
                     ExpressionAttributeValues={":g": 5})  # not an app write: updated_at is the fold's
    before = snapshot(folded_db)
    assert strip(folded_db) == common.EXIT_DRIFT
    out = capsys.readouterr().out
    assert "skipped (not stripped): 1" in out and "e_match: different e_match#u1 fields=['goals']" in out
    assert "REFUSED" in out
    assert execute(folded_db, manifest) == common.EXIT_DRIFT  # writes nothing without --skip-unsafe
    assert snapshot(folded_db) == before
    capsys.readouterr()
    assert execute(folded_db, manifest, skip_unsafe=True, since=UNFREEZE) == common.EXIT_OK
    assert "e_match: different" in capsys.readouterr().out
    assert "lineup" in item(folded_db, "ClubEvent", "e_match")  # left as it was
    assert "participants" not in item(folded_db, "ClubEvent", "e_train")


def test_app_writes_after_since_are_not_drift(folded_db, capsys):
    rows = folded_db.Table("test-Participation")
    rows.update_item(Key={"id": "e_match#u1"}, UpdateExpression="SET goals = :g, updated_at = :t",
                     ExpressionAttributeValues={":g": 5, ":t": "2026-12-02T00:00:00+00:00"})
    rows.put_item(Item={"id": "e_train#u7", "account_id": "acc1", "workspace_id": "ws1", "event_id": "e_train",
                        "user_id": "u7", "rsvp": "yes", "updated_at": "2026-12-02T00:00:00+00:00"})  # a new sign-up
    assert strip(folded_db) == common.EXIT_DRIFT
    out = capsys.readouterr().out
    assert "e_match: different e_match#u1" in out and "extra_row e_train#u7 reason=stale_row" in out
    assert strip(folded_db, since=UNFREEZE) == common.EXIT_OK
    assert "events to strip: 3" in capsys.readouterr().out


def test_a_missing_row_is_never_accepted(folded_db, capsys):
    folded_db.Table("test-Participation").delete_item(Key={"id": "e_train#u3"})  # e.g. a withdrawal: unprovable
    assert strip(folded_db, since=UNFREEZE) == common.EXIT_DRIFT
    assert "e_train: missing_row e_train#u3" in capsys.readouterr().out


def test_an_event_with_maps_but_no_rows_is_skipped(folded_db, capsys):
    folded_db.Table("test-ClubEvent").put_item(Item={
        "id": "e_lonely", "account_id": "acc1", "workspace_id": "ws1", "participants": {"u9": "Dario Paz"}})
    assert strip(folded_db, skip_unsafe=True) == common.EXIT_OK
    out = capsys.readouterr().out
    assert "e_lonely: missing_row e_lonely#u9; no_rows" in out and "events to strip: 3" in out
    assert "Dario" not in out


def test_a_lineup_saved_at_mismatch_and_fold_drops_are_refused(folded_db, capsys):
    events = folded_db.Table("test-ClubEvent")
    events.update_item(Key={"id": "e_match"}, UpdateExpression="REMOVE lineup_saved_at")
    events.put_item(Item={"id": "e_orphan", "account_id": "acc1", "workspace_id": "ws1", "type": "match",
                          "competition_id": "ct1", "participants": {"u1": "Ana Pérez"},
                          "lineup": {"entries": [{"roster_entry_id": "gone", "called_up": True}]}})
    folded_db.Table("test-Participation").put_item(Item={
        "id": "e_orphan#u1", "account_id": "acc1", "workspace_id": "ws1", "event_id": "e_orphan", "user_id": "u1",
        "name": "Ana Pérez", "rsvp": "yes"})
    assert strip(folded_db) == common.EXIT_DRIFT
    out = capsys.readouterr().out
    assert "e_match: lineup_saved_at differs from lineup.saved_at" in out
    assert "e_orphan: fold_drop orphan_lineup_entry e_orphan#gone" in out
    assert strip(folded_db, accept_fold_drops=True, skip_unsafe=True) == common.EXIT_OK
    out = capsys.readouterr().out
    assert "skipped (not stripped): 1" in out and "e_orphan remove=['participants', 'lineup']" in out


def test_without_the_fold_decisions_a_lineup_decision_reads_as_drift(folded_db, tmp_path, capsys):
    """The rows hold the decided values: the check must use the decisions file the fold ran with."""
    path = tmp_path / "lineup.json"
    path.write_text(json.dumps({"e_match#u2": "lineup"}))
    assert strip(folded_db, decisions_file=str(path)) == common.EXIT_DRIFT
    assert "e_match: different e_match#u2 fields=['mvp']" in capsys.readouterr().out


# ── calendar_event_id on Participation rows ──

def test_calendar_event_id_is_a_leftover_of_the_rows_only(folded_db, manifest, capsys):
    """No row attribute, wire field or Participation index uses it (so the rows lose it); the ClubEvent items keep
    theirs (it keys calendar_index)."""
    from core.participation import ROW_ATTRIBUTES, view
    assert "calendar_event_id" not in ROW_ATTRIBUTES and "calendar_event_id" not in view({"id": "e#u"})
    env_var, indexes = FIXTURE_TABLES["Participation"]
    assert not any("calendar_event_id" in (hash_key, range_key) for _, hash_key, range_key, _ in indexes)
    assert any(hash_key == "calendar_event_id" for _, hash_key, _, _ in FIXTURE_TABLES["ClubEvent"][1])
    folded_db.Table("test-Participation").put_item(Item={  # an orphan row keeps nothing of value either
        "id": "gone#u1", "account_id": "acc1", "event_id": "gone", "user_id": "u1", "calendar_event_id": "cX",
        "updated_at": FOLD_AT})
    assert execute(folded_db, manifest) == common.EXIT_OK
    assert "written: 3 events stripped, 3 rows stripped" in capsys.readouterr().out
    rows = snapshot(folded_db)["Participation"]
    assert not any("calendar_event_id" in r for r in rows)
    assert item(folded_db, "ClubEvent", "e_train")["calendar_event_id"] == "c1"


def test_a_row_written_after_the_plan_keeps_its_write(folded_db, manifest, monkeypatch, capsys):
    real_write_all = common.write_all

    def app_writes_first(table_name, writes, **kwargs):
        if table_name == "test-Participation":
            folded_db.Table("test-Participation").update_item(
                Key={"id": "e_train#u1"}, UpdateExpression="SET goals = :g, updated_at = :t",
                ExpressionAttributeValues={":g": 4, ":t": "2026-12-15T11:00:01+00:00"})
        return real_write_all(table_name, writes, **kwargs)

    monkeypatch.setattr(common, "write_all", app_writes_first)
    assert execute(folded_db, manifest) == common.EXIT_DRIFT
    assert "rows conflict: 1" in capsys.readouterr().out
    assert item(folded_db, "Participation", "e_train#u1")["goals"] == 4
    monkeypatch.setattr(common, "write_all", real_write_all)
    assert execute(folded_db, manifest, since=UNFREEZE) == common.EXIT_OK
    row = item(folded_db, "Participation", "e_train#u1")
    assert row["goals"] == 4 and "calendar_event_id" not in row


# ── guards ──

def test_the_environment_guards(folded_db, manifest, monkeypatch, tmp_path, capsys):
    before = snapshot(folded_db)
    assert strip_event_maps.run("dev", now=NOW) == common.EXIT_ENV  # prod-like names with --env dev
    monkeypatch.setenv("CLUB_ROSTER_TABLE_NAME", "JmanageInfraStack-dev-ClubRosterEntry")
    assert execute(folded_db, manifest) == common.EXIT_ENV  # a dev/prod mix
    assert "mix dev and prod" in capsys.readouterr().out
    monkeypatch.setenv("CLUB_ROSTER_TABLE_NAME", "test-ClubRosterEntry")
    assert strip(folded_db, execute=True, export_manifest=manifest) == common.EXIT_ENV  # no owner OK in prod
    assert "--i-have-owner-ok" in capsys.readouterr().out
    assert strip(folded_db, since="yesterday") == common.EXIT_ENV
    inside = os.path.join(strip_event_maps.REPO_ROOT, "tmp-strip-report-never-written")
    assert strip(folded_db, report=inside) == common.EXIT_ENV and not os.path.exists(inside)
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"e_match#u2": "maybe"}))
    assert strip(folded_db, decisions_file=str(bad)) == common.EXIT_DECISIONS
    folded_db.meta.client.update_continuous_backups(
        TableName="test-Participation", PointInTimeRecoverySpecification={"PointInTimeRecoveryEnabled": False})
    assert execute(folded_db, manifest) == common.EXIT_PITR
    assert snapshot(folded_db) == before


def test_execute_needs_a_fresh_export_manifest(folded_db, manifest, tmp_path, capsys):
    before = snapshot(folded_db)
    assert execute(folded_db, None) == common.EXIT_ENV
    assert "--export-manifest" in capsys.readouterr().out
    assert execute(folded_db, str(tmp_path / "nope.json")) == common.EXIT_ENV
    assert execute(folded_db, manifest, now=EXPORT_AT + timedelta(hours=25)) == common.EXIT_ENV
    assert "older than 24 hours" in capsys.readouterr().out
    assert execute(folded_db, manifest, now=EXPORT_AT - timedelta(hours=1)) == common.EXIT_ENV
    data = json.loads(open(manifest).read())
    for broken in ({**data, "env": "dev"},
                   {**data, "tables": {**data["tables"], "ClubEvent": {**data["tables"]["ClubEvent"],
                                                                       "backup_arn": ""}}},
                   {**data, "tables": {k: v for k, v in data["tables"].items() if k != "Participation"}},
                   {**data, "tables": {**data["tables"], "ClubEvent": {**data["tables"]["ClubEvent"],
                                                                       "table_name": "other"}}},
                   {**data, "tables": {**data["tables"], "ClubEvent": {**data["tables"]["ClubEvent"],
                                                                       "items": None}}}):
        path = tmp_path / "broken.json"
        path.write_text(json.dumps(broken))
        assert execute(folded_db, str(path)) == common.EXIT_ENV, broken
    assert snapshot(folded_db) == before
    assert execute(folded_db, manifest) == common.EXIT_OK  # the fresh one is accepted

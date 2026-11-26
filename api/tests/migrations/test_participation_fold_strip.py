"""strip_event_maps on moto (no AWS): the safety rule, the conditional writes, idempotence, the calendar_event_id rule
on Participation rows, the export checks and the guards (plan participation-fold-in, section 11, C step 2)."""
import gzip
import json
import os
import stat
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from botocore.exceptions import ClientError

from migrations.participation_fold import common, export_tables, strip_event_maps
from tests.finance.conftest import TABLES as FIXTURE_TABLES
from tests.finance.conftest import finance_db  # noqa: F401

FOLD_AT = "2026-12-01T03:00:00+00:00"
FOLD_FINISHED = "2026-12-01T03:05:00Z"
UNFREEZE = "2026-12-01T03:30:00+00:00"
EXPORT_AT = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
NOW = EXPORT_AT + timedelta(hours=1)
NAMES = ("Ana Pérez", "Beto Gómez", "Carla Ruiz", "Invitado Uno", "Dario Paz")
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
    folded with fold_participation --execute: the state the strip runs on. A D8 conflict whose losing (lineup) value
    is empty, a guest, an event created after the fold (no maps) and an old event whose maps are empty."""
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
         "bookers": {"u1": attendance("Ana Pérez", goals=Decimal(1)), "u2": attendance("Beto Gómez", mvp=True)},
         "lineup": {"saved_at": "2026-11-20T03:00:00+00:00", "entries": [
             {**entry, "roster_entry_id": "r1", "called_up": True, "status": "titular", "minutes": Decimal(90),
              "goals": Decimal(1)},
             {**entry, "roster_entry_id": "r2", "called_up": True, "status": "suplente", "minutes": Decimal(20),
              "goals": Decimal(0)},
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
    out = capsys.readouterr().out
    assert "conflict_pairs: 1" in out
    digest = out.split("digest=")[1].split()[0]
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
    kwargs.setdefault("fold_finished", FOLD_FINISHED)
    kwargs.setdefault("now", NOW)
    return strip_event_maps.run("prod", **kwargs)


def execute(db, manifest_path, **kwargs):
    return strip(db, execute=True, owner_ok=True, export_manifest=manifest_path, **kwargs)


def build(events, rows, roster=None, **kwargs):
    return strip_event_maps.build(events, roster or {}, rows, {}, **kwargs)


# ── dry run ──

def test_a_dry_run_lists_the_plan_and_writes_nothing(folded_db, capsys):
    before = snapshot(folded_db)
    assert strip(folded_db) == common.EXIT_OK
    out = capsys.readouterr().out
    assert snapshot(folded_db) == before
    assert out.index("ClubEvent table: test-ClubEvent") < out.index("Scanned")
    assert "fold finished: 2026-12-01T03:05:00+00:00" in out and "decisions file sha256: " in out
    assert "events to strip: 3" in out and "skipped (not stripped): 0" in out
    assert "e_match remove=['participants', 'bookers', 'lineup']" in out
    assert "e_empty remove=['participants', 'bookers']" in out and "e_new" not in out
    assert "rows to strip (calendar_event_id): 2" in out and "e_train#u1" in out and "e_train#u2" in out
    assert "[DRY RUN] Nothing written." in out and "PROD --execute" not in out
    no_pii(out)


def test_the_scans_read_every_page(folded_db, capsys, monkeypatch):
    real_table = common.table

    class Paged:
        def __init__(self, name):
            self._table = real_table(name)

        def scan(self, **kwargs):
            return self._table.scan(Limit=1, **kwargs)

    monkeypatch.setattr(common, "table", Paged)
    assert strip(folded_db) == common.EXIT_OK
    out = capsys.readouterr().out
    assert "Scanned: 4 events" in out and "events to strip: 3" in out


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
    assert "ClubEvent backup AVAILABLE" in out and "ClubEvent items: live 4, export 4" in out
    assert out.index("PROD --execute: this ends reverse_fold") < out.index("Scanned")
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
    assert all(len(s["map_digest"]) == 64 for s in plan["strip"]) and len(plan["decisions_sha256"]) == 64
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
    assert "events conflict: 1" in out and "INCOMPLETE" in out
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


def test_app_written_rows_need_their_own_flag_and_only_app_fields(folded_db, manifest, capsys):
    rows = folded_db.Table("test-Participation")
    rows.update_item(Key={"id": "e_match#u1"}, UpdateExpression="SET goals = :g, updated_at = :t",
                     ExpressionAttributeValues={":g": 5, ":t": "2026-12-02T00:00:00+00:00"})
    rows.put_item(Item={"id": "e_train#u7", "account_id": "acc1", "workspace_id": "ws1", "event_id": "e_train",
                        "user_id": "u7", "rsvp": "yes", "updated_at": "2026-12-02T00:00:00+00:00"})  # a new sign-up
    assert strip(folded_db) == common.EXIT_DRIFT
    out = capsys.readouterr().out
    assert "e_match: different e_match#u1" in out and "extra_row e_train#u7 reason=stale_row" in out
    assert strip(folded_db, since=UNFREEZE) == common.EXIT_DRIFT  # strict without the flag
    out = capsys.readouterr().out
    assert "e_match: app_written e_match#u1 fields=['goals'] (needs --accept-app-written-rows)" in out
    assert "e_train" not in out.split("skipped (not stripped)")[1].split("rows to strip")[0]  # a new row is fine
    before = snapshot(folded_db)
    assert execute(folded_db, manifest, since=UNFREEZE) == common.EXIT_DRIFT
    assert snapshot(folded_db) == before
    capsys.readouterr()
    assert strip(folded_db, since=UNFREEZE, accept_app_written_rows=True) == common.EXIT_OK
    out = capsys.readouterr().out
    assert "accepted only through app-written rows (--accept-app-written-rows): 1" in out
    assert "e_match: e_match#u1 fields=['goals']" in out and "events to strip: 3" in out
    # An identity or structural difference is never accepted, even with the flag.
    rows.update_item(Key={"id": "e_match#u1"}, UpdateExpression="SET roster_entry_id = :r, updated_at = :t",
                     ExpressionAttributeValues={":r": "r9", ":t": "2026-12-03T00:00:00+00:00"})
    assert strip(folded_db, since=UNFREEZE, accept_app_written_rows=True) == common.EXIT_DRIFT
    assert "e_match: app_written_structural e_match#u1 fields=['roster_entry_id']" in capsys.readouterr().out


def test_since_is_bounded_by_the_fold_and_by_now(folded_db, capsys):
    folded_db.Table("test-Participation").update_item(  # drift left by the fold itself (its updated_at)
        Key={"id": "e_train#u2"}, UpdateExpression="SET attended = :f, goals = :g",
        ExpressionAttributeValues={":f": False, ":g": 0})
    assert strip(folded_db, since="2026-01-01T00:00:00Z", accept_app_written_rows=True) == common.EXIT_ENV
    assert "earlier than --fold-finished" in capsys.readouterr().out
    assert strip(folded_db, since="2026-12-20T00:00:00Z") == common.EXIT_ENV
    assert "--since is in the future" in capsys.readouterr().out
    assert strip(folded_db, fold_finished=None) == common.EXIT_ENV
    assert strip(folded_db, fold_finished="2026-12-20T00:00:00Z") == common.EXIT_ENV
    assert strip(folded_db, since=UNFREEZE, accept_app_written_rows=True) == common.EXIT_DRIFT
    assert "e_train: different e_train#u2 fields=['attended', 'goals']" in capsys.readouterr().out


def test_a_missing_row_is_never_accepted(folded_db, capsys):
    folded_db.Table("test-Participation").delete_item(Key={"id": "e_train#u3"})  # e.g. a withdrawal: unprovable
    folded_db.Table("test-Participation").delete_item(Key={"id": "e_match#guest#r4"})  # a guest only in the lineup
    assert strip(folded_db, since=UNFREEZE, accept_app_written_rows=True, accept_fold_drops=True) == common.EXIT_DRIFT
    out = capsys.readouterr().out
    assert "e_train: missing_row e_train#u3" in out and "e_match: missing_row e_match#guest#r4" in out


def test_an_event_with_maps_but_no_rows_is_never_stripped(folded_db, manifest, capsys):
    folded_db.Table("test-ClubEvent").put_item(Item={
        "id": "e_lonely", "account_id": "acc1", "workspace_id": "ws1", "participants": {"u9": "Dario Paz"}})
    folded_db.Table("test-ClubEvent").put_item(Item={  # only data the fold drops: no row at all
        "id": "e_drops", "account_id": "acc1", "workspace_id": "ws1", "type": "match", "competition_id": "ct1",
        "lineup": {"entries": [{"roster_entry_id": "gone", "called_up": True}]}})
    lonely, drops = item(folded_db, "ClubEvent", "e_lonely"), item(folded_db, "ClubEvent", "e_drops")
    assert execute(folded_db, manifest, skip_unsafe=True, accept_fold_drops=True) == common.EXIT_OK
    out = capsys.readouterr().out
    assert "e_lonely: missing_row e_lonely#u9; no_rows" in out and "e_drops: no_rows" in out
    assert "written: 3 events stripped" in out
    assert item(folded_db, "ClubEvent", "e_lonely") == lonely and item(folded_db, "ClubEvent", "e_drops") == drops
    no_pii(out)


def test_lineup_saved_at_accepts_only_a_call_up_saved_by_the_app(folded_db, capsys):
    from repositories.event_repo_ddb import EventRepo
    events = folded_db.Table("test-ClubEvent")
    events.update_item(Key={"id": "e_match"}, UpdateExpression="REMOVE lineup_saved_at")  # the fold's write lost
    EventRepo().update("e_match", "acc1", {"title": "Otro título"}, now="2026-12-02T00:00:00+00:00")
    assert strip(folded_db, since=UNFREEZE) == common.EXIT_DRIFT  # an unrelated app edit is no proof
    assert "e_match: lineup_saved_at differs from lineup.saved_at" in capsys.readouterr().out
    events.update_item(Key={"id": "e_match"}, UpdateExpression="SET lineup_saved_at = :t",
                       ExpressionAttributeValues={":t": "2026-12-01T03:00:00+00:00"})  # before --since
    assert strip(folded_db, since=UNFREEZE) == common.EXIT_DRIFT
    capsys.readouterr()
    events.update_item(Key={"id": "e_match"}, UpdateExpression="SET lineup_saved_at = :t",
                       ExpressionAttributeValues={":t": "2026-12-02T00:00:00+00:00"})  # a coach saved after
    assert strip(folded_db, since=UNFREEZE) == common.EXIT_OK


def test_fold_drops_need_the_flag_on_an_event_with_rows(folded_db, capsys):
    events = folded_db.Table("test-ClubEvent")
    events.put_item(Item={"id": "e_orphan", "account_id": "acc1", "workspace_id": "ws1", "type": "match",
                          "competition_id": "ct1", "participants": {"u1": "Ana Pérez"},
                          "lineup": {"entries": [{"roster_entry_id": "gone", "called_up": True}]}})
    folded_db.Table("test-Participation").put_item(Item={
        "id": "e_orphan#u1", "account_id": "acc1", "workspace_id": "ws1", "event_id": "e_orphan", "user_id": "u1",
        "name": "Ana Pérez", "rsvp": "yes"})
    assert strip(folded_db) == common.EXIT_DRIFT
    out = capsys.readouterr().out
    assert "skipped (not stripped): 1" in out and "e_orphan: fold_drop orphan_lineup_entry e_orphan#gone" in out
    assert strip(folded_db, accept_fold_drops=True) == common.EXIT_OK
    out = capsys.readouterr().out
    assert "skipped (not stripped): 0" in out and "e_orphan remove=['participants', 'lineup']" in out


def test_the_discarded_side_of_a_conflict_is_a_fold_drop():
    """Probe 6: decided "booker", the lineup's goals=2 is gone after the strip: it needs --accept-fold-drops."""
    roster = {"r1": {"id": "r1", "user_id": "u1", "tournament_id": "ct1"}}
    event = {"id": "e1", "account_id": "a", "workspace_id": "w", "has_details": True, "type": "match",
             "competition_id": "ct1", "participants": {"u1": "A"},
             "bookers": {"u1": {"id": "u1", "name": "A", "approved": True}},
             "lineup": {"entries": [{"roster_entry_id": "r1", "called_up": True, "goals": 2}]}}
    row = {"id": "e1#u1", "account_id": "a", "workspace_id": "w", "event_id": "e1", "user_id": "u1", "name": "A",
           "rsvp": "yes", "attended": True, "late": False, "goals": 0, "assists": 0, "yellow_card": False,
           "red_card": False, "mvp": False, "roster_entry_id": "r1", "called_up": True, "lineup_status": "",
           "minutes": 0}
    plan = build([event], [row], roster)
    assert plan.skipped == [{"id": "e1", "reasons": ["fold_drop conflict_loser e1#u1 goals decided=booker"]}]
    assert [s["id"] for s in build([event], [row], roster, accept_fold_drops=True).strips] == ["e1"]


def test_without_the_fold_decisions_a_lineup_decision_reads_as_drift(folded_db, tmp_path, capsys):
    """The rows hold the decided values: the check must use the decisions file the fold ran with."""
    path = tmp_path / "lineup.json"
    path.write_text(json.dumps({"e_match#u2": "lineup"}))
    assert strip(folded_db, decisions_file=str(path)) == common.EXIT_DRIFT
    assert "e_match: different e_match#u2 fields=['mvp']" in capsys.readouterr().out


def test_note_ids_map_to_their_event_even_with_a_hash_in_the_id():
    ids = {"e1", "a#b"}
    assert strip_event_maps._event_of("a#b#entry0", ids) == "a#b"
    assert strip_event_maps._event_of("e1 participants", ids) == "e1"
    assert strip_event_maps._event_of("e1#u1", ids) == "e1"


# ── export checks ──

def test_maps_changed_since_the_export_are_refused(folded_db, manifest, capsys):
    events = folded_db.Table("test-ClubEvent")
    events.update_item(Key={"id": "e_train"}, UpdateExpression="SET bookers.#u.avatarUrl = :a",  # no updated_at;
                       ExpressionAttributeNames={"#u": "u1"}, ExpressionAttributeValues={":a": "x"})  # fold ignores it
    events.put_item(Item={"id": "e_late", "account_id": "acc1", "workspace_id": "ws1", "participants": {}})
    before = snapshot(folded_db)
    assert execute(folded_db, manifest, skip_unsafe=True) == common.EXIT_OK
    out = capsys.readouterr().out
    assert "e_train: maps_changed_since_export" in out and "e_late: not_in_export" in out
    assert "ClubEvent items: live 5, export 4" in out
    assert item(folded_db, "ClubEvent", "e_train") == next(e for e in before["ClubEvent"] if e["id"] == "e_train")
    assert "participants" in item(folded_db, "ClubEvent", "e_late")
    assert "participants" not in item(folded_db, "ClubEvent", "e_match")


def test_the_export_files_and_count_must_match(folded_db, manifest, capsys):
    before = snapshot(folded_db)
    folder = os.path.dirname(manifest)
    data = json.loads(open(manifest).read())
    with gzip.open(os.path.join(folder, "ClubRosterEntry.jsonl.gz"), "wt") as fh:  # tampered
        fh.write("{}\n")
    assert execute(folded_db, manifest) == common.EXIT_ENV
    assert "ClubRosterEntry does not match the manifest's sha256" in capsys.readouterr().out
    os.remove(os.path.join(folder, "ClubRosterEntry.jsonl.gz"))
    assert execute(folded_db, manifest) == common.EXIT_ENV
    assert "ClubRosterEntry is not next to the manifest" in capsys.readouterr().out
    data["tables"].pop("ClubRosterEntry")
    data["tables"]["ClubEvent"]["items"] = 7  # live 4: more than 2 below
    path = os.path.join(folder, "manifest.json")
    os.chmod(path, 0o600)
    with open(path, "w") as fh:
        json.dump(data, fh)
    assert execute(folded_db, manifest) == common.EXIT_ENV
    assert "ClubEvent items: live 4, export 7" in capsys.readouterr().out
    assert snapshot(folded_db) == before


def test_the_backups_must_be_available(folded_db, manifest, monkeypatch, capsys):
    real_client = common.client

    class Denied:
        def describe_backup(self, **kwargs):
            raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "no"}}, "DescribeBackup")

        def __getattr__(self, name):
            return getattr(real_client(), name)

    class Creating(Denied):
        def describe_backup(self, **kwargs):
            return {"BackupDescription": {"BackupDetails": {"BackupStatus": "CREATING"}}}

    before = snapshot(folded_db)
    monkeypatch.setattr(common, "client", Denied)
    assert execute(folded_db, manifest) == common.EXIT_ENV
    assert "describe_backup of the ClubEvent backup failed (AccessDeniedException)" in capsys.readouterr().out
    monkeypatch.setattr(common, "client", Creating)
    assert execute(folded_db, manifest) == common.EXIT_ENV
    assert "backup is CREATING, not AVAILABLE" in capsys.readouterr().out
    assert snapshot(folded_db) == before


def test_an_event_migration_manifest_is_refused(folded_db, tmp_path, capsys):
    path = tmp_path / "old" / "manifest.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"env": "prod", "created_at": "20261215T100000Z", "tables": {
        label: {"table_name": f"test-{label}", "items": 1, "file": f"{label}.jsonl.gz", "sha256": "x",
                "backup_arn": "arn:x"} for label in ("Calendar", "Tour", "ClubMatch", "Event", "Participation")}}))
    assert execute(folded_db, str(path)) == common.EXIT_ENV
    out = capsys.readouterr().out
    assert "looks like an event_migration export manifest" in out and "participation_fold.export_tables" in out


# ── calendar_event_id on Participation rows ──

def test_calendar_event_id_is_a_leftover_of_the_rows_only(folded_db, manifest, capsys):
    """No row attribute, wire field or Participation index uses it (so the rows lose it); the ClubEvent items keep
    theirs (it keys calendar_index)."""
    from core.participation import ROW_ATTRIBUTES, view
    assert "calendar_event_id" not in ROW_ATTRIBUTES and "calendar_event_id" not in view({"id": "e#u"})
    _, indexes = FIXTURE_TABLES["Participation"]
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
    assert strip_event_maps.run("dev", fold_finished=FOLD_FINISHED, now=NOW) == common.EXIT_ENV
    monkeypatch.setenv("CLUB_ROSTER_TABLE_NAME", "JmanageInfraStack-dev-ClubRosterEntry")
    assert execute(folded_db, manifest) == common.EXIT_ENV  # a dev/prod mix
    assert "mix dev and prod" in capsys.readouterr().out
    monkeypatch.setenv("CLUB_ROSTER_TABLE_NAME", "test-ClubRosterEntry")
    assert strip(folded_db, execute=True, export_manifest=manifest) == common.EXIT_ENV  # no owner OK in prod
    assert "--i-have-owner-ok" in capsys.readouterr().out
    assert execute(folded_db, manifest, decisions_file=None) == common.EXIT_DECISIONS
    assert "--execute needs --decisions" in capsys.readouterr().out
    assert strip(folded_db, since="yesterday") == common.EXIT_ENV
    inside = os.path.join(strip_event_maps.REPO_ROOT, "tmp-strip-report-never-written")
    assert strip(folded_db, report=inside) == common.EXIT_ENV and not os.path.exists(inside)
    link = tmp_path / "link"
    link.symlink_to(strip_event_maps.REPO_ROOT)  # a symlink into the repo is the repo
    assert strip(folded_db, report=str(link / "tmp-strip-report-never-written")) == common.EXIT_ENV
    assert not os.path.exists(inside)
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
        path = os.path.join(os.path.dirname(manifest), "broken.json")  # next to the exported files
        if os.path.exists(path):
            os.remove(path)
        with open(path, "w") as fh:
            json.dump(broken, fh)
        assert execute(folded_db, path) == common.EXIT_ENV, broken
    assert snapshot(folded_db) == before
    assert execute(folded_db, manifest) == common.EXIT_OK  # the fresh one is accepted

#!/usr/bin/env python3
"""Strip the retired per-person maps from the ClubEvent items (plan participation-fold-in, section 11, C step 2).
A DRY RUN by default: it never writes a table without --execute.

Since the fold every per-person fact of an event is one Participation row; the maps `participants`, `bookers` and
`lineup` stay on the ClubEvent items frozen and unread (no code reads or writes them since W1 and P2). This script
REMOVEs the ones an item still holds, and the leftover `calendar_event_id` of the Participation rows (the old
attendance mirror copied it from the event; no code, wire field or index of Participation uses it). The
`calendar_event_id` of the ClubEvent items is NOT touched: it keys `calendar_index` (legacy ids resolve through it).

Safety rule, per event holding at least one of the maps: it is stripped only when its people are provably in the
rows. A fresh fold plan (fold_model.build on the stored maps and rows, with the --decisions the fold ran with) must
show no drift for that event: every target row exists (a missing row is never accepted, even with --since: nothing
proves the app deleted it), equals its target or was written by the app at or after --since (the unfreeze; the
reconcile_fold rule), no row the target lacks (unless the app wrote it after --since), `lineup_saved_at` equals
`lineup.saved_at` (unless the app saved the lineup after --since), no rollback mark, and the reconcile invariants
hold on its rows. An event whose maps hold anything must have at least one row; one whose maps hold only what the
fold drops on purpose (non-dict attendance entries, orphan or duplicate lineup entries, malformed maps) is refused
unless --accept-fold-drops (that data lives only in the export). Every refused event is listed in `skipped` with
its reasons (ids and field names only): with any skipped event the run exits 1 and writes nothing, unless
--skip-unsafe (the others are stripped, the skipped ones listed, exit 0 when every write applied).

Conditional writes. The REMOVE of an event is conditioned on the item as planned: it exists, `account_id`,
`updated_at` and `app_written_at` are the values read (or still absent), and each map it removes still exists
(and each map it does not remove is still absent). Nothing writes the maps any more and every app write to an event
item sets `updated_at` and `app_written_at` (EventRepo.update, the lineup save transaction, merge_events), so a
concurrent app write between the plan and the write fails the condition: it is listed as a conflict (exit 1) and a
rerun plans that event again from its fresh state. plan.json records the sha256 of the maps of each event at plan
time (`map_digest`) for the audit. The REMOVE does NOT touch `updated_at` (nor `app_written_at`): the maps are not
on the wire, so the item the app sees is unchanged, and the app's own reads and conditions keep their meaning; this
is why the condition carries the attributes' presence besides `updated_at`. A row's REMOVE of `calendar_event_id`
is conditioned the same way (exists, `account_id`, `updated_at` as read) and does not bump `updated_at` either, so
the app's optimistic row writes (`updated_at = :seen`) are not turned into conflicts by this script.

Backup first: --execute needs --export-manifest <manifest.json> written by export_tables.py for this --env and these
tables, with the ClubEvent and Participation item counts and backup ARNs, at most 24 hours old (what it found is
printed). In prod --execute also needs --i-have-owner-ok. PITR must be ENABLED on ClubEvent and Participation
(exit 3). No freeze is needed: the app keeps running, the conditions protect its writes. With --report <dir> (a new
folder outside the repo; 0700, files 0600) it writes plan.json (ids, attribute names, digests; no names) and, after
--execute, stripped.json (the ids by outcome). A rerun after a complete run writes nothing ("nothing to strip").

Exit codes: 0 done (or nothing to strip); 1 skipped events without --skip-unsafe, or writes not applied (conflicts
or errors, listed: rerun); 2 environment, arguments, owner OK, report folder or export manifest refused; 3 PITR not
enabled; 5 decisions file unreadable or invalid.

Usage (table names exported in the shell):
    python -m migrations.participation_fold.strip_event_maps --env prod --decisions decisions.json \
        --since <T_unfreeze> --report ~/sportsmanage-exports/prod-<ts>-strip
    python -m migrations.participation_fold.strip_event_maps --env prod --decisions decisions.json \
        --since <T_unfreeze> --export-manifest ~/sportsmanage-exports/prod-<ts>/manifest.json \
        --i-have-owner-ok --execute [--skip-unsafe] [--report <new dir>]
"""
import argparse
import hashlib
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from core.events import RETIRED_ATTRIBUTES, to_utc_iso  # noqa: E402
from migrations.participation_fold import common, fold_model  # noqa: E402
from migrations.participation_fold.reconcile_fold import _written_since, invariants  # noqa: E402

MAPS = tuple(RETIRED_ATTRIBUTES)  # participants, bookers, lineup
ROW_LEFTOVER = "calendar_event_id"
WRITTEN = ("ClubEvent", "Participation")
MAX_MANIFEST_AGE = timedelta(hours=24)
MANIFEST_SKEW = timedelta(minutes=5)  # a manifest "from the future" beyond this is refused
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
REPORT_FILES = ("plan.json", "stripped.json")
# Fold notes of data the fold drops on purpose (never a row): refused unless --accept-fold-drops.
DROP_NOTES = ("non_dict_booker", "orphan_lineup_entry", "duplicate_person", "malformed_map")
INVARIANTS = ("lineup_row", "has_source", "bad_id", "duplicate_person", "account_mismatch", "workspace_mismatch")


@dataclass
class StripPlan:
    strips: list[dict[str, Any]] = field(default_factory=list)    # {"id", "remove", "map_digest"} per event
    skipped: list[dict[str, Any]] = field(default_factory=list)   # {"id", "reasons"} per refused event
    row_strips: list[str] = field(default_factory=list)           # row ids holding calendar_event_id
    counts: dict[str, int] = field(default_factory=dict)


def map_digest(item: dict[str, Any]) -> str:
    """sha256 of the canonical JSON of the maps the item holds (absent maps are not in it)."""
    maps = {name: item[name] for name in MAPS if name in item}
    text = json.dumps(common.to_plain(maps), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _holds_anything(item: dict[str, Any]) -> bool:
    """Whether the maps hold any person or entry (an empty map, None or a lineup without entries holds nothing; a
    lineup's `saved_at` is checked against the event's `lineup_saved_at`)."""
    if item.get("participants") or item.get("bookers"):
        return True
    lineup = item.get("lineup")
    if lineup is None:
        return False
    return not isinstance(lineup, dict) or bool(lineup.get("entries"))


def _event_of_note(entry: str) -> str:
    """The event id a fold note refers to (`<event>#...`, `<event> <map>`)."""
    return entry.split(" ", 1)[0].split("#", 1)[0]


def build(events: list[dict], roster: dict[str, dict], rows: list[dict], decisions: dict[str, Any],
          since: str | None = None, accept_fold_drops: bool = False) -> StripPlan:
    """The strip plan (pure): which events lose which maps, which are refused and why, which rows lose
    `calendar_event_id`."""
    by_id = {e["id"]: e for e in events}
    stored = {r["id"]: r for r in rows}
    rows_of: dict[str, list[dict]] = {}
    for row in rows:
        rows_of.setdefault(row.get("event_id"), []).append(row)
    fold = fold_model.build(events, roster, rows, decisions, "strip")
    reasons: dict[str, list[str]] = {}

    def refuse(event_id: str, reason: str) -> None:
        reasons.setdefault(event_id, []).append(reason)

    for create in fold.creates:  # a person of the maps without a row
        refuse(create["event_id"], f"missing_row {create['id']}")
    for update in fold.updates:
        row = stored[update["id"]]
        if _written_since(row, since):
            continue  # an app write after the unfreeze: the person is in the rows
        fields = sorted({*update["set"], *update["remove"]} - {"updated_at"})
        refuse(row.get("event_id"), f"different {update['id']} fields={fields}")
    for delete in fold.deletes:
        if delete["reason"] == "orphan_row":
            continue  # no event: nothing to strip (reconcile_fold lists it)
        row = stored.get(delete["id"], {})
        if delete["reason"] == "stale_row" and _written_since(row, since):
            continue  # a row the app created after the unfreeze (a new sign-up)
        refuse(row.get("event_id"), f"extra_row {delete['id']} reason={delete['reason']}")
    for write in fold.event_writes:
        event = by_id[write["id"]]
        if "lineup_saved_at" in write["set"] and not (
                since and event.get("app_written_at")
                and _written_since({"updated_at": event["app_written_at"]}, since)):
            refuse(write["id"], "lineup_saved_at differs from lineup.saved_at")
        if write.get("remove"):
            refuse(write["id"], f"rollback_marks {write['remove']}")
    for kind, ids in invariants(by_id, rows).items():
        if kind not in INVARIANTS:
            continue
        for rid in ids:
            refuse(stored[rid].get("event_id") if rid in stored else _event_of_note(rid), f"{kind} {rid}")
    for kind in () if accept_fold_drops else DROP_NOTES:
        for entry in fold.notes.get(kind, []):
            refuse(_event_of_note(entry), f"fold_drop {kind} {entry}")
    for event_id in fold.notes.get("event_without_account", []):
        refuse(event_id, "event_without_account")

    plan = StripPlan()
    for item in sorted(events, key=lambda e: str(e["id"])):
        present = [name for name in MAPS if name in item]
        if not present:
            continue
        event_reasons = list(reasons.get(item["id"], []))
        if _holds_anything(item) and not rows_of.get(item["id"]):
            event_reasons.insert(0, "no_rows (the maps hold people but the event has no Participation row)")
        if event_reasons:
            plan.skipped.append({"id": item["id"], "reasons": sorted(set(event_reasons))})
        else:
            plan.strips.append({"id": item["id"], "remove": present, "map_digest": map_digest(item)})
    plan.row_strips = sorted(r["id"] for r in rows if ROW_LEFTOVER in r)
    plan.counts = {"events": len(events), "events_with_maps": len(plan.strips) + len(plan.skipped),
                   "events_to_strip": len(plan.strips), "events_skipped": len(plan.skipped),
                   "rows": len(rows), "rows_to_strip": len(plan.row_strips),
                   "conflict_pairs": len({c["key"] for c in fold.conflicts}),
                   "conflict_pairs_without_decision": len(fold.missing_decisions)}
    return plan


# ── conditions ──

def event_strip_kwargs(item: dict[str, Any], remove: list[str]) -> dict[str, Any]:
    """REMOVE `remove` from the event, conditioned on the item as planned (see the module docstring); `updated_at`
    is not touched."""
    kwargs = common.update_kwargs(item["id"], {}, remove, item)
    names, values = kwargs["ExpressionAttributeNames"], kwargs.setdefault("ExpressionAttributeValues", {})
    parts = [kwargs["ConditionExpression"]]
    names["#aw"] = "app_written_at"
    if item.get("app_written_at"):
        values[":seen_aw"] = item["app_written_at"]
        parts.append("#aw = :seen_aw")
    else:
        parts.append("attribute_not_exists(#aw)")
    for i, name in enumerate(MAPS):
        names[f"#m{i}"] = name
        parts.append(f"attribute_exists(#m{i})" if name in remove else f"attribute_not_exists(#m{i})")
    kwargs["ConditionExpression"] = " AND ".join(parts)
    if not values:
        del kwargs["ExpressionAttributeValues"]
    return kwargs


# ── export manifest ──

def check_manifest(path: str | None, env: str, names: dict[str, str | None], now: datetime) -> int:
    """EXIT_ENV unless `path` is an export_tables manifest of this env and these tables, with the ClubEvent and
    Participation counts and backup ARNs, at most 24 hours old. Prints what it found."""
    if not path:
        print("ABORT: --execute needs --export-manifest <manifest.json of a fresh export_tables.py run>.")
        return common.EXIT_ENV
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as fh:
            manifest = json.load(fh)
    except (OSError, ValueError):
        print("ABORT: the export manifest cannot be read as JSON.")
        return common.EXIT_ENV
    if not isinstance(manifest, dict) or not isinstance(manifest.get("tables"), dict):
        print("ABORT: that file is not an export_tables.py manifest.")
        return common.EXIT_ENV
    try:
        created = datetime.strptime(str(manifest.get("created_at")), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        print("ABORT: the export manifest has no readable created_at.")
        return common.EXIT_ENV
    age = now - created
    print(f"Export manifest: env={manifest.get('env')} created_at={manifest.get('created_at')} "
          f"(age {age.total_seconds() / 3600:.1f} h)")
    ok = True
    for label in WRITTEN:
        entry = manifest["tables"].get(label)
        if not isinstance(entry, dict):
            print(f"  {label}: missing")
            ok = False
            continue
        print(f"  {label}: table {entry.get('table_name')}, {entry.get('items')} items, backup {entry.get('backup_arn')}")
        if entry.get("table_name") != names[label]:
            print(f"ABORT: the manifest's {label} table is not the one this run writes.")
            ok = False
        if not isinstance(entry.get("items"), int) or isinstance(entry.get("items"), bool):
            print(f"ABORT: the manifest has no {label} item count.")
            ok = False
        if not entry.get("backup_arn"):
            print(f"ABORT: the manifest has no {label} backup ARN.")
            ok = False
    if manifest.get("env") != env:
        print(f"ABORT: the manifest is of env {manifest.get('env')!r}, not {env}.")
        ok = False
    if age > MAX_MANIFEST_AGE:
        print("ABORT: the export is older than 24 hours: run export_tables.py again.")
        ok = False
    if age < -MANIFEST_SKEW:
        print("ABORT: the export manifest is dated in the future.")
        ok = False
    return common.EXIT_OK if ok else common.EXIT_ENV


# ── report folder ──

def _check_report_folder(path: str) -> int:
    folder = os.path.abspath(os.path.expanduser(path))
    if os.path.commonpath([folder, REPO_ROOT]) == REPO_ROOT:
        print("ABORT: write the report outside the repo (e.g. ~/sportsmanage-exports).")
        return common.EXIT_ENV
    existing = [name for name in REPORT_FILES if os.path.exists(os.path.join(folder, name))]
    if existing:
        print(f"ABORT: the report folder already has {', '.join(existing)}: use a new folder.")
        return common.EXIT_ENV
    return common.EXIT_OK


def _json(body: dict[str, Any]) -> str:
    return json.dumps(common.to_plain(body), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def run(env: str, *, execute: bool = False, owner_ok: bool = False, decisions_file: str | None = None,
        since: str | None = None, export_manifest: str | None = None, report: str | None = None,
        skip_unsafe: bool = False, accept_fold_drops: bool = False, now: datetime | None = None) -> int:
    names = common.table_names(common.TABLES)
    code = common.check_environment(names, env)
    if code:
        return code
    if execute and env == "prod" and not owner_ok:
        print("ABORT: --execute in prod strips the maps from ClubEvent: it needs the owner's OK (--i-have-owner-ok).")
        return common.EXIT_ENV
    cut = None
    if since:
        cut = to_utc_iso(since)
        if cut is None:
            print("ABORT: --since must be an ISO-8601 instant.")
            return common.EXIT_ENV
    now = now or datetime.now(timezone.utc)
    if execute:
        code = check_manifest(export_manifest, env, names, now)
        if code:
            return code
    if report:
        code = _check_report_folder(report)
        if code:
            return code
    code = common.check_pitr(names[label] for label in WRITTEN)
    if code:
        return code
    decisions: dict[str, Any] = {}
    if decisions_file:
        loaded = common.load_decisions(decisions_file)
        if loaded is None:
            return common.EXIT_DECISIONS
        try:
            decisions = fold_model.normalize_decisions(loaded)
        except ValueError as exc:
            print(f"ABORT: {exc}")
            return common.EXIT_DECISIONS
    events = common.scan_all(names["ClubEvent"])
    rows = common.scan_all(names["Participation"])
    roster = {r["id"]: r for r in common.scan_all(names["ClubRosterEntry"])}
    print(f"Scanned: {len(events)} events, {len(rows)} participation rows, {len(roster)} roster entries")
    plan = build(events, roster, rows, decisions, cut, accept_fold_drops)
    print("Counts:")
    for kind, count in plan.counts.items():
        print(f"  {kind}: {count}")
    if plan.counts["conflict_pairs_without_decision"] and not decisions_file:
        print("NOTE: the fold had conflict pairs; without --decisions a pair decided \"lineup\" reads as drift.")
    common.show("events to strip", [f"{s['id']} remove={s['remove']}" for s in plan.strips])
    common.show("skipped (not stripped)", [f"{s['id']}: {'; '.join(s['reasons'])}" for s in plan.skipped], limit=200)
    common.show(f"rows to strip ({ROW_LEFTOVER})", plan.row_strips)
    generated_at = now.isoformat()
    folder = None
    if report:
        folder = common.private_folder(report)
        common.write_private(os.path.join(folder, "plan.json"), _json({
            "env": env, "generated_at": generated_at, "since": cut, "decisions_file_given": bool(decisions_file),
            "accept_fold_drops": accept_fold_drops, "counts": plan.counts, "strip": plan.strips,
            "skipped": plan.skipped, "row_strips": plan.row_strips}))
        print(f"Report written to {folder}.")
    if plan.skipped and not skip_unsafe:
        print(f"REFUSED: {len(plan.skipped)} events fail the safety rule (listed above). Nothing written. Fix them, "
              "or rerun with --skip-unsafe to strip the others and leave these as they are.")
        return common.EXIT_DRIFT
    if not plan.strips and not plan.row_strips:
        print("nothing to strip")
        return common.EXIT_OK
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute --export-manifest <manifest.json> to apply.")
        return common.EXIT_OK
    stored_events = {e["id"]: e for e in events}
    stored_rows = {r["id"]: r for r in rows}
    results = {
        "events": common.write_all(names["ClubEvent"], [
            (s["id"], "update", event_strip_kwargs(stored_events[s["id"]], s["remove"])) for s in plan.strips]),
        "rows": common.write_all(names["Participation"], [
            (rid, "update", common.update_kwargs(rid, {}, [ROW_LEFTOVER], stored_rows[rid]))
            for rid in plan.row_strips]),
    }
    print(f"written: {len(results['events']['ok'])} events stripped, {len(results['rows']['ok'])} rows stripped")
    failed = False
    for part, outcome in results.items():
        for kind in ("conflict", "error"):
            if outcome[kind]:
                failed = True
                common.show(f"{part} {kind}", outcome[kind])
    if folder:
        common.write_private(os.path.join(folder, "stripped.json"), _json({
            "env": env, "generated_at": generated_at, **results,
            "skipped": [s["id"] for s in plan.skipped]}))
    if failed:
        print("INCOMPLETE: some writes did not apply (listed above; an app write in between, or an error). Rerun: "
              "the stripped items are done, the others are planned again from their fresh state.")
        return common.EXIT_DRIFT
    print("done")
    return common.EXIT_OK


def main() -> None:
    parser = argparse.ArgumentParser(description="Strip the retired per-person maps from ClubEvent (dry run by "
                                                 "default)")
    parser.add_argument("--env", choices=("dev", "prod"), required=True)
    parser.add_argument("--decisions", help="the decisions.json the fold ran with")
    parser.add_argument("--since", help="ISO instant (the unfreeze): rows the app wrote after it are not drift")
    parser.add_argument("--export-manifest", help="manifest.json of an export_tables.py run (<24 h; for --execute)")
    parser.add_argument("--report", help="a new folder outside the repo for plan.json and stripped.json")
    parser.add_argument("--skip-unsafe", action="store_true",
                        help="strip the safe events and only list the ones that fail the safety rule")
    parser.add_argument("--accept-fold-drops", action="store_true",
                        help="accept events whose maps hold only data the fold dropped on purpose (owner OK)")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--i-have-owner-ok", dest="owner_ok", action="store_true")
    args = parser.parse_args()
    sys.exit(run(args.env, execute=args.execute, owner_ok=args.owner_ok, decisions_file=args.decisions,
                 since=args.since, export_manifest=args.export_manifest, report=args.report,
                 skip_unsafe=args.skip_unsafe, accept_fold_drops=args.accept_fold_drops))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Strip the retired per-person maps from the ClubEvent items (plan participation-fold-in, section 11, C step 2).
A DRY RUN by default: it never writes a table without --execute.

Since the fold every per-person fact of an event is one Participation row; the maps `participants`, `bookers` and
`lineup` stay on the ClubEvent items frozen and unread (no code reads or writes them since W1 and P2). This script
REMOVEs the ones an item still holds, and the leftover `calendar_event_id` of the Participation rows (the old
attendance mirror copied it from the event; no code, wire field or index of Participation uses it). The
`calendar_event_id` of the ClubEvent items is NOT touched: it keys `calendar_index` (legacy ids resolve through it).
This ends reverse_fold for every stripped event: after it, a restore from the backup is the only way back.

Time bounds. --fold-finished <ISO> (required: when the fold finished writing; prod 2026-11-26T19:32:09Z) and the
optional --since <ISO> (the unfreeze): --since must not be earlier than --fold-finished nor in the future (exit 2,
before anything is read), so a typo cannot turn the fold's own writes into "app writes".

Safety rule, per event holding at least one of the maps: it is stripped only when its people are provably in the
rows. A fresh fold plan (fold_model.build on the stored maps and rows, with the --decisions the fold ran with) must
show no drift for that event:
  - every target row exists (a missing row is never accepted, even with --since: nothing proves the app deleted it);
  - every row equals its target. A row the app wrote at or after --since may differ only in fields an app write sets
    (APP_FIELDS: the sign-up, attendance, call-up, stats and the name); an identity or structural difference is never
    accepted. Such events are refused unless --accept-app-written-rows (the owner decides with the printed list of
    events accepted only through this exemption);
  - no row the target lacks, unless the app created it at or after --since (a new sign-up adds a person, never hides
    one of the maps);
  - `lineup_saved_at` equals `lineup.saved_at`, unless the item's own `lineup_saved_at` is at or after --since (the
    app saved a call-up; any other app edit is no proof);
  - no rollback mark, and the reconcile invariants hold on its rows;
  - the maps hold no data the fold dropped on purpose (non-dict attendance entries, orphan or duplicate lineup
    entries, malformed maps, and the non-zero losing side of a conflict pair: the value the decision discarded),
    unless --accept-fold-drops (that data then lives only in the export). An event whose maps hold anything but which
    has no row at all stays refused, even with --accept-fold-drops: it can never be stripped by this script;
  - with --export-manifest, the event is in the export and its maps' sha256 equals the export's (the maps are
    frozen: a change means something wrote them).
Every refused event is listed in `skipped` with its reasons (ids and field names only): with any skipped event the run
exits 1 and writes nothing, unless --skip-unsafe (the others are stripped, the skipped ones listed).

Conditional writes. The REMOVE of an event is conditioned on the item as planned: it exists, `account_id`,
`updated_at` and `app_written_at` are the values read (or still absent), and each map it removes still exists
(and each map it does not remove is still absent). Nothing writes the maps any more and every app write to an event
item sets `updated_at` and `app_written_at` (EventRepo.update, the lineup save transaction, merge_events), so a
concurrent app write between the plan and the write fails the condition: it is listed as a conflict (exit 1) and a
rerun plans that event again from its fresh state. The REMOVE does NOT touch `updated_at` (nor `app_written_at`): the
maps are not on the wire, so the item the app sees is unchanged, and the app's own reads and conditions keep their
meaning; this is why the condition carries the attributes' presence besides `updated_at`. A row's REMOVE of
`calendar_event_id` is conditioned the same way (exists, `account_id`, `updated_at` as read) and does not bump
`updated_at` either, so the app's optimistic row writes (`updated_at = :seen`) are not turned into conflicts.

Backup first: --execute needs --decisions and --export-manifest <manifest.json> written by THIS package's
export_tables.py (not the event_migration one) for this --env and these tables: ClubEvent and Participation item
counts and backup ARNs, at most 24 hours old, every exported file present with the sha256 of the manifest, the live
ClubEvent count within -2/+10 of the export's, and both backups AVAILABLE (describe_backup). In prod --execute also
needs --i-have-owner-ok (no prompt: it runs unattended). PITR must be ENABLED on ClubEvent and Participation (exit 3).
No freeze is needed. With --report <dir> (a new folder outside the repo; 0700, files 0600) it writes plan.json (ids,
attribute names, digests; no names) and, after --execute, stripped.json (the ids by outcome). A rerun after a
complete run writes nothing ("nothing to strip").

After a strip, reconcile_fold.py and verify_fold.py report the stripped events' rows as stale or extra: that is
expected (the fold tooling is deleted in the same cleanup).

Exit codes: 0 done (or nothing to strip); 1 skipped events without --skip-unsafe, or writes not applied (conflicts
or errors, listed: rerun); 2 environment, arguments, time bounds, owner OK, report folder, export manifest, export
files, live count or backups refused; 3 PITR not enabled; 5 decisions file missing (for --execute), unreadable or
invalid.

Usage (table names exported in the shell):
    python -m migrations.participation_fold.strip_event_maps --env prod --decisions decisions.json \
        --fold-finished 2026-11-26T19:32:09Z --since <T_unfreeze> \
        [--export-manifest <export>/manifest.json] --report ~/sportsmanage-exports/prod-<ts>-strip
    python -m migrations.participation_fold.strip_event_maps --env prod --decisions decisions.json \
        --fold-finished 2026-11-26T19:32:09Z --since <T_unfreeze> \
        --export-manifest ~/sportsmanage-exports/<folder>/prod-<ts>Z/manifest.json \
        --i-have-owner-ok --execute [--skip-unsafe] [--accept-app-written-rows] [--accept-fold-drops] \
        [--report <new dir>]
"""
import argparse
import gzip
import hashlib
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from boto3.dynamodb.types import TypeDeserializer  # noqa: E402
from botocore.exceptions import BotoCoreError, ClientError  # noqa: E402

from core.events import RETIRED_ATTRIBUTES, to_utc_iso  # noqa: E402
from migrations.participation_fold import common, fold_model  # noqa: E402
from migrations.participation_fold.reconcile_fold import _written_since, invariants  # noqa: E402

MAPS = tuple(RETIRED_ATTRIBUTES)  # participants, bookers, lineup
ROW_LEFTOVER = "calendar_event_id"
WRITTEN = ("ClubEvent", "Participation")
MAX_MANIFEST_AGE = timedelta(hours=24)
MANIFEST_SKEW = timedelta(minutes=5)  # a manifest (or a time bound) "from the future" beyond this is refused
COUNT_BELOW, COUNT_ABOVE = 2, 10  # live ClubEvent count allowed below / above the export's
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
REPORT_FILES = ("plan.json", "stripped.json")
# Fold notes of data the fold drops on purpose (never a row): refused unless --accept-fold-drops.
DROP_NOTES = ("non_dict_booker", "orphan_lineup_entry", "duplicate_person", "malformed_map")
INVARIANTS = ("lineup_row", "has_source", "bad_id", "duplicate_person", "account_mismatch", "workspace_mismatch")
# What app writes set on a row (core/participation.py: rsvp_change, patch_change, the D4 rule, lineup_changes,
# rename_guest_changes). `roster_entry_id` is written by the app too but is structural here: never accepted.
APP_FIELDS = frozenset({"name", "rsvp", "rsvp_at", "attended", "late", "called_up", "lineup_status", "minutes",
                        "goals", "assists", "yellow_card", "red_card", "mvp"})
EVENT_MIGRATION_LABELS = ("Calendar", "ClubMatch", "Event")  # labels only the event_migration export has


@dataclass
class StripPlan:
    strips: list[dict[str, Any]] = field(default_factory=list)    # {"id", "remove", "map_digest"} per event
    skipped: list[dict[str, Any]] = field(default_factory=list)   # {"id", "reasons"} per refused event
    row_strips: list[str] = field(default_factory=list)           # row ids holding calendar_event_id
    app_written: list[dict[str, Any]] = field(default_factory=list)  # stripped only through the app-row exemption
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


def _event_of(entry: str, event_ids: set[str]) -> str:
    """The event id a fold note or row id refers to (`<event>#...`, `<event> <map>`): the shortest prefix ending
    before a "#" or a space that is a known event id (robust to ids holding "#"); else the text before the first."""
    for i, char in enumerate(entry):
        if char in "# " and entry[:i] in event_ids:
            return entry[:i]
    return entry if entry in event_ids else entry.replace(" ", "#").split("#", 1)[0]


def build(events: list[dict], roster: dict[str, dict], rows: list[dict], decisions: dict[str, Any],
          since: str | None = None, accept_fold_drops: bool = False, accept_app_written_rows: bool = False,
          export_digests: dict[str, str] | None = None) -> StripPlan:
    """The strip plan (pure): which events lose which maps, which are refused and why, which rows lose
    `calendar_event_id`. `export_digests` (event id -> map digest in the export) is checked when given."""
    by_id = {e["id"]: e for e in events}
    event_ids = set(by_id)
    stored = {r["id"]: r for r in rows}
    rows_of: dict[str, list[dict]] = {}
    for row in rows:
        rows_of.setdefault(row.get("event_id"), []).append(row)
    fold = fold_model.build(events, roster, rows, decisions, "strip")
    reasons: dict[str, list[str]] = {}
    app_rows: dict[str, list[str]] = {}

    def refuse(event_id: str, reason: str) -> None:
        reasons.setdefault(event_id, []).append(reason)

    for create in fold.creates:  # a person of the maps without a row
        refuse(create["event_id"], f"missing_row {create['id']}")
    for update in fold.updates:
        row = stored[update["id"]]
        fields = sorted({*update["set"], *update["remove"]} - {"updated_at"})
        if not _written_since(row, since):
            refuse(row.get("event_id"), f"different {update['id']} fields={fields}")
        elif set(fields) - APP_FIELDS:
            refuse(row.get("event_id"), f"app_written_structural {update['id']} "
                                        f"fields={sorted(set(fields) - APP_FIELDS)}")
        elif accept_app_written_rows:
            app_rows.setdefault(row.get("event_id"), []).append(f"{update['id']} fields={fields}")
        else:
            refuse(row.get("event_id"), f"app_written {update['id']} fields={fields} "
                                        "(needs --accept-app-written-rows)")
    for delete in fold.deletes:
        if delete["reason"] == "orphan_row":
            continue  # no event: nothing to strip (reconcile_fold lists it)
        row = stored.get(delete["id"], {})
        if delete["reason"] == "stale_row" and _written_since(row, since):
            continue  # a row the app created after the unfreeze (a new sign-up)
        refuse(row.get("event_id"), f"extra_row {delete['id']} reason={delete['reason']}")
    for write in fold.event_writes:
        event = by_id[write["id"]]
        if "lineup_saved_at" in write["set"]:
            own = event.get("lineup_saved_at")
            if not (own and _written_since({"updated_at": own}, since)):
                refuse(write["id"], "lineup_saved_at differs from lineup.saved_at (no call-up saved by the app "
                                    "after --since)")
        if write.get("remove"):
            refuse(write["id"], f"rollback_marks {write['remove']}")
    for kind, ids in invariants(by_id, rows).items():
        if kind not in INVARIANTS:
            continue
        for rid in ids:
            refuse(stored[rid].get("event_id") if rid in stored else _event_of(rid, event_ids), f"{kind} {rid}")
    if not accept_fold_drops:
        for kind in DROP_NOTES:
            for entry in fold.notes.get(kind, []):
                refuse(_event_of(entry, event_ids), f"fold_drop {kind} {entry}")
        for conflict in fold.conflicts:  # the value the decision discarded, when it held something
            lost = conflict["lineup"] if conflict["decision"] == "booker" else conflict["booker"]
            if lost:
                refuse(conflict["event_id"], f"fold_drop conflict_loser {conflict['key']} {conflict['field']} "
                                             f"decided={conflict['decision']}")
    for event_id in fold.notes.get("event_without_account", []):
        refuse(event_id, "event_without_account")

    plan = StripPlan()
    for item in sorted(events, key=lambda e: str(e["id"])):
        present = [name for name in MAPS if name in item]
        if not present:
            continue
        digest = map_digest(item)
        event_reasons = list(reasons.get(item["id"], []))
        if _holds_anything(item) and not rows_of.get(item["id"]):
            event_reasons.insert(0, "no_rows (the maps hold people but the event has no Participation row)")
        if export_digests is not None:
            if item["id"] not in export_digests:
                event_reasons.append("not_in_export")
            elif export_digests[item["id"]] != digest:
                event_reasons.append("maps_changed_since_export")
        if event_reasons:
            plan.skipped.append({"id": item["id"], "reasons": sorted(set(event_reasons))})
            continue
        plan.strips.append({"id": item["id"], "remove": present, "map_digest": digest})
        if app_rows.get(item["id"]):
            plan.app_written.append({"id": item["id"], "rows": sorted(app_rows[item["id"]])})
    plan.row_strips = sorted(r["id"] for r in rows if ROW_LEFTOVER in r)
    plan.counts = {"events": len(events), "events_with_maps": len(plan.strips) + len(plan.skipped),
                   "events_to_strip": len(plan.strips), "events_skipped": len(plan.skipped),
                   "events_accepted_through_app_written_rows": len(plan.app_written),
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


# ── time bounds ──

def check_bounds(fold_finished: str | None, since: str | None, now: datetime) -> tuple[int, str | None, str | None]:
    """(code, fold_finished, since) as ISO UTC; EXIT_ENV when a bound is missing, unreadable, in the future, or
    --since is earlier than --fold-finished."""
    finished = to_utc_iso(fold_finished) if fold_finished else None
    if finished is None:
        print("ABORT: --fold-finished <ISO instant> is required (when the fold finished writing).")
        return common.EXIT_ENV, None, None
    limit = to_utc_iso((now + MANIFEST_SKEW).isoformat())
    if finished > limit:
        print("ABORT: --fold-finished is in the future.")
        return common.EXIT_ENV, None, None
    cut = None
    if since:
        cut = to_utc_iso(since)
        if cut is None:
            print("ABORT: --since must be an ISO-8601 instant.")
            return common.EXIT_ENV, None, None
        if cut < finished:
            print(f"ABORT: --since {cut} is earlier than --fold-finished {finished}: the fold's own writes would "
                  "read as app writes.")
            return common.EXIT_ENV, None, None
        if cut > limit:
            print("ABORT: --since is in the future.")
            return common.EXIT_ENV, None, None
    return common.EXIT_OK, finished, cut


# ── export manifest ──

def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_manifest(path: str | None, env: str, names: dict[str, str | None],
                   now: datetime) -> tuple[int, dict | None, str | None]:
    """(code, manifest, folder): EXIT_ENV unless `path` is an export_tables manifest of this package, of this env
    and these tables, with the ClubEvent and Participation counts and backup ARNs, at most 24 hours old, and every
    file it names present next to it with its sha256. Prints what it found (names, counts, ARNs; no item)."""
    refused = (common.EXIT_ENV, None, None)
    if not path:
        print("ABORT: --execute needs --export-manifest <manifest.json of a fresh export_tables.py run>.")
        return refused
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as fh:
            manifest = json.load(fh)
    except (OSError, ValueError):
        print("ABORT: the export manifest cannot be read as JSON.")
        return refused
    if not isinstance(manifest, dict) or not isinstance(manifest.get("tables"), dict):
        print("ABORT: that file is not an export_tables.py manifest.")
        return refused
    tables = manifest["tables"]
    if "ClubEvent" not in tables and any(label in tables for label in EVENT_MIGRATION_LABELS):
        print("ABORT: this looks like an event_migration export manifest (Calendar/Event tables). Pass the "
              "manifest.json of migrations.participation_fold.export_tables (it holds ClubEvent and Participation).")
        return refused
    try:
        created = datetime.strptime(str(manifest.get("created_at")), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        print("ABORT: the export manifest has no readable created_at.")
        return refused
    folder = os.path.dirname(os.path.abspath(os.path.expanduser(path)))
    age = now - created
    print(f"Export manifest: env={manifest.get('env')} created_at={manifest.get('created_at')} "
          f"(age {age.total_seconds() / 3600:.1f} h)")
    ok = True
    for label in WRITTEN:
        entry = tables.get(label)
        if not isinstance(entry, dict):
            print(f"ABORT: the manifest has no {label} table.")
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
    for label, entry in sorted(tables.items()):
        if not isinstance(entry, dict) or not entry.get("file"):
            print(f"ABORT: the manifest names no file for {label}.")
            ok = False
            continue
        file_path = os.path.join(folder, os.path.basename(str(entry["file"])))
        if not os.path.isfile(file_path):
            print(f"ABORT: the exported file of {label} is not next to the manifest.")
            ok = False
        elif _sha256(file_path) != entry.get("sha256"):
            print(f"ABORT: the exported file of {label} does not match the manifest's sha256.")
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
    return (common.EXIT_OK, manifest, folder) if ok else refused


def export_digests(manifest: dict, folder: str) -> dict[str, str]:
    """Event id -> map digest, from the export's ClubEvent file (DynamoDB JSON lines; only the id and the maps are
    deserialized)."""
    deserializer = TypeDeserializer()
    path = os.path.join(folder, os.path.basename(manifest["tables"]["ClubEvent"]["file"]))
    out: dict[str, str] = {}
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            raw = json.loads(line)
            item = {k: deserializer.deserialize(v) for k, v in raw.items() if k == "id" or k in MAPS}
            out[item["id"]] = map_digest(item)
    return out


def check_backups(manifest: dict) -> int:
    """EXIT_ENV unless the ClubEvent and Participation backups of the manifest are AVAILABLE (describe_backup)."""
    for label in WRITTEN:
        arn = manifest["tables"][label]["backup_arn"]
        try:
            desc = common.client().describe_backup(BackupArn=arn)["BackupDescription"]["BackupDetails"]
        except (ClientError, BotoCoreError) as exc:
            code = exc.response.get("Error", {}).get("Code") if isinstance(exc, ClientError) else type(exc).__name__
            print(f"ABORT: describe_backup of the {label} backup failed ({code}): check the backup exists and that "
                  "this profile may call dynamodb:DescribeBackup. Nothing written.")
            return common.EXIT_ENV
        if desc.get("BackupStatus") != "AVAILABLE":
            print(f"ABORT: the {label} backup is {desc.get('BackupStatus')}, not AVAILABLE. Nothing written.")
            return common.EXIT_ENV
        print(f"  {label} backup AVAILABLE")
    return common.EXIT_OK


# ── report folder ──

def _check_report_folder(path: str) -> int:
    folder = os.path.realpath(os.path.expanduser(path))
    root = os.path.realpath(REPO_ROOT)
    if os.path.commonpath([folder, root]) == root:
        print("ABORT: write the report outside the repo (e.g. ~/sportsmanage-exports).")
        return common.EXIT_ENV
    existing = [name for name in REPORT_FILES if os.path.exists(os.path.join(folder, name))]
    if existing:
        print(f"ABORT: the report folder already has {', '.join(existing)}: use a new folder.")
        return common.EXIT_ENV
    return common.EXIT_OK


def _json(body: dict[str, Any]) -> str:
    return json.dumps(common.to_plain(body), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


PROD_BANNER = ("=" * 78 + "\n"
               "PROD --execute: this ends reverse_fold for every stripped event: the old maps are removed from the\n"
               "live table (restore from the backup is the only way back). Owner OK given (--i-have-owner-ok).\n"
               + "=" * 78)


def run(env: str, *, execute: bool = False, owner_ok: bool = False, decisions_file: str | None = None,
        fold_finished: str | None = None, since: str | None = None, export_manifest: str | None = None,
        report: str | None = None, skip_unsafe: bool = False, accept_fold_drops: bool = False,
        accept_app_written_rows: bool = False, now: datetime | None = None) -> int:
    names = common.table_names(common.TABLES)
    code = common.check_environment(names, env)
    if code:
        return code
    now = now or datetime.now(timezone.utc)
    code, finished, cut = check_bounds(fold_finished, since, now)
    if code:
        return code
    print(f"fold finished: {finished}; since: {cut or '(none: every row must equal its target)'}")
    if execute and env == "prod" and not owner_ok:
        print("ABORT: --execute in prod strips the maps from ClubEvent: it needs the owner's OK (--i-have-owner-ok).")
        return common.EXIT_ENV
    if execute and not decisions_file:
        print("ABORT: --execute needs --decisions <the decisions.json the fold ran with>.")
        return common.EXIT_DECISIONS
    if execute and env == "prod":
        print(PROD_BANNER)
    manifest = folder_of_export = None
    if execute or export_manifest:
        code, manifest, folder_of_export = check_manifest(export_manifest, env, names, now)
        if code:
            return code
    if report:
        code = _check_report_folder(report)
        if code:
            return code
    code = common.check_pitr(names[label] for label in WRITTEN)
    if code:
        return code
    if execute:
        code = check_backups(manifest)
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
        print(f"decisions file sha256: {_sha256(os.path.expanduser(decisions_file))}")
    else:
        print("decisions file: (none: the default decision for every conflict pair)")
    events = common.scan_all(names["ClubEvent"])
    rows = common.scan_all(names["Participation"])
    roster = {r["id"]: r for r in common.scan_all(names["ClubRosterEntry"])}
    print(f"Scanned: {len(events)} events, {len(rows)} participation rows, {len(roster)} roster entries")
    digests = None
    if manifest is not None:
        exported = manifest["tables"]["ClubEvent"]["items"]
        print(f"ClubEvent items: live {len(events)}, export {exported}")
        if len(events) < exported - COUNT_BELOW or len(events) > exported + COUNT_ABOVE:
            print(f"ABORT: the live ClubEvent count is outside the export's -{COUNT_BELOW}/+{COUNT_ABOVE}: is this "
                  "the right export? Nothing written.")
            return common.EXIT_ENV
        digests = export_digests(manifest, folder_of_export)
    plan = build(events, roster, rows, decisions, cut, accept_fold_drops, accept_app_written_rows, digests)
    print("Counts:")
    for kind, count in plan.counts.items():
        print(f"  {kind}: {count}")
    if plan.counts["conflict_pairs_without_decision"] and not decisions_file:
        print("NOTE: the fold had conflict pairs; without --decisions a pair decided \"lineup\" reads as drift.")
    common.show("events to strip", [f"{s['id']} remove={s['remove']}" for s in plan.strips])
    common.show("accepted only through app-written rows (--accept-app-written-rows)",
                [f"{a['id']}: {'; '.join(a['rows'])}" for a in plan.app_written], limit=200)
    common.show("skipped (not stripped)", [f"{s['id']}: {'; '.join(s['reasons'])}" for s in plan.skipped], limit=200)
    common.show(f"rows to strip ({ROW_LEFTOVER})", plan.row_strips)
    generated_at = now.isoformat()
    folder = None
    if report:
        folder = common.private_folder(report)
        common.write_private(os.path.join(folder, "plan.json"), _json({
            "env": env, "generated_at": generated_at, "fold_finished": finished, "since": cut,
            "decisions_sha256": _sha256(os.path.expanduser(decisions_file)) if decisions_file else None,
            "accept_fold_drops": accept_fold_drops, "accept_app_written_rows": accept_app_written_rows,
            "counts": plan.counts, "strip": plan.strips, "app_written": plan.app_written,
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
    parser.add_argument("--fold-finished", required=True,
                        help="ISO instant the fold finished writing (prod 2026-11-26T19:32:09Z); --since >= it")
    parser.add_argument("--since", help="ISO instant (the unfreeze): rows the app wrote after it may differ in app "
                                        "fields; not earlier than --fold-finished, not in the future")
    parser.add_argument("--decisions", help="the decisions.json the fold ran with (required for --execute)")
    parser.add_argument("--export-manifest", help="manifest.json of this package's export_tables.py run (<24 h; "
                                                  "required for --execute)")
    parser.add_argument("--report", help="a new folder outside the repo for plan.json and stripped.json")
    parser.add_argument("--skip-unsafe", action="store_true",
                        help="strip the safe events and only list the ones that fail the safety rule")
    parser.add_argument("--accept-app-written-rows", action="store_true",
                        help="accept events whose rows differ from the maps only in app fields written after "
                             "--since (the list is printed; owner OK)")
    parser.add_argument("--accept-fold-drops", action="store_true",
                        help="accept events whose maps also hold data the fold dropped on purpose (owner OK); an "
                             "event with no row at all stays refused")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--i-have-owner-ok", dest="owner_ok", action="store_true")
    args = parser.parse_args()
    sys.exit(run(args.env, execute=args.execute, owner_ok=args.owner_ok, decisions_file=args.decisions,
                 fold_finished=args.fold_finished, since=args.since, export_manifest=args.export_manifest,
                 report=args.report, skip_unsafe=args.skip_unsafe, accept_fold_drops=args.accept_fold_drops,
                 accept_app_written_rows=args.accept_app_written_rows))


if __name__ == "__main__":
    main()

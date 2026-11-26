#!/usr/bin/env python3
"""Roll the fold back (plan participation-fold-in, P1.7 and the M-P rollback paths). Writes existing tables: needs
the owner's OK. Dry run by default.

Puts the data back in the shape the PRE-P1 code reads (reverse_model):
  - default (after the unfreeze; --since = the unfreeze time): the people the app changed since --since are written
    back into `participants`/`bookers`/`lineup` on the ClubEvent items; every other person stays exactly as the
    frozen maps hold them;
  - --rows-only (before the unfreeze; --since = the start of the fold): the maps are not changed (nobody could write);
then, in both modes, the old row layout is restored from the maps: attendance rows `{event_id}#{user_id}`, the
`lineup#<club_match_id>#<roster entry>` rows, every other row of the event deleted, `lineup_saved_at` removed.
The event writes (the maps, and the mark `participation_reversed_since` = --since with `participation_reversed_at`
= the run time) go first; if any fails the run stops before writing a row. A rerun with the same --since finishes
the rows of the marked events from their maps and plans the others again, so a half-done run never loses a
person. A run with another --since than a mark refuses (exit 2, nothing written); a rerun that finds a row written
after the mark's run (the API served writes in between) refuses (exit 1) unless --discard-app-writes. --rows-only refuses (exit 1) when a row
is neither its fold target nor its old-layout row, or a fold target's row is gone (an app write or delete it
would undo), unless --discard-app-writes.
Give --decisions (the file the fold ran with) so the people whose stats the decisions changed read as untouched.

--execute writes only while the API Lambda given with --function has EVENT_WRITES=frozen (exit 4) and serves these
tables (exit 2); PITR must be ENABLED on ClubEvent and Participation (exit 3, checked before reading). Every write is
conditioned on the item as read. The dry run prints ids and attribute names only, never values.
Exit codes: 0 ok; 1 writes not applied, app writes found by --rows-only, or rows written or deleted after a
half-done run (app_written_after_partial), all listed; 2 environment or arguments, or an event marked by a rollback
run with another --since; 3 PITR; 4 not frozen; 5 decisions.

Usage:
    python -m migrations.participation_fold.reverse_fold --env prod --since <T_unfreeze> --decisions decisions.json \
        --i-have-owner-ok [--execute --function jmanage-api-prod]
    python -m migrations.participation_fold.reverse_fold --env prod --since <fold start> --rows-only \
        --decisions decisions.json --i-have-owner-ok [--execute --function jmanage-api-prod]
"""
import argparse
import os
import sys
from datetime import datetime, timezone
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from core.events import to_utc_iso  # noqa: E402
from migrations.participation_fold import common, fold_model, reverse_model  # noqa: E402

WRITTEN = ("ClubEvent", "Participation")


def run(env: str, since: str, *, owner_ok: bool, execute: bool = False, rows_only: bool = False,
        discard_app_writes: bool = False,
        decisions_file: str | None = None, function: str | None = None,
        read_lambda_env=common.lambda_environment, now: str | None = None) -> int:
    if not owner_ok:
        print("ABORT: the rollback writes ClubEvent and Participation: it needs the owner's OK (--i-have-owner-ok).")
        return common.EXIT_ENV
    cut = to_utc_iso(since)
    if cut is None:
        print("ABORT: --since must be an ISO-8601 instant.")
        return common.EXIT_ENV
    names = common.table_names(common.TABLES)
    code = common.check_environment(names, env)
    if code:
        return code
    code = common.check_pitr(names[label] for label in WRITTEN)
    if code:
        return code
    if execute:
        code = common.check_frozen(read_lambda_env(function) if function else None, names, WRITTEN)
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
    now = now or datetime.now(timezone.utc).isoformat()
    events = common.scan_all(names["ClubEvent"])
    rows = common.scan_all(names["Participation"])
    roster = {r["id"]: r for r in common.scan_all(names["ClubRosterEntry"])}
    print(f"Scanned: {len(events)} events, {len(rows)} participation rows, {len(roster)} roster entries")
    plan = reverse_model.build(events, roster, rows, decisions, cut, now, rows_only=rows_only, to_utc=to_utc_iso)
    print(f"mode: {'rows only (the maps are not changed)' if rows_only else f'people changed since {cut}'}")
    common.show("people written back into the maps", plan.changed_people)
    for kind, ids in plan.notes.items():
        common.show(kind, ids)
    common.show("events to write", [f"{w['id']} set={sorted(w['set'])} remove={sorted(w['remove'])}"
                                    for w in plan.event_writes])
    common.show("old-layout rows to put", [p["id"] for p in plan.row_puts])
    common.show("rows to delete", plan.row_deletes)
    if plan.notes["foreign_mark"]:
        marks = sorted({m.split(" mark=", 1)[1] for m in plan.notes["foreign_mark"]})
        print(f"ABORT: {len(plan.notes['foreign_mark'])} events carry the mark of a rollback run with another --since "
              f"({', '.join(marks)}). Rerun with exactly that --since; nothing written.")
        return common.EXIT_ENV
    if plan.notes["app_written_after_partial"] and not discard_app_writes:
        print("ABORT: rows were written after the half-done rollback run (listed as app_written_after_partial): the "
              "API served writes in between. Rebuilding would discard them; tell the owner. --discard-app-writes "
              "overwrites them (owner OK).")
        return common.EXIT_DRIFT
    if rows_only and plan.notes["app_written_rows"] and not discard_app_writes:
        print("ABORT: --rows-only would overwrite these app writes from the frozen maps (listed above as "
              "app_written_rows). Before the unfreeze this means something wrote during the freeze: stop and tell the "
              "owner. After the unfreeze use the default mode. --discard-app-writes overwrites them (owner OK).")
        return common.EXIT_DRIFT
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute --function <API Lambda> (while frozen) to apply.")
        return common.EXIT_OK
    stored_events = {e["id"]: e for e in events}
    stored_rows = {r["id"]: r for r in rows}
    results = {"events": common.write_all(names["ClubEvent"], [
        (w["id"], "update", common.update_kwargs(w["id"], w["set"], w["remove"], stored_events[w["id"]]))
        for w in plan.event_writes])}
    if results["events"]["conflict"] or results["events"]["error"]:
        # The maps of those events are not final: their rows must not be rebuilt from them. Nothing else is written.
        common.show("events conflict", results["events"]["conflict"])
        common.show("events error", results["events"]["error"])
        print(f"STOPPED before the rows: {len(results['events']['ok'])} events written, no row written. Rerun with "
              "the same --since: the events already written are finished from their maps, the others planned again.")
        return common.EXIT_DRIFT
    puts = []
    for item in plan.row_puts:
        stored = stored_rows.get(item["id"])
        if stored is None:
            puts.append((item["id"], "put", {"Item": item, "ConditionExpression": "attribute_not_exists(#id)",
                                             "ExpressionAttributeNames": {"#id": "id"}}))
        else:
            names_, values = {}, {}
            condition = common.seen_condition(stored, names_, values)
            kwargs = {"Item": item, "ConditionExpression": condition, "ExpressionAttributeNames": names_}
            if values:
                kwargs["ExpressionAttributeValues"] = values
            puts.append((item["id"], "put", kwargs))
    results["rows"] = common.write_all(names["Participation"], puts)
    results["deletes"] = common.write_all(names["Participation"], [
        (rid, "delete", common.delete_kwargs(rid, stored_rows[rid])) for rid in plan.row_deletes])
    print(f"written: {len(results['events']['ok'])} events, {len(results['rows']['ok'])} rows put, "
          f"{len(results['deletes']['ok'])} rows deleted")
    failed = False
    for part, outcome in results.items():
        for kind in ("conflict", "error"):
            if outcome[kind]:
                failed = True
                common.show(f"{part} {kind}", outcome[kind])
    if failed:
        print("INCOMPLETE: some rows were not written (listed above). Stay frozen and rerun with the same --since: "
              "every event is marked final with its maps, so the rerun only finishes the rows from them.")
        return common.EXIT_DRIFT
    print("done")
    return common.EXIT_OK


def main() -> None:
    parser = argparse.ArgumentParser(description="Roll the participation fold back to the old layout")
    parser.add_argument("--env", choices=("dev", "prod"), required=True)
    parser.add_argument("--since", required=True)
    parser.add_argument("--rows-only", action="store_true", help="before the unfreeze: never change the maps")
    parser.add_argument("--discard-app-writes", action="store_true",
                        help="overwrite rows the app changed or deleted: the --rows-only app_written_rows and, in "
                             "both modes, app_written_after_partial including (gone) rows (owner OK)")
    parser.add_argument("--decisions", help="the decisions.json the fold ran with")
    parser.add_argument("--i-have-owner-ok", dest="owner_ok", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--function", help="API Lambda name (read-only check of EVENT_WRITES for --execute)")
    args = parser.parse_args()
    sys.exit(run(args.env, args.since, owner_ok=args.owner_ok, execute=args.execute, rows_only=args.rows_only,
                 discard_app_writes=args.discard_app_writes,
                 decisions_file=args.decisions, function=args.function))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Compare the stored Participation rows with the fold of the frozen event maps (plan participation-fold-in, P1.7;
M-P steps 8 and 11). Read-only by default.

Rebuilds the target rows from `participants`, `bookers` and `lineup` on the ClubEvent items (they stay frozen and
unread until C) with the same decisions as the fold, and compares them with the stored rows: missing, extra and
different rows (field names only, never values), and the events whose `lineup_saved_at` is not their
map's `lineup.saved_at` (a lineup_saved_at write of the fold that failed or was skipped), listed apart from the events that still carry
the marks of a rollback (`marks_removed`: a re-fold removes them). Invariants checked on every stored row: no `lineup#` row, no
`source`, the id is `{event_id}#{user_id}`, one row per (event, person), the event exists, and `account_id` and
`workspace_id` equal the event's. With --since <ISO> (the unfreeze time), rows the app wrote after it
(`updated_at >= --since`) and target rows that are gone (an app withdrawal deletes a row) are listed apart and not
counted as drift; the invariants still apply to them.

--repair-orphans --i-have-owner-ok deletes the rows whose event does not exist (an event delete that failed half
way), each conditioned on the row as read; PITR must be ENABLED on Participation (exit 3). Owner OK needed.
Exit codes: 0 clean, 1 drift or a broken invariant, 2 environment mismatch, 3 PITR not enabled, 5 decisions file
unreadable or invalid.

Usage:
    python -m migrations.participation_fold.reconcile_fold --env prod --decisions decisions.json
    python -m migrations.participation_fold.reconcile_fold --env prod --decisions decisions.json \
        --since 2026-12-01T03:20:00+00:00
"""
import argparse
import os
import sys
from datetime import datetime, timezone
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from core.events import to_utc_iso  # noqa: E402
from migrations.participation_fold import common, fold_model  # noqa: E402
from migrations.participation_fold.legacy_rows import LINEUP_SOURCE  # noqa: E402

DRIFT_KINDS = ("missing", "extra", "different", "lineup_saved_at", "marks_removed", "lineup_row", "has_source", "bad_id", "duplicate_person",
               "orphan_row", "account_mismatch", "workspace_mismatch")


def _written_since(row: dict[str, Any], cut: str | None) -> bool:
    if not cut or not row.get("updated_at"):
        return False
    stamp = to_utc_iso(str(row["updated_at"]))
    return stamp is not None and stamp >= cut  # the same rule as reverse_fold


def invariants(events: dict[str, dict], rows: list[dict[str, Any]]) -> dict[str, list[str]]:
    """The rules every stored row keeps after the fold (ids only)."""
    out: dict[str, list[str]] = {k: [] for k in ("lineup_row", "has_source", "bad_id", "duplicate_person",
                                                  "orphan_row", "account_mismatch", "workspace_mismatch")}
    seen: dict[tuple, str] = {}
    for row in rows:
        rid = str(row.get("id"))
        if rid.startswith(f"{LINEUP_SOURCE}#"):
            out["lineup_row"].append(rid)
        if "source" in row:
            out["has_source"].append(rid)
        if rid != f"{row.get('event_id')}#{row.get('user_id')}":
            out["bad_id"].append(rid)
        person = (row.get("event_id"), row.get("user_id"))
        if person in seen:
            out["duplicate_person"].append(rid)
        seen[person] = rid
        event = events.get(row.get("event_id"))
        if event is None:
            out["orphan_row"].append(rid)
            continue
        if row.get("account_id") != event.get("account_id"):
            out["account_mismatch"].append(rid)
        if row.get("workspace_id") != event.get("workspace_id"):
            out["workspace_mismatch"].append(rid)
    return {k: sorted(v) for k, v in out.items()}


def compare(events: list[dict], roster: dict[str, dict], rows: list[dict], decisions: dict[str, Any],
            since: str | None = None) -> dict[str, list[str]]:
    """Every list of the reconcile (ids, plus field names for `different`)."""
    by_id = {e["id"]: e for e in events}
    plan = fold_model.build(events, roster, rows, decisions, "reconcile")
    stored = {r["id"]: r for r in rows}
    out: dict[str, list[str]] = {k: [] for k in ("missing", "extra", "different", "app_written", "gone_since",
                                                  "lineup_saved_at", "marks_removed", "app_written_events")}
    for write in plan.event_writes:  # the event's lineup_saved_at is not the map's lineup.saved_at
        event = by_id[write["id"]]
        if since and event.get("app_written_at") and _written_since({"updated_at": event["app_written_at"]}, since):
            out["app_written_events"].append(write["id"])
        elif "lineup_saved_at" in write["set"]:
            out["lineup_saved_at"].append(write["id"])
        if write.get("remove"):  # rollback marks a (re-)fold has not removed yet
            out["marks_removed"].append(write["id"])
    for create in plan.creates:
        out["gone_since" if since else "missing"].append(create["id"])
    for update in plan.updates:
        if _written_since(stored[update["id"]], since):
            out["app_written"].append(update["id"])
            continue
        fields = sorted({*update["set"], *update["remove"]} - {"updated_at"})
        out["different"].append(f"{update['id']} fields={fields}")
    for delete in plan.deletes:
        if delete["reason"] == "orphan_row":
            continue  # an invariant below
        if since and _written_since(stored.get(delete["id"], {}), since) and delete["reason"] == "stale_row":
            out["app_written"].append(delete["id"])
        else:
            out["extra"].append(f"{delete['id']} reason={delete['reason']}")
    out.update(invariants(by_id, rows))
    return {k: sorted(v) for k, v in out.items()}


def run(env: str, *, decisions_file: str | None = None, since: str | None = None, repair_orphans: bool = False,
        owner_ok: bool = False) -> int:
    if repair_orphans and not owner_ok:
        print("ABORT: --repair-orphans writes Participation: it needs the owner's OK (--i-have-owner-ok).")
        return common.EXIT_ENV
    cut = None
    if since:
        cut = to_utc_iso(since)
        if cut is None:
            print("ABORT: --since must be an ISO-8601 instant.")
            return common.EXIT_ENV
    names = common.table_names(common.TABLES)
    code = common.check_environment(names, env)
    if code:
        return code
    if repair_orphans:
        code = common.check_pitr([names["Participation"]])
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
    result = compare(events, roster, rows, decisions, cut)
    for kind in DRIFT_KINDS:
        common.show(kind, result[kind])
    if cut:
        common.show(f"app_written (updated at or after {cut}; not drift)", result["app_written"])
        common.show("gone_since (a target row the app deleted after --since, e.g. a withdrawal; not drift)",
                    result["gone_since"])
        common.show("app_written_events (lineup_saved_at changed by the app after --since; not drift)",
                    result["app_written_events"])
    drift = any(result[kind] for kind in DRIFT_KINDS)
    if repair_orphans and result["orphan_row"]:
        stored = {r["id"]: r for r in rows}
        done = common.write_all(names["Participation"], [
            (rid, "delete", common.delete_kwargs(rid, stored[rid])) for rid in result["orphan_row"]])
        print(f"repaired: {len(done['ok'])} orphan rows deleted")
        for kind in ("conflict", "error"):
            common.show(f"orphan delete {kind}", done[kind])
        rest = [k for k in DRIFT_KINDS if k != "orphan_row" and result[k]]
        drift = bool(rest or done["conflict"] or done["error"])
    print("Drift found." if drift else "No drift.")
    return common.EXIT_DRIFT if drift else common.EXIT_OK


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare Participation with the fold of the frozen maps")
    parser.add_argument("--env", choices=("dev", "prod"), required=True)
    parser.add_argument("--decisions", help="the decisions.json the fold ran with")
    parser.add_argument("--since", help="ISO instant (the unfreeze): rows written after it are not drift")
    parser.add_argument("--repair-orphans", action="store_true", help="delete rows whose event does not exist")
    parser.add_argument("--i-have-owner-ok", dest="owner_ok", action="store_true")
    args = parser.parse_args()
    sys.exit(run(args.env, decisions_file=args.decisions, since=args.since, repair_orphans=args.repair_orphans,
                 owner_ok=args.owner_ok))


if __name__ == "__main__":
    main()

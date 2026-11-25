#!/usr/bin/env python3
"""
Script: Reconcile Participation with the bookers of the canonical Events (ClubEvent)

Compares every event's bookers (the source of truth) with the Participation table and prints the drift:
missing, extra and different rows. Read-only by default. With --repair it writes ONLY the Participation table:
upserts the missing and different rows from the bookers and deletes the extra ones. Never touches ClubEvent.
Bookers that are not a dict are ignored (as in the backfill). Exit code 1 when drift was found (and not
repaired), so it can be used as a check.

Usage:
    python migrations/reconcile_participation.py            # report
    python migrations/reconcile_participation.py --repair   # fix Participation to match the bookers
"""
import argparse
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from botocore.exceptions import ClientError  # noqa: E402

from core.participation_legacy import (  # noqa: E402
    compare,
    delete_still_valid,
    fresh_upsert,
    is_booker_row,
    plan_repair,
    same_environment,
)
from repositories.ddb_session import club_event_table, participation_table  # noqa: E402
from repositories.participation_repo_ddb import ParticipationRepo  # noqa: E402

SHOWN = 20


def scan_all(table, **scan_kwargs) -> list[dict]:
    """Every item of the table: a scan returns at most 1 MB per page, so follow LastEvaluatedKey."""
    items, start = [], None
    while True:
        kwargs = {**scan_kwargs, **({"ExclusiveStartKey": start} if start else {})}
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        start = resp.get("LastEvaluatedKey")
        if not start:
            return items


def load_drift(events_table, participations_table):
    """Fresh, strongly consistent scans of both tables and the drift between them."""
    events = scan_all(events_table, ConsistentRead=True)
    participations = scan_all(participations_table, ConsistentRead=True)
    bookers = sum(1 for p in participations if is_booker_row(p))
    print(f"{len(events)} events, {len(participations)} participations ({bookers} booker rows)")
    return events, participations, compare(events, participations)


def print_drift(drift: dict) -> None:
    print(f"missing {len(drift['missing'])}, extra {len(drift['extra'])}, different {len(drift['different'])}")
    for label, rows in (("MISSING  ", drift["missing"]), ("EXTRA    ", drift["extra"]),
                        ("DIFFERENT", drift["different"])):
        for row in rows[:SHOWN]:
            print(f"  {label} {row if isinstance(row, str) else f'{row[0]} {row[1]}'}")
        if len(rows) > SHOWN:
            print(f"  {label} ... and {len(rows) - SHOWN} more")


def is_clean(drift: dict) -> bool:
    return not (drift["missing"] or drift["extra"] or drift["different"])


def fresh_event(events_table, event_id: str) -> dict | None:
    return events_table.get_item(Key={"id": event_id}, ConsistentRead=True).get("Item")


def repair(events_table, events, participations) -> int:
    """Apply the plan, re-verifying every write against a fresh read of its event. Returns the failure count."""
    now = datetime.now(timezone.utc).isoformat()
    upserts, deletes = plan_repair(events, participations, now)
    stored = {p["id"]: p for p in participations}
    repo = ParticipationRepo()
    written = deleted = skipped = failed = 0
    for planned in upserts:
        try:
            item = fresh_upsert(fresh_event(events_table, planned["event_id"]), planned["user_id"], now)
            if item is None:
                skipped += 1
                print(f"  SKIPPED upsert {planned['id']} (event or booker is gone)")
                continue
            repo.upsert(item)
            written += 1
        except ClientError as exc:
            failed += 1
            print(f"  FAILED upsert {planned['id']}: {exc}")
    for pid, account_id in deletes:
        row = stored[pid]
        event_id = row.get("event_id") or pid.split("#", 1)[0]
        user_id = row.get("user_id") or pid.split("#", 1)[-1]
        try:
            if delete_still_valid(fresh_event(events_table, event_id), user_id):
                skipped += 1
                print(f"  SKIPPED delete {pid} (the booker exists now)")
                continue
            repo.delete(pid, account_id)
            deleted += 1
        except ClientError as exc:
            failed += 1
            print(f"  FAILED delete {pid}: {exc}")
    print(f"Repair: upserted {written}, deleted {deleted}, skipped {skipped}, failed {failed}")
    return failed


def run(do_repair: bool) -> int:
    events_table = club_event_table()
    participations_table = participation_table()
    print(f"ClubEvent table: {events_table.name}")
    print(f"Participation table: {participations_table.name}")
    if not same_environment(events_table.name, participations_table.name):
        print("ABORT: one table is dev and the other is not. Check the environment variables.")
        return 2
    events, participations, drift = load_drift(events_table, participations_table)
    print_drift(drift)
    if is_clean(drift):
        print("No drift.")
        return 0
    if not do_repair:
        print("Drift found. Re-run with --repair to fix the Participation table (ClubEvent is never modified).")
        return 1

    print(f"[REPAIR] writing to {participations_table.name} only (ClubEvent is never modified)")
    failed = repair(events_table, events, participations)
    print("Re-checking with fresh scans:")
    _, _, remaining = load_drift(events_table, participations_table)
    print_drift(remaining)
    if is_clean(remaining) and not failed:
        print("No drift.")
        return 0
    print("Drift remains or items failed. Writes made while the repair ran can leave small drift: re-run.")
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare Participation with the event bookers")
    parser.add_argument("--repair", action="store_true", help="Fix Participation to match the bookers")
    sys.exit(run(parser.parse_args().repair))


if __name__ == "__main__":
    main()

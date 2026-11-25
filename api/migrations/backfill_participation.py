#!/usr/bin/env python3
"""
Script: Backfill Participation from the bookers of the canonical Events (ClubEvent)

Creates one Participation per booker of every event (id "{event_id}#{user_id}"). Create-only: a Participation that
already exists (written by the dual-write) is never overwritten. Reads ClubEvent, writes only Participation.
Bookers that are not a dict are listed and skipped.

Usage:
    python migrations/backfill_participation.py            # dry run
    python migrations/backfill_participation.py --execute  # apply
"""
import argparse
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.participation_legacy import plan_backfill, same_environment  # noqa: E402
from repositories.ddb_session import club_event_table, participation_table  # noqa: E402
from repositories.participation_repo_ddb import ParticipationRepo  # noqa: E402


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


def run(execute: bool) -> int:
    events_table = club_event_table()
    print(f"ClubEvent table: {events_table.name}")
    participations_table = participation_table()
    print(f"Participation table: {participations_table.name}")
    if not same_environment(events_table.name, participations_table.name):
        print("ABORT: one table is dev and the other is not. Check the environment variables.")
        return 2
    events = scan_all(events_table, ConsistentRead=True)
    items, skipped = plan_backfill(events, datetime.now(timezone.utc).isoformat())
    print(f"{len(events)} events, {len(items)} bookers to mirror, {len(skipped)} skipped")
    for event_id, user_id in skipped:
        print(f"  SKIPPED malformed booker {user_id} on {event_id}")
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute to apply.")
        return 0
    print(f"[EXECUTE] writing {len(items)} Participation rows to {participations_table.name} (create-only)")
    repo = ParticipationRepo()
    created = sum(1 for item in items if repo.create_if_absent(item))
    print(f"created {created}, already existed {len(items) - created}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Participation from the event bookers (create-only)")
    parser.add_argument("--execute", action="store_true", help="Apply the change (default: dry run)")
    sys.exit(run(parser.parse_args().execute))


if __name__ == "__main__":
    main()

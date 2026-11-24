#!/usr/bin/env python3
"""
Script: Backfill Participation from Tour.bookers

Creates one Participation per booker of every tour (id "{tour_id}#{user_id}"). Create-only: a Participation that
already exists (written by the dual-write) is never overwritten. Reads Tour, writes only Participation.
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

from core.participation import plan_backfill  # noqa: E402
from repositories.ddb_session import participation_table, tour_table  # noqa: E402
from repositories.participation_repo_ddb import ParticipationRepo  # noqa: E402


def scan_all(table) -> list[dict]:
    """Every item of the table: a scan returns at most 1 MB per page, so follow LastEvaluatedKey."""
    items, start = [], None
    while True:
        kwargs = {"ExclusiveStartKey": start} if start else {}
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        start = resp.get("LastEvaluatedKey")
        if not start:
            return items


def run(execute: bool) -> None:
    tours_table = tour_table()
    print(f"Tour table: {tours_table.name}")
    print(f"Participation table: {participation_table().name}")
    tours = scan_all(tours_table)
    items, skipped = plan_backfill(tours, datetime.now(timezone.utc).isoformat())
    print(f"{len(tours)} tours, {len(items)} bookers to mirror, {len(skipped)} skipped")
    for tour_id, user_id in skipped:
        print(f"  SKIPPED malformed booker {user_id} on {tour_id}")
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute to apply.")
        return
    repo = ParticipationRepo()
    created = sum(1 for item in items if repo.create_if_absent(item))
    print(f"created {created}, already existed {len(items) - created}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Participation from Tour.bookers (create-only)")
    parser.add_argument("--execute", action="store_true", help="Apply the change (default: dry run)")
    run(parser.parse_args().execute)


if __name__ == "__main__":
    main()

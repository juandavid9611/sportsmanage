#!/usr/bin/env python3
"""
Script: Backfill Event from Calendar, Tour and ClubMatch

Derives one Event per group of paired sources (core/events.py: tour-backed events keep the tour id, a calendar event
with no paired tour is "cal_<id>", a match with no paired calendar event is "cm_<id>") and creates the missing ones.
Create-only: an Event that already exists (written by the live mirror) is never overwritten; run
reconcile_events.py afterwards. Reads Calendar, Tour and ClubMatch; writes only Event.

Usage:
    python migrations/backfill_events.py            # dry run
    python migrations/backfill_events.py --execute  # apply
"""
import argparse
import os
import sys
from collections import Counter
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.events import derive_all, same_environment  # noqa: E402
from repositories.ddb_session import calendar_table, club_match_table, event_table, tour_table  # noqa: E402
from repositories.event_repo_ddb import EventRepo  # noqa: E402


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
    tables = {"Calendar": calendar_table(), "Tour": tour_table(), "ClubMatch": club_match_table(),
              "Event": event_table()}
    for label, table in tables.items():
        print(f"{label} table: {table.name}")
    if not same_environment(*(t.name for t in tables.values())):
        print("ABORT: the tables do not all belong to the same environment. Check the environment variables.")
        return 2
    calendars = scan_all(tables["Calendar"], ConsistentRead=True)
    tours = scan_all(tables["Tour"], ConsistentRead=True)
    matches = scan_all(tables["ClubMatch"], ConsistentRead=True)
    events = derive_all(calendars, tours, matches, datetime.now(timezone.utc).isoformat())
    print(f"{len(calendars)} calendar events, {len(tours)} tours, {len(matches)} club matches -> {len(events)} events")
    print("by origin: " + ", ".join(f"{k} {v}" for k, v in sorted(Counter(e["origin"] for e in events).items())))
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute to apply.")
        return 0
    repo = EventRepo()
    created = sum(1 for event in events if repo.create_if_absent(event))
    print(f"created {created}, already existed {len(events) - created}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Event from Calendar, Tour and ClubMatch (create-only)")
    parser.add_argument("--execute", action="store_true", help="Apply the change (default: dry run)")
    sys.exit(run(parser.parse_args().execute))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Script: Backfill the lineup rows of Participation from the lineups of the match Events (ClubEvent)

For every match event (one with a `club_match_id`), rebuilds its lineup rows (source "lineup", id
"lineup#<club_match_id>#<roster entry>", event_id = the event id) through EventLineupSync. Upserts only lineup rows
and deletes only lineup rows of entries that no longer exist; booker rows are never touched. Reads ClubEvent and
ClubRosterEntry; writes only Participation.

Usage:
    python migrations/backfill_lineups.py            # dry run (counts only)
    python migrations/backfill_lineups.py --execute  # apply
"""
import argparse
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.lineups import LINEUP_SOURCE, lineup_drift, plan_lineup_rows  # noqa: E402
from utils.env_utils import same_environment  # noqa: E402
from repositories.club_roster_repo_ddb import ClubRosterRepo  # noqa: E402
from repositories.ddb_session import club_event_table, club_roster_table, participation_table  # noqa: E402
from repositories.participation_repo_ddb import ParticipationRepo  # noqa: E402
from services.event_lineup_sync import EventLineupSync, match_view  # noqa: E402


def scan_all(table, **scan_kwargs) -> list[dict]:
    items, start = [], None
    while True:
        kwargs = {**scan_kwargs, **({"ExclusiveStartKey": start} if start else {})}
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        start = resp.get("LastEvaluatedKey")
        if not start:
            return items


def tables() -> dict:
    return {"ClubEvent": club_event_table(), "ClubRosterEntry": club_roster_table(),
            "Participation": participation_table()}


def load_plan(named):
    """Fresh scans -> (planned lineup rows, stored lineup rows, all Participation rows, drift, usable match events).
    Match events without an `account_id` cannot be mirrored: they are skipped and reported by id."""
    now = datetime.now(timezone.utc).isoformat()
    all_matches = [e for e in scan_all(named["ClubEvent"], ConsistentRead=True) if e.get("club_match_id")]
    matches = [m for m in all_matches if m.get("account_id")]
    for m in all_matches:
        if not m.get("account_id"):
            print(f"  SKIPPED match event {m.get('id')}: no account_id")
    roster = {r["id"]: r for r in scan_all(named["ClubRosterEntry"], ConsistentRead=True)}
    rows = scan_all(named["Participation"], ConsistentRead=True)
    planned = [row for m in matches for row in plan_lineup_rows(match_view(m), roster, m["id"], now)]
    stored = [r for r in rows if r.get("source") == LINEUP_SOURCE]
    return planned, stored, rows, lineup_drift(planned, stored), matches


def run(execute: bool) -> int:
    named = tables()
    for label, table in named.items():
        print(f"{label} table: {table.name}")
    if not same_environment(*(t.name for t in named.values())):
        print("ABORT: the tables do not all belong to the same environment. Check the environment variables.")
        return 2
    _, _, _, drift, matches = load_plan(named)
    entries = sum(len((m.get("lineup") or {}).get("entries") or []) for m in matches)
    print(f"{len(matches)} match events, {entries} lineup entries")
    if not execute:
        print(f"would create {len(drift['missing'])} lineup rows, update {len(drift['different'])}, "
              f"delete {len(drift['extra'])}")
        print("[DRY RUN] Nothing written. Run with --execute to apply.")
        return 0
    failures: list[str] = []
    sync = EventLineupSync(ParticipationRepo(), ClubRosterRepo(),
                           alert=lambda **kw: failures.append(str(kw.get("detail_fields"))))
    for match in matches:
        sync.sync(None, match)
    for failure in failures:
        print(f"  FAILED {failure}")
    print(f"synced {len(matches)} matches, failed {len(failures)}")
    return 1 if failures else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill lineup rows of Participation from the match events")
    parser.add_argument("--execute", action="store_true", help="Apply the change (default: dry run)")
    sys.exit(run(parser.parse_args().execute))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Script: Backfill the lineup rows of Participation from ClubMatch.lineup

For every club match, rebuilds its lineup rows (source "lineup", id "lineup#<match>#<roster entry>") through
LineupSync, which re-reads the match fresh and derives its event id like the Event mirror. Upserts only lineup rows
and deletes only lineup rows of entries that no longer exist; booker rows are never touched. Reads ClubMatch,
ClubRosterEntry, Calendar and Tour; writes only Participation. Run AFTER backfill_events.py.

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

from core.events import event_id_for, group_all, same_environment  # noqa: E402
from core.lineups import LINEUP_SOURCE, lineup_drift, plan_lineup_rows  # noqa: E402
from repositories.club_roster_repo_ddb import ClubRosterRepo  # noqa: E402
from repositories.ddb_session import (  # noqa: E402
    calendar_table, club_match_table, club_roster_table, participation_table, tour_table,
)
from repositories.event_repo_ddb import EventSources  # noqa: E402
from repositories.participation_repo_ddb import ParticipationRepo  # noqa: E402
from services.lineup_sync import LineupSync  # noqa: E402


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
    return {"ClubMatch": club_match_table(), "ClubRosterEntry": club_roster_table(), "Calendar": calendar_table(),
            "Tour": tour_table(), "Participation": participation_table()}


def load_plan(named):
    """Fresh scans -> (planned lineup rows, stored lineup rows, all Participation rows, drift, usable matches).
    Matches without an `account_id` cannot be mirrored: they are skipped and reported by id."""
    now = datetime.now(timezone.utc).isoformat()
    calendars = scan_all(named["Calendar"], ConsistentRead=True)
    tours = scan_all(named["Tour"], ConsistentRead=True)
    all_matches = scan_all(named["ClubMatch"], ConsistentRead=True)
    matches = [m for m in all_matches if m.get("account_id")]
    for m in all_matches:
        if not m.get("account_id"):
            print(f"  SKIPPED match {m.get('id')}: no account_id")
    roster = {r["id"]: r for r in scan_all(named["ClubRosterEntry"], ConsistentRead=True)}
    rows = scan_all(named["Participation"], ConsistentRead=True)
    event_of_match = {g.match["id"]: event_id_for(g) for g in group_all(calendars, tours, matches) if g.match}
    planned = [row for m in matches for row in plan_lineup_rows(m, roster, event_of_match[m["id"]], now)]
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
    print(f"{len(matches)} club matches, {entries} lineup entries")
    if not execute:
        print(f"would create {len(drift['missing'])} lineup rows, update {len(drift['different'])}, "
              f"delete {len(drift['extra'])}")
        print("[DRY RUN] Nothing written. Run with --execute to apply.")
        return 0
    failures: list[str] = []
    sync = LineupSync(ParticipationRepo(), EventSources(), ClubRosterRepo(),
                      alert=lambda **kw: failures.append(str(kw.get("detail_fields"))))
    for match in matches:
        sync.sync_matches(match["account_id"], [match["id"]])
    for failure in failures:
        print(f"  FAILED {failure}")
    print(f"synced {len(matches)} matches, failed {len(failures)}")
    return 1 if failures else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill lineup rows of Participation from ClubMatch.lineup")
    parser.add_argument("--execute", action="store_true", help="Apply the change (default: dry run)")
    sys.exit(run(parser.parse_args().execute))


if __name__ == "__main__":
    main()

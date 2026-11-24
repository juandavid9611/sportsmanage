#!/usr/bin/env python3
"""
Script: Reconcile Participation with Tour.bookers

Compares every tour's bookers (the source of truth in step 1) with the Participation table and prints the drift:
missing, extra and different rows. Read-only by default. With --repair it writes ONLY the Participation table:
upserts the missing and different rows from the bookers and deletes the extra ones. Never touches Tour.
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

from core.participation import compare, plan_repair  # noqa: E402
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


def run(repair: bool) -> int:
    tours_table = tour_table()
    participations_table = participation_table()
    print(f"Tour table: {tours_table.name}")
    print(f"Participation table: {participations_table.name}")
    tours = scan_all(tours_table)
    participations = scan_all(participations_table)
    drift = compare(tours, participations)
    print(f"{len(tours)} tours, {len(participations)} participations")
    print(f"missing {len(drift['missing'])}, extra {len(drift['extra'])}, different {len(drift['different'])}")
    for pid in drift["missing"][:20]:
        print(f"  MISSING   {pid}")
    for pid in drift["extra"][:20]:
        print(f"  EXTRA     {pid}")
    for pid, diff in drift["different"][:20]:
        print(f"  DIFFERENT {pid} {diff}")
    if not (drift["missing"] or drift["extra"] or drift["different"]):
        print("No drift.")
        return 0
    if not repair:
        print("Drift found. Re-run with --repair to fix the Participation table (Tour is never modified).")
        return 1

    upserts, deletes = plan_repair(tours, participations, datetime.now(timezone.utc).isoformat())
    repo = ParticipationRepo()
    for item in upserts:
        repo.upsert(item)
    for pid, account_id in deletes:
        repo.delete(pid, account_id)
    print(f"Repaired: upserted {len(upserts)}, deleted {len(deletes)}. Re-run without --repair to confirm.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare Participation with Tour.bookers")
    parser.add_argument("--repair", action="store_true", help="Fix Participation to match the bookers")
    sys.exit(run(parser.parse_args().repair))


if __name__ == "__main__":
    main()

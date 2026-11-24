#!/usr/bin/env python3
"""
Script: Reconcile Event with Calendar, Tour and ClubMatch

Derives every event from fresh, strongly consistent scans of the three source tables, compares it with the Event
table (missing, extra and different rows) and prints the link anomalies between the sources (tours with no calendar
event, dangling or one-sided pointers, paired sources that disagree). Read-only by default. With --repair it writes
ONLY the Event table: every drifted event is rebuilt through EventSync.refresh, which re-reads its sources fresh, so a
write made since the scan is never undone. The sources are never modified; the anomalies are only reported.

Exit codes: 0 clean (or clean after a repair), 1 drift found and not repaired / drift remains / an item failed,
2 the tables belong to different environments.

Usage:
    python migrations/reconcile_events.py            # report
    python migrations/reconcile_events.py --repair   # fix Event to match the sources
"""
import argparse
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.events import compare, derive_all, link_anomalies, same_environment, source_ids  # noqa: E402
from repositories.ddb_session import calendar_table, club_match_table, event_table, tour_table  # noqa: E402
from repositories.event_repo_ddb import EventRepo, EventSources  # noqa: E402
from services.event_sync import EventSync  # noqa: E402

SHOWN = 20


def scan_all(table, **scan_kwargs) -> list[dict]:
    items, start = [], None
    while True:
        kwargs = {**scan_kwargs, **({"ExclusiveStartKey": start} if start else {})}
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        start = resp.get("LastEvaluatedKey")
        if not start:
            return items


def load(tables):
    calendars = scan_all(tables["Calendar"], ConsistentRead=True)
    tours = scan_all(tables["Tour"], ConsistentRead=True)
    matches = scan_all(tables["ClubMatch"], ConsistentRead=True)
    stored = scan_all(tables["Event"], ConsistentRead=True)
    expected = derive_all(calendars, tours, matches, datetime.now(timezone.utc).isoformat())
    print(f"{len(calendars)} calendar events, {len(tours)} tours, {len(matches)} club matches, "
          f"{len(expected)} expected events, {len(stored)} stored events")
    return calendars, tours, matches, expected, stored, compare(expected, stored)


def print_rows(label: str, rows: list) -> None:
    for row in rows[:SHOWN]:
        print(f"  {label} {row}")
    if len(rows) > SHOWN:
        print(f"  {label} ... and {len(rows) - SHOWN} more")


def print_drift(drift: dict) -> None:
    print(f"missing {len(drift['missing'])}, extra {len(drift['extra'])}, different {len(drift['different'])}")
    print_rows("MISSING  ", drift["missing"])
    print_rows("EXTRA    ", drift["extra"])
    print_rows("DIFFERENT", [f"{eid} fields={sorted(diff)}" for eid, diff in drift["different"]])


def print_anomalies(report: dict) -> None:
    print("Link anomalies (report only; the sources are never modified):")
    for key, ids in report.items():
        print(f"  {key}: {len(ids)}")
        print_rows(f"    {key}", ids)


def is_clean(drift: dict) -> bool:
    return not (drift["missing"] or drift["extra"] or drift["different"])


def repair(account_ids: dict[str, str], drifted: dict[str, dict]) -> int:
    """Refresh every drifted event through EventSync (fresh reads). Returns the failure count."""
    failures: list[str] = []
    sync = EventSync(EventRepo(), EventSources(),
                     alert=lambda **kw: failures.append(kw.get("detail_fields", {}).get("error", "?")))
    for event_id, item in drifted.items():
        sync.refresh(account_ids[event_id], **source_ids(item))
    for error in failures:
        print(f"  FAILED {error}")
    print(f"Repair: refreshed {len(drifted)} events, failed {len(failures)}")
    return len(failures)


def run(do_repair: bool) -> int:
    tables = {"Calendar": calendar_table(), "Tour": tour_table(), "ClubMatch": club_match_table(),
              "Event": event_table()}
    for label, table in tables.items():
        print(f"{label} table: {table.name}")
    if not same_environment(*(t.name for t in tables.values())):
        print("ABORT: the tables do not all belong to the same environment. Check the environment variables.")
        return 2
    calendars, tours, matches, expected, stored, drift = load(tables)
    print_drift(drift)
    print_anomalies(link_anomalies(calendars, tours, matches))
    if is_clean(drift):
        print("No drift.")
        return 0
    if not do_repair:
        print("Drift found. Re-run with --repair to fix the Event table (the sources are never modified).")
        return 1

    print(f"[REPAIR] writing to {tables['Event'].name} only")
    by_id = {e["id"]: e for e in stored}
    by_id.update({e["id"]: e for e in expected})  # prefer the derived ids, keep the stored ones for extras
    ids = set(drift["missing"]) | set(drift["extra"]) | {eid for eid, _ in drift["different"]}
    drifted = {eid: by_id[eid] for eid in sorted(ids)}
    unowned = [eid for eid, item in drifted.items() if not item.get("account_id")]
    for eid in unowned:
        print(f"  SKIPPED {eid}: no account_id, cannot be refreshed; fix or delete it by hand")
    drifted = {eid: item for eid, item in drifted.items() if eid not in unowned}
    failed = repair({eid: item["account_id"] for eid, item in drifted.items()}, drifted) + len(unowned)
    print("Re-checking with fresh scans:")
    *_, remaining = load(tables)
    print_drift(remaining)
    if is_clean(remaining) and not failed:
        print("No drift.")
        return 0
    print("Drift remains or items failed. Writes made while the repair ran can leave small drift: re-run.")
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare Event with Calendar, Tour and ClubMatch")
    parser.add_argument("--repair", action="store_true", help="Fix Event to match the sources")
    sys.exit(run(parser.parse_args().repair))


if __name__ == "__main__":
    main()

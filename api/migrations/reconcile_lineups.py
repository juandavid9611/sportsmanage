#!/usr/bin/env python3
"""
Script: Reconcile the lineup rows of Participation with ClubMatch.lineup

Rebuilds the expected lineup rows of every club match from fresh scans (event ids derived like the Event mirror) and
compares them with the stored lineup rows: missing, extra and different. It also reports the stat conflicts between a
called-up user's lineup row and their booker row of the same event (the two copies a linked match has today); those
are REPORT ONLY. Read-only by default; with --repair it re-syncs every drifted match through LineupSync (fresh reads),
writing only lineup rows of Participation.

Exit codes: 0 clean (or clean after a repair), 1 drift found and not repaired / drift remains / a match failed,
2 the tables belong to different environments.

Usage:
    python migrations/reconcile_lineups.py
    python migrations/reconcile_lineups.py --repair
"""
import argparse
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.events import event_id_for, group_all, same_environment  # noqa: E402
from core.lineups import LINEUP_SOURCE, lineup_drift, plan_lineup_rows, stat_conflicts  # noqa: E402
from repositories.club_roster_repo_ddb import ClubRosterRepo  # noqa: E402
from repositories.event_repo_ddb import EventSources  # noqa: E402
from repositories.participation_repo_ddb import ParticipationRepo  # noqa: E402
from services.lineup_sync import LineupSync  # noqa: E402
from migrations.backfill_lineups import scan_all, tables  # noqa: E402

SHOWN = 20


def load(named):
    now = datetime.now(timezone.utc).isoformat()
    calendars = scan_all(named["Calendar"], ConsistentRead=True)
    tours = scan_all(named["Tour"], ConsistentRead=True)
    matches = scan_all(named["ClubMatch"], ConsistentRead=True)
    roster = {r["id"]: r for r in scan_all(named["ClubRosterEntry"], ConsistentRead=True)}
    rows = scan_all(named["Participation"], ConsistentRead=True)
    event_of_match = {g.match["id"]: event_id_for(g) for g in group_all(calendars, tours, matches) if g.match}
    planned = [row for m in matches for row in plan_lineup_rows(m, roster, event_of_match[m["id"]], now)]
    stored = [r for r in rows if r.get("source") == LINEUP_SOURCE]
    print(f"{len(matches)} club matches, {len(planned)} expected lineup rows, {len(stored)} stored lineup rows")
    return planned, stored, rows, lineup_drift(planned, stored)


def print_drift(drift: dict) -> None:
    print(f"missing {len(drift['missing'])}, extra {len(drift['extra'])}, different {len(drift['different'])}")
    for label, ids in (("MISSING  ", drift["missing"]), ("EXTRA    ", drift["extra"]),
                       ("DIFFERENT", [f"{rid} fields={sorted(d)}" for rid, d in drift["different"]])):
        for row in ids[:SHOWN]:
            print(f"  {label} {row}")


def is_clean(drift: dict) -> bool:
    return not (drift["missing"] or drift["extra"] or drift["different"])


def run(do_repair: bool) -> int:
    named = tables()
    for label, table in named.items():
        print(f"{label} table: {table.name}")
    if not same_environment(*(t.name for t in named.values())):
        print("ABORT: the tables do not all belong to the same environment. Check the environment variables.")
        return 2
    planned, stored, rows, drift = load(named)
    print_drift(drift)
    conflicts = stat_conflicts(planned, rows)
    print(f"Stat conflicts lineup vs booker (report only): {len(conflicts)}")
    for event_id, user_id, fields in conflicts[:SHOWN]:
        print(f"  CONFLICT event={event_id} user={user_id} fields={fields}")
    if is_clean(drift):
        print("No drift.")
        return 0
    if not do_repair:
        print("Drift found. Re-run with --repair to re-sync the drifted matches (lineup rows only).")
        return 1
    by_id = {r["id"]: r for r in stored}
    by_id.update({r["id"]: r for r in planned})
    drifted = set(drift["missing"]) | set(drift["extra"]) | {rid for rid, _ in drift["different"]}
    failures: list[str] = []
    sync = LineupSync(ParticipationRepo(), EventSources(), ClubRosterRepo(),
                      alert=lambda **kw: failures.append(str(kw.get("detail_fields"))))
    per_account: dict[str, set[str]] = {}
    for rid in drifted:
        row = by_id[rid]
        per_account.setdefault(row["account_id"], set()).add(row.get("club_match_id") or rid.split("#")[1])
    for account_id, match_ids in sorted(per_account.items()):
        sync.sync_matches(account_id, match_ids)
    for failure in failures:
        print(f"  FAILED {failure}")
    print("Re-checking with fresh scans:")
    *_, remaining = load(named)
    print_drift(remaining)
    if is_clean(remaining) and not failures:
        print("No drift.")
        return 0
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare lineup rows of Participation with ClubMatch.lineup")
    parser.add_argument("--repair", action="store_true", help="Re-sync the drifted matches")
    sys.exit(run(parser.parse_args().repair))


if __name__ == "__main__":
    main()

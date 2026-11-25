#!/usr/bin/env python3
"""Compare, per workspace, what the overview's next-events list reads from GET /calendar and from GET /events.

Read-only. Prints the Calendar and Event table names first and exits 2 when they belong to different environments.
Exit 0 when every workspace matches, 1 when any differs. Prints ids and FIELD NAMES only, never names or texts.

    python migrations/compare_events_api.py                    # every account
    python migrations/compare_events_api.py --account <id> ... # only these accounts
"""
import argparse
import os
import sys
from collections import defaultdict

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.events import calendar_view, diff_by_id, next_events_projection, same_environment  # noqa: E402
from repositories.ddb_session import calendar_table, event_table  # noqa: E402
from repositories.event_repo_ddb import EventRepo  # noqa: E402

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


def as_calendar_item(raw: dict) -> dict:
    """The fields of a GET /calendar item that next-events reads (CalendarService._map_calendar_event renames)."""
    return {"id": raw.get("id"), "title": raw.get("title"), "start": raw.get("event_start"),
            "location": raw.get("event_location"), "description": raw.get("description"),
            "color": raw.get("color"), "participants": raw.get("participants")}


def run(account_ids: list[str] | None) -> int:
    cal_t, event_t = calendar_table(), event_table()
    print(f"Calendar table: {cal_t.name}")
    print(f"Event table: {event_t.name}")
    if not same_environment(cal_t.name, event_t.name):
        print("ABORT: the tables do not belong to the same environment. Check the environment variables.")
        return 2
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for raw in scan_all(cal_t, ConsistentRead=True):
        if raw.get("account_id") and raw.get("user_group") and (not account_ids or raw["account_id"] in account_ids):
            groups[(raw["account_id"], raw["user_group"])].append(as_calendar_item(raw))
    # Workspaces that only have Event rows (orphans after a calendar delete) must be reported too.
    for raw in scan_all(event_t, ConsistentRead=True):
        if (raw.get("account_id") and raw.get("workspace_id") and raw.get("calendar_event_id")
                and (not account_ids or raw["account_id"] in account_ids)):
            groups.setdefault((raw["account_id"], raw["workspace_id"]), [])
    repo, failed = EventRepo(), 0
    for (account_id, workspace_id), items in sorted(groups.items()):
        events = [calendar_view(e) for e in repo.list_by_workspace(workspace_id, account_id)
                  if e.get("calendar_event_id")]
        diff = diff_by_id(next_events_projection(items), next_events_projection(events))
        clean = not (diff["missing"] or diff["extra"] or diff["different"])
        print(f"{account_id}/{workspace_id}: {len(items)} calendar, {len(events)} events, "
              f"{'OK' if clean else 'DIFFERS'}")
        if clean:
            continue
        failed += 1
        for event_id in diff["missing"][:SHOWN]:
            print(f"  MISSING in Event {event_id}")
        for event_id in diff["extra"][:SHOWN]:
            print(f"  EXTRA in Event {event_id}")
        for event_id, fields in diff["different"][:SHOWN]:
            print(f"  DIFFERENT {event_id} fields={fields}")
    print(f"{len(groups)} workspaces, {failed} differ")
    return 1 if failed else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare next-events data from Calendar and Event (read-only)")
    parser.add_argument("--account", action="append", help="Only this account (repeatable)")
    sys.exit(run(parser.parse_args().account))


if __name__ == "__main__":
    main()

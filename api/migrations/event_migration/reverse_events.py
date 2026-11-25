#!/usr/bin/env python3
"""Rollback copy (remove-tour-term, "Rollback after step 10"): write the events the app changed back into the OLD
tables, as Calendar / Tour / ClubMatch items (legacy_model.invert). Writes existing tables: needs the owner's OK.

Only events with `app_written_at >= --since` are copied (put_item: the old item is replaced by the inverted one,
never another account's item). PITR must be ENABLED on the three old tables (exit 3); the dry run prints every write
(table, id and attribute names).
Events deleted in the app after the cut cannot be reversed (there is no tombstone): their old items stay as they
were at the copy and are listed by the reconcile. Likewise it cannot remove a side the event dropped after the cut
(for example the club match of an event that left its competition, or a calendar event that was deleted): the
inverted event no longer has that side, so its old item is left as it was. Dry run by default.

Usage:
    python -m migrations.event_migration.reverse_events --env prod --since 2026-12-01T03:00:00+00:00 \
        --i-have-owner-ok [--execute]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from botocore.exceptions import ClientError  # noqa: E402

from core.events import to_utc_iso  # noqa: E402
from migrations.event_migration import common  # noqa: E402
from migrations.event_migration.legacy_model import invert  # noqa: E402

_TARGET = {"calendar": "Calendar", "tour": "Tour", "match": "ClubMatch"}


def run(env: str, since: str, *, owner_ok: bool, execute: bool = False) -> int:
    if not owner_ok:
        print("ABORT: writing the old tables needs the owner's OK (--i-have-owner-ok).")
        return common.EXIT_ENV
    cut = to_utc_iso(since)
    if cut is None:
        print("ABORT: --since must be an ISO-8601 instant.")
        return common.EXIT_ENV
    names = {**common.table_names(common.SOURCE_TABLES), **common.table_names(common.CLUB_EVENT)}
    code = common.check_environment(names, env)
    if code:
        return code
    code = common.check_pitr(names[label] for label in common.SOURCE_TABLES)
    if code:
        return code
    changed = [e for e in common.scan_all(names["ClubEvent"])
               if e.get("app_written_at") and to_utc_iso(e["app_written_at"]) >= cut]
    writes = []
    for event in sorted(changed, key=lambda e: e["id"]):
        for kind, item in invert(event).items().items():
            if item:
                writes.append((_TARGET[kind], item))
    common.show("events written by the app since the cut", [e["id"] for e in changed])
    for label, item in writes:
        print(f"  {label} put {item['id']}: {sorted(item)}")
    print(f"{len(writes)} old items to write")
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute to apply.")
        return common.EXIT_OK
    refused = []
    for label, item in writes:
        try:  # never over another account's item
            common.table(names[label]).put_item(
                Item=item, ConditionExpression="attribute_not_exists(id) OR account_id = :acc",
                ExpressionAttributeValues={":acc": item["account_id"]})
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
            refused.append(f"{label} {item['id']}")
    print(f"wrote {len(writes) - len(refused)} items into the old tables")
    if refused:
        common.show("refused (another account's item)", refused)
        return common.EXIT_DRIFT
    return common.EXIT_OK


def main() -> None:
    parser = argparse.ArgumentParser(description="Copy app-written events back into Calendar/Tour/ClubMatch")
    parser.add_argument("--env", choices=("dev", "prod"), required=True)
    parser.add_argument("--since", required=True)
    parser.add_argument("--i-have-owner-ok", dest="owner_ok", action="store_true")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    sys.exit(run(args.env, args.since, owner_ok=args.owner_ok, execute=args.execute))


if __name__ == "__main__":
    main()

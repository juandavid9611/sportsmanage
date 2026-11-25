#!/usr/bin/env python3
"""Copy the old event model (Calendar + Tour + ClubMatch) into the canonical ClubEvent table (remove-tour-term, M.1).

Reads the LIVE old tables (strongly consistent scans), groups and builds the events (legacy_model), and prints the
counts by origin (calendar, detail_only, match_only), the link anomalies, the divergent_* lists, the events without a
start (no_start) and the unmapped attribute names. Ids and field names only, never values.

  (default)              dry run: writes nothing.
  --execute              create-only (attribute_not_exists(id)); a rerun creates 0.
  --execute --refresh    the delta of M-prod step 7, ONLY while the API Lambda has EVENT_WRITES=frozen (read with
                         --function, refused otherwise, exit 4): creates missing events; overwrites an event only
                         when its stored migration_digest differs from the fresh one AND it has no app_written_at;
                         deletes an event only when it has a migration_digest, no app_written_at and its sources are
                         gone. Anything else is a conflict (exit 1).
Exit codes: 0 ok, 1 conflicts, 2 environment mismatch, 3 PITR not enabled, 4 not frozen.

Usage:
    python -m migrations.event_migration.migrate_events --env dev
    python -m migrations.event_migration.migrate_events --env dev --execute
    python -m migrations.event_migration.migrate_events --env prod --execute --refresh --function jmanage-api-prod
"""
import argparse
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Callable

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from botocore.exceptions import ClientError  # noqa: E402

from migrations.event_migration import common  # noqa: E402
from migrations.event_migration.legacy_model import (  # noqa: E402
    build_event, group_all, link_anomalies, origin, unknown_attributes,
)


def load(names: dict[str, str], now: str):
    """Fresh scans -> (built events by id, groups by id, anomalies)."""
    calendars, tours, matches = (common.scan_all(names[label]) for label in ("Calendar", "Tour", "ClubMatch"))
    groups = group_all(calendars, tours, matches)
    built, by_id = {}, {}
    for group in groups:
        event = build_event(group, now)
        built[event["id"]] = event
        by_id[event["id"]] = group
    return built, by_id, link_anomalies(calendars, tours, matches)


def report(built: dict, groups: dict, anomalies: dict, now: str | None = None) -> None:
    print("Events by origin:")
    for name, count in sorted(Counter(origin(g) for g in groups.values()).items()):
        print(f"  {name}: {count}")
    future = [i for i, g in groups.items() if origin(g) == "match_only" and now
              and (built[i].get("start_at") or "") > now]
    print(f"  match_only with a future start (no details until put on the calendar): {len(future)}")
    print("Anomalies (ids):")
    for key, ids in anomalies.items():
        if ids:
            common.show(key, ids)
    common.show("no_start", sorted(e["id"] for e in built.values() if "start_at" not in e))
    unknown = Counter()
    for group in groups.values():
        for kind, attrs in unknown_attributes(group).items():
            unknown.update(f"{kind}.{a}" for a in attrs)
    if unknown:
        print("Unmapped stored attributes (names, count of items):")
        for name, count in sorted(unknown.items()):
            print(f"  {name}: {count}")


def plan_refresh(built: dict[str, dict], stored: dict[str, dict]) -> dict[str, list[str]]:
    """What the delta refresh does with every id (pure)."""
    plan: dict[str, list[str]] = {"create": [], "overwrite": [], "delete": [], "unchanged": [], "conflict": []}
    for event_id, event in built.items():
        current = stored.get(event_id)
        if current is None:
            plan["create"].append(event_id)
        elif current.get("migration_digest") == event["migration_digest"]:
            plan["unchanged"].append(event_id)
        elif current.get("app_written_at") or "migration_digest" not in current:
            plan["conflict"].append(event_id)  # the app wrote it (or created it) and its sources changed too
        else:
            plan["overwrite"].append(event_id)
    for event_id, current in stored.items():
        if event_id in built or "migration_digest" not in current:
            continue  # an event created by the app after the migration is never the copy's business
        plan["conflict" if current.get("app_written_at") else "delete"].append(event_id)
    return {key: sorted(ids) for key, ids in plan.items()}


def _conditional(write: Callable[[], Any]) -> bool:
    try:
        write()
        return True
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def run(env: str, *, execute: bool = False, refresh: bool = False, function: str | None = None,
        read_event_writes: Callable[[str | None], str | None] = common.lambda_event_writes,
        now: str | None = None) -> int:
    names = {**common.table_names(common.SOURCE_TABLES), **common.table_names(common.CLUB_EVENT)}
    code = common.check_environment(names, env)
    if code:
        return code
    code = common.check_pitr(names.values())
    if code:
        return code
    if refresh:
        if not execute:
            print("ABORT: --refresh is only valid with --execute.")
            return common.EXIT_ENV
        mode = read_event_writes(function)
        if (mode or "").strip().lower() != "frozen":
            print(f"ABORT: --refresh needs EVENT_WRITES=frozen on the API Lambda (got {mode!r}).")
            return common.EXIT_NOT_FROZEN
    now = now or datetime.now(timezone.utc).isoformat()
    built, groups, anomalies = load(names, now)
    report(built, groups, anomalies, now)
    stored = {item["id"]: item for item in common.scan_all(names["ClubEvent"])}
    plan = plan_refresh(built, stored)
    target = common.table(names["ClubEvent"])
    if not refresh:
        print(f"create-only: {len(plan['create'])} to create, {len(built) - len(plan['create'])} already exist")
        if not execute:
            print("[DRY RUN] Nothing written. Run with --execute to apply.")
            return common.EXIT_OK
        created = sum(_conditional(lambda e=built[i]: target.put_item(
            Item=e, ConditionExpression="attribute_not_exists(id)")) for i in plan["create"])
        print(f"created {created}, already existed {len(built) - created}")
        return common.EXIT_OK

    conflicts = list(plan["conflict"])
    done = Counter()
    for event_id in plan["create"]:
        ok = _conditional(lambda e=built[event_id]: target.put_item(
            Item=e, ConditionExpression="attribute_not_exists(id)"))
        done["create" if ok else "conflict"] += 1
        if not ok:
            conflicts.append(event_id)
    for event_id in plan["overwrite"]:
        old = stored[event_id]["migration_digest"]
        ok = _conditional(lambda e=built[event_id], d=old: target.put_item(
            Item=e, ConditionExpression="migration_digest = :d AND attribute_not_exists(app_written_at)",
            ExpressionAttributeValues={":d": d}))
        done["overwrite" if ok else "conflict"] += 1
        if not ok:
            conflicts.append(event_id)
    for event_id in plan["delete"]:
        ok = _conditional(lambda i=event_id, d=stored[event_id]["migration_digest"]: target.delete_item(
            Key={"id": i}, ConditionExpression="migration_digest = :d AND attribute_not_exists(app_written_at)",
            ExpressionAttributeValues={":d": d}))
        done["delete" if ok else "conflict"] += 1
        if not ok:
            conflicts.append(event_id)
    print(f"refresh: created {done['create']}, overwritten {done['overwrite']}, deleted {done['delete']}, "
          f"unchanged {len(plan['unchanged'])}")
    if conflicts:
        common.show("conflict", sorted(set(conflicts)))
        return common.EXIT_DRIFT
    return common.EXIT_OK


def main() -> None:
    parser = argparse.ArgumentParser(description="Copy Calendar + Tour + ClubMatch into ClubEvent")
    parser.add_argument("--env", choices=("dev", "prod"), required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--function", help="API Lambda name (read-only check of EVENT_WRITES for --refresh)")
    args = parser.parse_args()
    sys.exit(run(args.env, execute=args.execute, refresh=args.refresh, function=args.function))


if __name__ == "__main__":
    main()

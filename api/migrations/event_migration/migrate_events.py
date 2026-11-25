#!/usr/bin/env python3
"""Copy the old event model (Calendar + Tour + ClubMatch) into the canonical ClubEvent table (remove-tour-term, M.1).

Reads the LIVE old tables (strongly consistent scans), groups and builds the events (legacy_model), and prints the
counts by origin (calendar, detail_only, match_only), the link anomalies, the divergent_* lists, the events without a
start (no_start) and the unmapped attribute names. Ids and field names only, never values.

  (default)              dry run: writes nothing.
  --execute              create-only (attribute_not_exists(id)); a rerun creates 0.
  --refresh              preview of the delta: prints the refresh plan (creates, overwrites, deletes, conflicts).
  --execute --refresh    the delta of M-prod step 7, ONLY while the API Lambda given with --function has
                         EVENT_WRITES=frozen (exit 4 otherwise) and serves this ClubEvent table (exit 2 otherwise):
                         creates missing events; overwrites an event only when its stored migration_digest differs
                         from the fresh one AND it has no app_written_at; deletes a copied event without
                         app_written_at when ALL its legacy sources are gone, or (delete_stale) when every one of its
                         live legacy ids is claimed by a new event whose own write succeeds (the claimers are written
                         first, the stale copies deleted after). Anything else is a conflict (exit 1).
  --execute (create-only) never creates an event whose legacy ids a stored copy holds: it is listed as
                         needs_refresh, for step 7.
The digest includes legacy_model.BUILD_VERSION: copies made by an older build (version 1, the R2 release) read as
changed, so --execute --refresh (frozen) rewrites those without an app write; the app-written ones are conflicts.
The dry run also counts the owner decisions of 2026-11-26 (friendly_reclassified, amistoso_in_training,
description_from_title, title_not_preserved, category_mapped).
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
    build_event, group_all, link_anomalies, migration_notes, origin, unknown_attributes,
)


_TYPES = {"calendar": {"participants": dict}, "tour": {"bookers": dict, "scores": dict, "images": list,
                                                       "services": list, "tags": list, "tour_guides": list},
          "match": {"lineup": dict}}


# What the build decides that the owner sees (legacy_model.classify): every count is printed, also when 0.
DECISION_NOTES = ("friendly_reclassified", "amistoso_in_training", "description_from_title", "title_not_preserved",
                  "category_mapped")


def malformed(group) -> list[str]:
    """`<kind>.<attribute>` of the values the Event cannot keep as they are (wrong type): reported, never guessed."""
    out = []
    for kind, item in group.items().items():
        for attr, kind_type in _TYPES[kind].items():
            if item and item.get(attr) is not None and not isinstance(item[attr], kind_type):
                out.append(f"{kind}.{attr}")
        if item and item.get("created_at") is not None and not isinstance(item["created_at"], str):
            out.append(f"{kind}.created_at")
    return out


def load(names: dict[str, str], now: str):
    """Fresh scans -> (built events by id, groups by id, anomalies, live source ids). A group without an account id
    and a second group that builds an id already built are skipped and reported (no KeyError, no overwrite)."""
    calendars, tours, matches = (common.scan_all(names[label]) for label in ("Calendar", "Tour", "ClubMatch"))
    anomalies = link_anomalies(calendars, tours, matches)
    anomalies.update({"no_account": [], "duplicate_id": [], "malformed": []})
    built, by_id = {}, {}
    decisions: dict[str, list[str]] = {key: [] for key in DECISION_NOTES}
    for group in group_all(calendars, tours, matches):
        source = group.calendar or group.tour or group.match
        if not source.get("account_id"):
            anomalies["no_account"].append(source.get("id"))
            continue
        event = build_event(group, now)
        if event["id"] in built:
            anomalies["duplicate_id"].append(event["id"])
            continue
        built[event["id"]] = event
        by_id[event["id"]] = group
        anomalies["malformed"] += [f"{event['id']} {field}" for field in malformed(group)]
        for note in migration_notes(group):
            decisions[note].append(event["id"])
    live = {"calendar": {c["id"] for c in calendars if c.get("id")}, "tour": {t["id"] for t in tours if t.get("id")},
            "match": {m["id"] for m in matches if m.get("id")}}
    anomalies.update({f"decision:{k}": v for k, v in decisions.items()})
    return built, by_id, {k: sorted(v) for k, v in anomalies.items()}, live


def report(built: dict, groups: dict, anomalies: dict, now: str | None = None) -> None:
    print("Events by origin:")
    for name, count in sorted(Counter(origin(g) for g in groups.values()).items()):
        print(f"  {name}: {count}")
    future = [i for i, g in groups.items() if origin(g) == "match_only" and now
              and (built[i].get("start_at") or "") > now]
    print(f"  match_only with a future start (no details until put on the calendar): {len(future)}")
    print("Owner decisions of 2026-11-26 (ids):")
    for key in DECISION_NOTES:
        common.show(key, anomalies.get(f"decision:{key}", []))
    print("Anomalies (ids):")
    for key, ids in anomalies.items():
        if ids and not key.startswith("decision:"):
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


def _live_legacy_ids(event: dict, live: dict[str, set]) -> set[tuple[str, str]]:
    """The legacy ids of a stored event that still exist in the live old tables."""
    out = set()
    if event.get("calendar_event_id") in live["calendar"]:
        out.add(("calendar_event_id", event["calendar_event_id"]))
    if event.get("club_match_id") in live["match"]:
        out.add(("club_match_id", event["club_match_id"]))
    if event["id"] in live["tour"]:
        out.add(("tour", event["id"]))
    return out


def _claims(built: dict[str, dict]) -> dict[tuple[str, str], str]:
    """Legacy id -> the built event that holds it."""
    claimed: dict[tuple[str, str], str] = {}
    for event_id, event in built.items():
        for key in ("calendar_event_id", "club_match_id"):
            if event.get(key):
                claimed[(key, event[key])] = event_id
        claimed[("tour", event_id)] = event_id
    return claimed


def stale_claimers(current: dict, built: dict[str, dict], live: dict[str, set]) -> set[str]:
    """The built events that hold the live legacy ids of a stored copy."""
    claimed = _claims(built)
    return {claimed[ref] for ref in _live_legacy_ids(current, live) if ref in claimed} - {current["id"]}


def plan_refresh(built: dict[str, dict], stored: dict[str, dict], live: dict[str, set] | None = None
                 ) -> dict[str, list[str]]:
    """What the delta refresh does with every id (pure).

    - A built event: created when missing, untouched on the same digest, overwritten on a changed digest without
      app writes, else a conflict. A create or overwrite whose legacy calendar or match id is held by another
      stored item that stays is a conflict on both (never two items for one legacy id).
    - A stored copy no longer built (no app write): `delete` when its legacy sources are all gone; `delete_stale`
      when every one of its live legacy ids is claimed by another built event AND every such claimer ends in
      create, overwrite or unchanged (the old code re-paired it between the copy and the refresh, so the event
      now lives under the new id). Otherwise a conflict, and then its claimers are conflicts too (repeated until
      nothing changes)."""
    live = live or {"calendar": set(), "tour": set(), "match": set()}
    claimed = _claims(built)
    base_conflict, delete, stale = [], [], set()
    for event_id, current in stored.items():
        if event_id in built or "migration_digest" not in current:
            continue  # an event created by the app after the migration is never the copy's business
        alive = _live_legacy_ids(current, live)
        if current.get("app_written_at"):
            base_conflict.append(event_id)
        elif not alive:
            delete.append(event_id)
        elif all(claimed.get(ref) not in (None, event_id) for ref in alive):
            stale.add(event_id)
        else:
            base_conflict.append(event_id)
    while True:
        plan: dict[str, list[str]] = {"create": [], "overwrite": [], "delete": list(delete),
                                      "delete_stale": sorted(stale), "unchanged": [], "conflict": list(base_conflict)}
        leaving = set(delete) | stale
        held = {}
        for event_id, current in stored.items():
            if event_id in leaving:
                continue
            for key in ("calendar_event_id", "club_match_id"):
                if current.get(key):
                    held[(key, current[key])] = event_id
        for event_id, event in built.items():
            current = stored.get(event_id)
            owners = {held.get((k, event.get(k))) for k in ("calendar_event_id", "club_match_id") if event.get(k)}
            owners -= {None, event_id}
            if current is not None and current.get("migration_digest") == event["migration_digest"] and not owners:
                plan["unchanged"].append(event_id)
            elif owners:
                plan["conflict"] += [event_id, *owners]
            elif current is None:
                plan["create"].append(event_id)
            elif current.get("app_written_at") or "migration_digest" not in current:
                plan["conflict"].append(event_id)  # the app wrote it (or created it) and its sources changed too
            else:
                plan["overwrite"].append(event_id)
        conflict = set(plan["conflict"])
        unsafe = {sid for sid in stale if stale_claimers(stored[sid], built, live) & conflict}
        if not unsafe:
            return {key: sorted(set(ids)) for key, ids in plan.items()}
        stale -= unsafe
        base_conflict += sorted(unsafe)


def _conditional(write: Callable[[], Any]) -> bool:
    try:
        write()
        return True
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def _check_frozen(env: dict | None, table_name: str) -> int:
    env = env or {}
    if (env.get("EVENT_WRITES") or "").strip().lower() != "frozen":
        print(f"ABORT: --execute --refresh needs EVENT_WRITES=frozen on the API Lambda (got {env.get('EVENT_WRITES')!r}).")
        return common.EXIT_NOT_FROZEN
    if env.get("CLUB_EVENT_TABLE_NAME") != table_name:
        print("ABORT: that Lambda serves another ClubEvent table than the one being refreshed.")
        return common.EXIT_ENV
    return common.EXIT_OK


def run(env: str, *, execute: bool = False, refresh: bool = False, function: str | None = None,
        read_lambda_env: Callable[[str | None], dict | None] = common.lambda_environment,
        now: str | None = None) -> int:
    names = {**common.table_names(common.SOURCE_TABLES), **common.table_names(common.CLUB_EVENT)}
    code = common.check_environment(names, env)
    if code:
        return code
    code = common.check_pitr(names.values())
    if code:
        return code
    if refresh and execute:
        code = _check_frozen(read_lambda_env(function), names["ClubEvent"])
        if code:
            return code
    now = now or datetime.now(timezone.utc).isoformat()
    built, groups, anomalies, live = load(names, now)
    report(built, groups, anomalies, now)
    stored = {item["id"]: item for item in common.scan_all(names["ClubEvent"])}
    plan = plan_refresh(built, stored, live)
    target = common.table(names["ClubEvent"])
    if not refresh:
        held = {(k, item[k]) for item in stored.values() for k in ("calendar_event_id", "club_match_id") if item.get(k)}
        missing = [i for i in built if i not in stored]
        # An event whose legacy ids a stored copy holds is the same event under a new id: only the refresh (while
        # frozen) may replace that copy, so create-only never writes it next to it.
        needs_refresh = sorted(i for i in missing if any((k, built[i].get(k)) in held
                                                         for k in ("calendar_event_id", "club_match_id")))
        to_create = [i for i in missing if i not in needs_refresh]
        print(f"create-only: {len(to_create)} to create, {len(built) - len(missing)} already exist")
        common.show("needs_refresh", needs_refresh)
        if not execute:
            print("[DRY RUN] Nothing written. Run with --execute to apply.")
            return common.EXIT_OK
        created = sum(_conditional(lambda e=built[i]: target.put_item(
            Item=e, ConditionExpression="attribute_not_exists(id)")) for i in to_create)
        print(f"created {created}, already existed {len(built) - len(missing)}")
        return common.EXIT_OK

    print("refresh plan:")
    for key in ("create", "overwrite", "delete", "delete_stale", "conflict"):
        common.show(key, plan[key])
    print(f"  unchanged: {len(plan['unchanged'])}")
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute --refresh (while frozen) to apply.")
        return common.EXIT_DRIFT if plan["conflict"] else common.EXIT_OK
    conflicts = list(plan["conflict"])
    done = Counter()
    failed: set[str] = set()
    for event_id in plan["create"]:  # the claimers' writes first ...
        ok = _conditional(lambda e=built[event_id]: target.put_item(
            Item=e, ConditionExpression="attribute_not_exists(id)"))
        done["create" if ok else "conflict"] += 1
        if not ok:
            conflicts.append(event_id)
            failed.add(event_id)
    for event_id in plan["overwrite"]:
        old = stored[event_id]["migration_digest"]
        ok = _conditional(lambda e=built[event_id], d=old: target.put_item(
            Item=e, ConditionExpression="migration_digest = :d AND attribute_not_exists(app_written_at)",
            ExpressionAttributeValues={":d": d}))
        done["overwrite" if ok else "conflict"] += 1
        if not ok:
            conflicts.append(event_id)
            failed.add(event_id)
    # ... then the deletes; a stale copy goes only when every event that claims its ids was written.
    stale_ok = []
    for event_id in plan["delete_stale"]:
        if stale_claimers(stored[event_id], built, live) & failed:
            conflicts.append(event_id)
        else:
            stale_ok.append(event_id)
    for event_id in plan["delete"] + stale_ok:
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

#!/usr/bin/env python3
"""Fix forward for a one-sided pointer pair the owner wants as ONE event (remove-tour-term, section 12).

Merges event B into event A (same account; never two calendar events, never two matches): A keeps everything
useful of B (B's calendar side when A has none (D12), B's match when A has none, any field A lacks, the union of
bookers and participants with A's entry winning, the details marker), B's Participation rows are repointed to A
(booker rows get the id "A#<user>"; lineup rows keep their id and take event_id A), then B is deleted. PITR must be
ENABLED on ClubEvent and Participation (exit 3); the dry run prints every write (ids and field names). Run it while
writes are frozen. A is written only if neither event changed since it was read (one transaction), the rows are
repointed next, B is deleted last only if it did not change meanwhile: a conflict exits 1 and a rerun completes
the merge (every step is idempotent). A rerun keeps A's entries where both have one: a change made to B in between
is not carried over for those keys. A competition match never ends in another workspace than the side that held it
(exit 2). Writes ClubEvent and Participation: needs the owner's OK. Dry run by default.

Usage:
    python -m migrations.event_migration.merge_events --env prod --keep A --absorb B --i-have-owner-ok [--execute]
"""
import argparse
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from botocore.exceptions import ClientError  # noqa: E402

from core.participation_legacy import is_booker_row, participation_id  # noqa: E402
from migrations.event_migration import common  # noqa: E402

_MATCH_FIELDS = ("club_match_id", "competition_id", "opponent", "lineup")
# What the calendar side holds (D12: the calendar wins for scheduling, so a calendar-only B gives its scheduling).
_CALENDAR_FIELDS = ("calendar_event_id", "title", "start_at", "end_at", "all_day", "location", "description",
                    "color", "category", "type", "workspace_id")
_NEVER_COPIED = {"id", "account_id", "migrated_at", "migration_digest", "created_at", "updated_at", "app_written_at"}


def merged(keep: dict, absorb: dict, now: str) -> dict:
    """The kept event after absorbing the other one (pure). Nothing useful of B is lost: B's calendar side wins
    when A has none (D12), every other field A lacks is taken from B, bookers and participants are united (A's
    entry wins), the details marker is True when either had details."""
    out = dict(keep)
    if absorb.get("calendar_event_id") and not keep.get("calendar_event_id"):
        out.update({f: absorb[f] for f in _CALENDAR_FIELDS if f in absorb})
    if absorb.get("club_match_id") and not keep.get("club_match_id"):
        out.update({f: absorb[f] for f in _MATCH_FIELDS if f in absorb})
    for field, value in absorb.items():
        if field not in out and field not in _NEVER_COPIED:
            out[field] = value
    for name in ("bookers", "participants"):
        values = {**(absorb.get(name) or {}), **(keep.get(name) or {})}
        if values:
            out[name] = values
    out["has_details"] = keep.get("has_details") is True or absorb.get("has_details") is True
    out["created_at"] = min(v for v in (keep.get("created_at"), absorb.get("created_at"), now) if v)
    out["updated_at"] = now
    out["app_written_at"] = now
    return out


def _unchanged(event: dict, placeholder: str) -> tuple[str, dict]:
    """A condition that holds only while the item's updated_at is the one read."""
    if event.get("updated_at") is None:
        return "attribute_not_exists(updated_at)", {}
    return f"updated_at = {placeholder}", {placeholder: event["updated_at"]}


def run(env: str, keep_id: str, absorb_id: str, *, owner_ok: bool, execute: bool = False,
        now: str | None = None) -> int:
    if not owner_ok:
        print("ABORT: writing ClubEvent and Participation needs the owner's OK (--i-have-owner-ok).")
        return common.EXIT_ENV
    names = {**common.table_names(common.CLUB_EVENT), "Participation": os.environ.get("PARTICIPATION_TABLE_NAME")}
    code = common.check_environment(names, env)
    if code:
        return code
    code = common.check_pitr(names.values())
    if code:
        return code
    events = common.table(names["ClubEvent"])
    keep = events.get_item(Key={"id": keep_id}, ConsistentRead=True).get("Item")
    absorb = events.get_item(Key={"id": absorb_id}, ConsistentRead=True).get("Item")
    if not keep or not absorb or keep_id == absorb_id or keep.get("account_id") != absorb.get("account_id"):
        print("ABORT: both events must exist, be different and belong to the same account.")
        return common.EXIT_ENV
    if keep.get("club_match_id") and absorb.get("club_match_id"):
        print("ABORT: both events are matches; merge their lineups by hand.")
        return common.EXIT_ENV
    if keep.get("calendar_event_id") and absorb.get("calendar_event_id"):
        print("ABORT: both events are on the calendar; that is not a one-sided pair.")
        return common.EXIT_ENV
    from repositories.participation_repo_ddb import ParticipationRepo
    repo = ParticipationRepo()
    account_id = keep["account_id"]
    rows = repo.list_by_event(absorb_id, account_id)
    now = now or datetime.now(timezone.utc).isoformat()
    item = merged(keep, absorb, now)
    match_side = keep if keep.get("club_match_id") else absorb
    if item.get("competition_id") and item.get("workspace_id") != match_side.get("workspace_id"):
        print("ABORT: the merge would move a competition match to another workspace; fix the workspace first.")
        return common.EXIT_ENV
    changed = sorted(f for f in item if item.get(f) != keep.get(f))
    print(f"ClubEvent put {keep_id}: fields {changed}")
    print(f"ClubEvent delete {absorb_id}")
    plan = []
    for row in rows:
        if is_booker_row(row):
            new_id = participation_id(keep_id, row["user_id"])
            plan.append(("create", new_id, {**row, "id": new_id, "event_id": keep_id, "updated_at": now}))
            plan.append(("delete", row["id"], None))
        else:
            plan.append(("update", row["id"], {**row, "event_id": keep_id, "updated_at": now}))
    for action, row_id, _ in plan:
        print(f"Participation {action} {row_id}")
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute to apply.")
        return common.EXIT_OK
    # 1. A, only if neither A nor B changed since they were read (one transaction: nothing half-written).
    from repositories.ddb_transactions import TransactionConflict, transact_write
    keep_seen, keep_values = _unchanged(keep, ":ka")
    absorb_seen, absorb_values = _unchanged(absorb, ":ba")
    try:
        transact_write([
            {"Put": {"TableName": events.name, "Item": item,
                     "ConditionExpression": f"attribute_exists(id) AND account_id = :acc AND {keep_seen}",
                     "ExpressionAttributeValues": {":acc": account_id, **keep_values}}},
            {"ConditionCheck": {"TableName": events.name, "Key": {"id": absorb_id},
                                "ConditionExpression": f"account_id = :acc AND {absorb_seen}",
                                "ExpressionAttributeValues": {":acc": account_id, **absorb_values}}},
        ])
    except TransactionConflict:
        print(f"ABORT: {keep_id} or {absorb_id} changed since they were read; nothing written. Rerun.")
        return common.EXIT_DRIFT
    # 2. The rows (idempotent: a rerun repoints what is left).
    for action, row_id, row in plan:
        if action == "create":
            repo.create_if_absent(row)
        elif action == "delete":
            repo.delete(row_id, account_id)
        else:
            repo.upsert(row)
    # 3. B, only if it did not change meanwhile; otherwise a rerun merges its new state and finishes.
    try:
        events.delete_item(Key={"id": absorb_id}, ConditionExpression=f"account_id = :acc AND {absorb_seen}",
                           ExpressionAttributeValues={":acc": account_id, **absorb_values})
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise
        print(f"STOPPED: {absorb_id} changed during the merge; {keep_id} and the rows are merged so far. Rerun to "
              f"finish (A's entries win where both have one).")
        return common.EXIT_DRIFT
    print(f"merged: {absorb_id} deleted, {len(rows)} rows repointed")
    return common.EXIT_OK


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge two events into one (owner OK)")
    parser.add_argument("--env", choices=("dev", "prod"), required=True)
    parser.add_argument("--keep", required=True)
    parser.add_argument("--absorb", required=True)
    parser.add_argument("--i-have-owner-ok", dest="owner_ok", action="store_true")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    sys.exit(run(args.env, args.keep, args.absorb, owner_ok=args.owner_ok, execute=args.execute))


if __name__ == "__main__":
    main()

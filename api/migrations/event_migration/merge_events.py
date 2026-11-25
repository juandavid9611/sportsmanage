#!/usr/bin/env python3
"""Fix forward for a one-sided pointer pair the owner wants as ONE event (remove-tour-term, section 12).

Merges event B into event A (same account): B's bookers and participants are added to A (A's entry wins when both
have the user), A takes B's match (club_match_id, competition, opponent, lineup) when it has none, B's Participation
rows are repointed to A (booker rows get the id "A#<user>"; lineup rows keep their id and take event_id A), then B is
deleted. Writes ClubEvent and Participation: needs the owner's OK. Dry run by default.

Usage:
    python -m migrations.event_migration.merge_events --env prod --keep A --absorb B --i-have-owner-ok [--execute]
"""
import argparse
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from core.participation import is_booker_row, participation_id  # noqa: E402
from migrations.event_migration import common  # noqa: E402

_MATCH_FIELDS = ("club_match_id", "competition_id", "opponent", "lineup")


def merged(keep: dict, absorb: dict, now: str) -> dict:
    """The kept event after absorbing the other one (pure)."""
    out = dict(keep)
    for name in ("bookers", "participants"):
        values = {**(absorb.get(name) or {}), **(keep.get(name) or {})}
        if values:
            out[name] = values
    if not keep.get("club_match_id") and absorb.get("club_match_id"):
        out.update({f: absorb[f] for f in _MATCH_FIELDS if f in absorb})
    out["updated_at"] = now
    out["app_written_at"] = now
    return out


def run(env: str, keep_id: str, absorb_id: str, *, owner_ok: bool, execute: bool = False,
        now: str | None = None) -> int:
    if not owner_ok:
        print("ABORT: writing ClubEvent and Participation needs the owner's OK (--i-have-owner-ok).")
        return common.EXIT_ENV
    names = {**common.table_names(common.CLUB_EVENT), "Participation": os.environ.get("PARTICIPATION_TABLE_NAME")}
    code = common.check_environment(names, env)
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
    from repositories.participation_repo_ddb import ParticipationRepo
    repo = ParticipationRepo()
    account_id = keep["account_id"]
    rows = repo.list_by_event(absorb_id, account_id)
    now = now or datetime.now(timezone.utc).isoformat()
    print(f"merge {absorb_id} into {keep_id}: {len(rows)} Participation rows to repoint")
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute to apply.")
        return common.EXIT_OK
    events.put_item(Item=merged(keep, absorb, now))
    for row in rows:
        if is_booker_row(row):
            new_id = participation_id(keep_id, row["user_id"])
            repo.create_if_absent({**row, "id": new_id, "event_id": keep_id, "updated_at": now})
            repo.delete(row["id"], account_id)
        else:
            repo.upsert({**row, "event_id": keep_id, "updated_at": now})
    events.delete_item(Key={"id": absorb_id})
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

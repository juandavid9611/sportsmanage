#!/usr/bin/env python3
"""
Script: Load the reserved jersey numbers of the shop (docs/superpowers/plans/2026-12-02-shop-jersey-numbers.md).

A reserved number can be claimed in the shop only by its owner (one or two user ids: a person with two accounts).
The file (personal data: keep it OUTSIDE the repo; a path inside the repo is refused) maps each workspace of the
account to its reserved numbers:

    {"<workspace_id>": [{"number": 2, "user_ids": ["<uuid>"]}, {"number": 9, "user_ids": ["<uuid>", "<uuid2>"]}]}

Everything is validated before any write: the workspace belongs to the account, every number is an integer 0..99
and appears once per workspace, every user has 1 or 2 distinct ids that exist and are ACTIVE members of that
workspace, and a user holds at most one reserved number per workspace. Writes are create-only
(`attribute_not_exists(id)`). An existing claim held by (or reserved for) one of the file's users is UPGRADED: it
gets `reserved = true` and the file's owners (the current holder is never removed), keeping its state and orders,
so cancelling that order gives the number back to its owner; this also applies a second id added to the file later.
A claim of another player is a CONFLICT to resolve by hand, never overwritten. A rerun reports "already loaded".
Dry run by default.

Usage:
    python migrations/load_reserved_jersey_numbers.py --account-id vittoriacd --file ~/sportsmanage-exports/r.json
    python migrations/load_reserved_jersey_numbers.py --account-id vittoriacd --file ... --execute
    (non-dev tables also need --i-have-owner-ok)

Env: ORDER_TABLE_NAME, USER_TABLE_NAME, MEMBERSHIPS_TABLE_NAME, WORKSPACE_TABLE_NAME.
Exit: 0 ok, 1 invalid file or conflicts, 2 refused (tables, environment, file location).
"""
import argparse
import json
import os
import sys
from pathlib import Path

from botocore.exceptions import ClientError
from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.charge_subject import same_environment  # noqa: E402
from core.jersey_numbers import JerseyNumberError, claim_id, owners, parse_number  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
TABLE_ENV = ("ORDER_TABLE_NAME", "USER_TABLE_NAME", "MEMBERSHIPS_TABLE_NAME", "WORKSPACE_TABLE_NAME")
MAX_USER_IDS = 2


def parse_file(data) -> tuple[dict[str, list[tuple[int, list[str]]]], list[str]]:
    """Shape checks only (no DB): `({workspace: [(number, user_ids)]}, errors)`."""
    errors: list[str] = []
    plan: dict[str, list[tuple[int, list[str]]]] = {}
    if not isinstance(data, dict) or not data:
        return {}, ["the file must be an object {workspace_id: [{number, user_ids}]}"]
    for workspace_id, rows in data.items():
        where = f"workspace {workspace_id!r}"
        if not isinstance(workspace_id, str) or not workspace_id.strip() or "#" in workspace_id:
            errors.append(f"{where}: invalid workspace id")
            continue
        if not isinstance(rows, list):
            errors.append(f"{where}: must be a list")
            continue
        seen_numbers: dict[int, int] = {}
        seen_users: dict[str, int] = {}
        entries = []
        for index, row in enumerate(rows):
            at = f"{where} [{index}]"
            if not isinstance(row, dict) or set(row) - {"number", "user_ids"}:
                errors.append(f"{at}: must be {{number, user_ids}} only")
                continue
            try:
                number = parse_number(row.get("number"))
            except JerseyNumberError as exc:
                errors.append(f"{at}: {exc}")
                continue
            if number in seen_numbers:
                errors.append(f"{at}: number {number} repeated (also [{seen_numbers[number]}])")
                continue
            seen_numbers[number] = index
            ids = row.get("user_ids")
            if (not isinstance(ids, list) or not 1 <= len(ids) <= MAX_USER_IDS or len(set(ids)) != len(ids)
                    or any(not isinstance(u, str) or not u.strip() for u in ids)):
                errors.append(f"{at}: user_ids must be 1 to {MAX_USER_IDS} distinct ids")
                continue
            for user_id in ids:
                if user_id in seen_users:
                    errors.append(f"{at}: user {user_id} already reserves number {seen_users[user_id]} here")
                seen_users[user_id] = number
            entries.append((number, list(ids)))
        plan[workspace_id] = entries
    return plan, errors


def check_people(plan, account_id: str, get_workspace, get_user, memberships_of) -> list[str]:
    """Every workspace belongs to the account; every user exists and is an ACTIVE member of that workspace."""
    errors: list[str] = []
    for workspace_id, entries in plan.items():
        workspace = get_workspace(workspace_id)
        if not workspace or workspace.get("account_id") != account_id:
            errors.append(f"workspace {workspace_id!r}: not found in account {account_id}")
            continue
        for number, user_ids in entries:
            for user_id in user_ids:
                if not get_user(user_id):
                    errors.append(f"workspace {workspace_id!r} number {number}: user {user_id} does not exist")
                    continue
                active = any(m.get("workspace_id") == workspace_id and (m.get("status") or "active") == "active"
                             for m in memberships_of(user_id, account_id))
                if not active:
                    errors.append(f"workspace {workspace_id!r} number {number}: user {user_id} is not an active "
                                  f"member of it")
    return errors


def plan_existing(existing: dict, user_ids: list[str]) -> tuple[str, list[str]]:
    """What to do with a claim that already exists where a reservation goes: ("already", owners),
    ("upgrade", new owners) or ("conflict", []).

    The file is the source of truth for the reserved owners, but a current holder is never removed. A claim with no owner in the file (another player holds it) is a conflict, never overwritten."""
    if not owners(existing) & set(user_ids):
        return "conflict", []
    new_owners = list(user_ids)
    # While orders hold the number, any current owner may be the buyer (owner_user_id is only the first owner):
    # none is removed. Without orders only `owner_user_id` is kept besides the file's ids.
    keep = list(existing.get("owner_user_ids") or []) if existing.get("order_ids") else []
    keep.append(existing.get("owner_user_id"))
    for user_id in keep:
        if user_id and user_id not in new_owners:
            new_owners.append(user_id)
    if existing.get("reserved") and list(existing.get("owner_user_ids") or []) == new_owners:
        return "already", new_owners
    return "upgrade", new_owners


def check_environment(allow_prod: bool) -> list[str]:
    names = [os.getenv(env) for env in TABLE_ENV]
    for env, name in zip(TABLE_ENV, names):
        print(f"{env}: {name}")
    missing = [env for env, name in zip(TABLE_ENV, names) if not name]
    if missing:
        raise SystemExit(f"ABORT: missing environment variables: {', '.join(missing)}")
    if not same_environment(*names):
        raise SystemExit("ABORT: the tables belong to different environments (dev and prod mixed).")
    if not all("-dev-" in n for n in names) and not allow_prod:
        raise SystemExit("ABORT: these are not dev tables; pass --i-have-owner-ok once the owner approved.")
    return names


def protected_roots(repo_root: Path = REPO_ROOT) -> list[Path]:
    """This checkout and, when it is a git worktree (`.git` is a file `gitdir: <main>/.git/worktrees/<name>`), the
    main checkout too: personal data goes in neither."""
    roots = [repo_root]
    dot_git = repo_root / ".git"
    if dot_git.is_file():
        text = dot_git.read_text(encoding="utf-8").strip()
        if text.startswith("gitdir:"):
            gitdir = Path(text[len("gitdir:"):].strip())
            if not gitdir.is_absolute():
                gitdir = (repo_root / gitdir)
            gitdir = gitdir.resolve()
            if gitdir.parent.name == "worktrees" and gitdir.parent.parent.name == ".git":
                roots.append(gitdir.parent.parent.parent)
    return roots


def check_file_location(path: str, roots: list[Path] | None = None) -> Path:
    resolved = Path(path).expanduser().resolve()
    for root in roots or protected_roots():
        if resolved == root or root in resolved.parents:
            raise SystemExit(f"ABORT: {resolved} is inside the repo ({root}); keep personal data outside it.")
    return resolved


def run(args) -> int:
    from repositories import ddb_session
    from repositories.jersey_claims_ddb import build_reservation_upgrade, build_reserved_put
    from repositories.membership_repo_ddb import MembershipRepo

    try:
        check_environment(args.i_have_owner_ok)
        path = check_file_location(args.file)
    except SystemExit as exc:
        print(exc)
        return 2
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    plan, errors = parse_file(data)
    order, users, workspaces = ddb_session.order_table(), ddb_session.user_table(), ddb_session.workspace_table()
    membership_repo = MembershipRepo()
    if not errors:
        errors = check_people(
            plan, args.account_id,
            lambda w: workspaces.get_item(Key={"id": w}).get("Item"),
            lambda u: users.get_item(Key={"id": u}).get("Item"),
            membership_repo.get_user_account_memberships,
        )
    if errors:
        for line in errors:
            print(f"ERROR {line}")
        print(f"{len(errors)} error(s): nothing written.")
        return 1

    stats = {"to_write": 0, "written": 0, "to_upgrade": 0, "upgraded": 0, "already": 0, "conflicts": 0}
    for workspace_id, entries in plan.items():
        for number, user_ids in sorted(entries):
            key = claim_id(args.account_id, workspace_id, number)
            label = f"{workspace_id} #{number} -> {', '.join(user_ids)}"
            existing = order.get_item(Key={"id": key}, ConsistentRead=True).get("Item")
            if existing:
                action, new_owners = plan_existing(existing, user_ids)
                if action == "already":
                    stats["already"] += 1
                    print(f"{label}: already loaded")
                elif action == "conflict":
                    stats["conflicts"] += 1
                    print(f"{label}: CONFLICT: exists ({existing.get('state')}) for another player; "
                          f"not overwritten, resolve by hand")
                elif not args.execute:
                    stats["to_upgrade"] += 1
                    print(f"[dry-run] would upgrade {label} ({existing.get('state')}, owners {new_owners})")
                else:
                    op = build_reservation_upgrade(order.name, existing, new_owners)
                    try:
                        order.update_item(**{k: v for k, v in op.items() if k != "TableName"})
                        stats["upgraded"] += 1
                        print(f"UPGRADED {label} ({existing.get('state')}, owners {new_owners}, orders kept)")
                    except ClientError as exc:
                        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                            raise
                        stats["conflicts"] += 1
                        print(f"{label}: CONFLICT: the claim changed meanwhile; not written, run again")
                continue
            if not args.execute:
                stats["to_write"] += 1
                print(f"[dry-run] would reserve {label}")
                continue
            op = build_reserved_put(order.name, args.account_id, workspace_id, number, user_ids)
            try:
                order.put_item(Item=op["Item"], ConditionExpression=op["ConditionExpression"])
                stats["written"] += 1
                print(f"reserved {label}")
            except ClientError as exc:
                if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                    raise
                stats["conflicts"] += 1  # appeared between the read and the write: never overwritten
                print(f"{label}: CONFLICT: a claim appeared meanwhile; not overwritten")
    print(f"{'WROTE' if args.execute else 'DRY RUN (nothing written)'}: {stats}")
    return 1 if stats["conflicts"] else 0


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--account-id", required=True)
    parser.add_argument("--file", required=True, help="JSON file outside the repo")
    parser.add_argument("--execute", action="store_true", help="write (default: dry run)")
    parser.add_argument("--i-have-owner-ok", action="store_true", help="required for non-dev (prod) tables")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    return run(parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())

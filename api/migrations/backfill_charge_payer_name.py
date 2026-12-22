#!/usr/bin/env python3
"""
Migration: Backfill the payer's name on charges filed under their email

The users table stores the name as `user_name`, but "Generar cobros" of Finanzas > Torneos read `name` from the
raw row, found nothing and stored the email as `payment_request_to.name`. Pagos Totales then showed the same
player by name on some charges (mensualidades) and by email on others (torneos), and searching by name missed
those charges. The endpoint is fixed; this script repairs rows created before the fix.

A row is repaired when `payment_request_to.name` is empty or equals its email, `user_id` and the payer id agree,
and the user exists with a name that is not their email. Only `payment_request_to.name` is written, and only if
the payer id and name are still the ones just read (an admin edit made after the scan is kept). A name stored as
DynamoDB NULL counts as missing (boto3 reads it as None) and is repaired too.

The output has charge ids and counts only: no names or emails.

Usage:
    source .venv/bin/activate
    python migrations/backfill_charge_payer_name.py --account-id X                      # dry run, one account
    python migrations/backfill_charge_payer_name.py --account-id X --execute --confirm  # write, one account
    python migrations/backfill_charge_payer_name.py --all-accounts                      # dry run, every account
Writing needs both --execute and --confirm (the owner reviewed the dry run), and a scope: --account-id or
--all-accounts; a blank --account-id (e.g. an unset "$ACC") is refused, never read as every account.
Exit code: 0 ok, 1 some writes failed, 2 refused (bad arguments or mixed dev/prod tables).
"""

import os
import sys
import argparse
from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from boto3.dynamodb.conditions import Attr  # noqa: E402
from botocore.exceptions import ClientError  # noqa: E402

from core.charge_subject import same_environment  # noqa: E402
from repositories.ddb_session import payment_request_table, user_table  # noqa: E402
from repositories.user_repo_ddb import stored_name  # noqa: E402


def _scan_all(table, **kwargs) -> list[dict]:
    items: list[dict] = []
    start_key = None
    while True:
        if start_key:
            kwargs["ExclusiveStartKey"] = start_key
        resp = table.scan(ConsistentRead=True, **kwargs)
        items.extend(resp.get("Items", []))
        start_key = resp.get("LastEvaluatedKey")
        if not start_key:
            break
    return items


def _same_text(a: str, b: str) -> bool:
    return a.strip().lower() == b.strip().lower()


def needs_name(payer: dict | None) -> bool:
    """True when the stored payer name is missing (or blank) or is just the email."""
    if not isinstance(payer, dict):
        return False
    name = (payer.get("name") or "").strip()
    email = (payer.get("email") or "").strip()
    return not name or (bool(email) and _same_text(name, email))


def plan(charges: list[dict], get_user) -> tuple[list[tuple[str, str, str, str]], list[tuple[str, str]]]:
    """(to_update [(id, payer_id, old_name, new_name)], skipped [(id, reason)]) for the rows that need a name.

    `old_name` is the raw stored value (it guards the write). Reasons never contain names or emails."""
    to_update, skipped = [], []
    cache: dict[str, dict | None] = {}
    for item in charges:
        payer = item.get("payment_request_to")
        if not needs_name(payer):
            continue
        payer_id = payer.get("id")
        user_id = item.get("user_id")
        if not user_id or not payer_id:
            skipped.append((item["id"], "no user id"))
            continue
        if user_id != payer_id:
            skipped.append((item["id"], "user_id and payer id differ"))
            continue
        if user_id not in cache:
            cache[user_id] = get_user(user_id)
        name = stored_name(cache[user_id])
        if not name:
            skipped.append((item["id"], "user not found or has no name"))
            continue
        if _same_text(name, payer.get("email") or ""):
            skipped.append((item["id"], "user's name is their email"))
            continue
        to_update.append((item["id"], payer_id, payer.get("name"), name))
    return to_update, skipped


def write_name(table, pr_id: str, payer_id: str, old_name, new_name: str) -> bool:
    """SET payment_request_to.name. False if the row is gone or its payer changed since the scan.

    `old_name` None means the name was missing OR stored as NULL (boto3 reads both as None): both are accepted."""
    names = {"#p": "payment_request_to", "#n": "name", "#i": "id"}
    values = {":new": new_name, ":pid": payer_id}
    condition = "attribute_exists(id) AND #p.#i = :pid"
    if old_name is None:
        condition += " AND (attribute_not_exists(#p.#n) OR attribute_type(#p.#n, :null_t))"
        values[":null_t"] = "NULL"
    else:
        condition += " AND #p.#n = :old"
        values[":old"] = old_name
    try:
        table.update_item(Key={"id": pr_id}, UpdateExpression="SET #p.#n = :new", ConditionExpression=condition,
                          ExpressionAttributeNames=names, ExpressionAttributeValues=values)
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise
    return True


def table_names() -> list[str]:
    return [payment_request_table().name, user_table().name]


def build_user_getter():
    table = user_table()
    return lambda user_id: table.get_item(Key={"id": user_id}).get("Item")


def run(account_id: str | None, execute: bool) -> int:
    """Dry run unless `execute`. `account_id` None means every account; a blank one is refused. Returns the exit code."""
    if account_id is not None and not account_id.strip():
        print("REFUSED: blank --account-id. Pass an account id, or --all-accounts for every account.")
        return 2
    names = table_names()
    for name in names:
        print(f"table: {name}")
    if not same_environment(*names):
        print("ABORT: the tables belong to different environments. Check the environment variables.")
        return 2

    pr_table = payment_request_table()
    kwargs = {"FilterExpression": Attr("account_id").eq(account_id)} if account_id is not None else {}
    charges = _scan_all(pr_table, **kwargs)
    scope = "ALL accounts" if account_id is None else f"account {account_id}"
    print(f"scope: {scope} | scanned {len(charges)} charge(s)")

    to_update, skipped = plan(charges, build_user_getter())
    print(f"{len(to_update)} to update, {len(skipped)} skipped")
    for pr_id, *_ in to_update:
        print(f"  update {pr_id}")
    for pr_id, reason in skipped:
        print(f"  skip {pr_id}: {reason}")

    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute --confirm to apply.")
        return 0

    updated, changed, failed = 0, 0, 0
    for pr_id, payer_id, old_name, new_name in to_update:
        try:
            if write_name(pr_table, pr_id, payer_id, old_name, new_name):
                updated += 1
            else:
                changed += 1
                print(f"  kept {pr_id}: changed or deleted since the scan")
        except Exception as exc:  # noqa: BLE001 - one bad row must not stop the rest
            failed += 1
            print(f"  FAILED {pr_id}: {type(exc).__name__}")
    print(f"updated {updated}, kept (changed since the scan) {changed}, failed {failed}")
    return 1 if failed else 0


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Backfill the payer's name on charges filed under their email")
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--account-id", help="Limit to a single account")
    scope.add_argument("--all-accounts", action="store_true", help="Every account (explicit on purpose)")
    parser.add_argument("--execute", action="store_true", help="Write (default: dry run)")
    parser.add_argument("--confirm", action="store_true",
                        help="Required with --execute: the owner reviewed the dry run of this same scope")
    args = parser.parse_args(argv)
    if args.account_id is not None and not args.account_id.strip():
        # An unset "$ACC" must never turn into every account (that needs the explicit --all-accounts).
        parser.error("--account-id cannot be blank; use --all-accounts for every account")
    return args


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.execute and not args.confirm:
        print("REFUSED: --execute needs --confirm after the owner reviews the dry run.")
        return 2
    return run(None if args.all_accounts else args.account_id, args.execute)


if __name__ == "__main__":
    sys.exit(main())

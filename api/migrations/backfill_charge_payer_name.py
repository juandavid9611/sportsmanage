#!/usr/bin/env python3
"""
Migration: Backfill the payer's name on charges filed under their email

The users table stores the name as `user_name`, but "Generar cobros" of Finanzas > Torneos read `name` from the
raw row, found nothing and stored the email as `payment_request_to.name`. Pagos Totales then showed the same
player by name on some charges (mensualidades) and by email on others (torneos), and searching by name missed
those charges. The endpoint is fixed; this script repairs rows created before the fix.

A row is repaired when `payment_request_to.name` is empty or equals its email, and the user (`user_id`) exists
with a name. Rows whose user has no name keep the email: there is nothing better to show.

Usage:
    source .venv/bin/activate
    python migrations/backfill_charge_payer_name.py                # Dry-run
    python migrations/backfill_charge_payer_name.py --execute      # Apply
    python migrations/backfill_charge_payer_name.py --account-id X # Scope to one account
"""

import os
import sys
import argparse
from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from boto3.dynamodb.conditions import Attr  # noqa: E402

from repositories.ddb_session import payment_request_table  # noqa: E402
from repositories.user_repo_ddb import UserRepo, stored_name  # noqa: E402


def _scan_all(table, **kwargs) -> list[dict]:
    items: list[dict] = []
    start_key = None
    while True:
        if start_key:
            kwargs["ExclusiveStartKey"] = start_key
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        start_key = resp.get("LastEvaluatedKey")
        if not start_key:
            break
    return items


def needs_name(payer: dict | None) -> bool:
    """True when the stored payer name is missing or is just the email."""
    if not isinstance(payer, dict):
        return False
    name = (payer.get("name") or "").strip()
    email = (payer.get("email") or "").strip()
    return not name or (bool(email) and name.lower() == email.lower())


def plan(charges: list[dict], get_user) -> tuple[list[tuple[str, str, str]], list[tuple[str, str]]]:
    """(to_update [(id, old_name, new_name)], skipped [(id, reason)]) for the rows that need a name."""
    to_update, skipped = [], []
    cache: dict[str, dict | None] = {}
    for item in charges:
        payer = item.get("payment_request_to")
        if not needs_name(payer):
            continue
        user_id = item.get("user_id") or payer.get("id")
        if not user_id:
            skipped.append((item["id"], "no user_id"))
            continue
        if user_id not in cache:
            cache[user_id] = get_user(user_id)
        name = stored_name(cache[user_id])
        if not name:
            skipped.append((item["id"], f"user {user_id} not found or has no name"))
            continue
        to_update.append((item["id"], payer.get("name") or "", name))
    return to_update, skipped


def run(account_id: str | None, execute: bool) -> None:
    pr_table = payment_request_table()
    users = UserRepo()

    kwargs = {"FilterExpression": Attr("account_id").eq(account_id)} if account_id else {}
    charges = _scan_all(pr_table, **kwargs)
    print(f"Scanned {len(charges)} payment request(s)"
          + (f" for account {account_id}" if account_id else " across all accounts"))

    to_update, skipped = plan(charges, lambda uid: users.get(uid, account_id or ""))
    print(f"{len(to_update)} item(s) need the payer name; {len(skipped)} skipped")
    for pr_id, old, new in to_update:
        print(f"  {pr_id}: {old!r} -> {new!r}")
    if skipped:
        print("\nSkipped:")
        for pr_id, reason in skipped:
            print(f"  {pr_id}: {reason}")

    if not execute:
        print("\n[DRY RUN] Run with --execute to apply.")
        return

    for pr_id, _old, new in to_update:
        pr_table.update_item(
            Key={"id": pr_id},
            UpdateExpression="SET payment_request_to.#n = :n",
            ExpressionAttributeNames={"#n": "name"},
            ExpressionAttributeValues={":n": new},
        )
    print(f"✅ Updated {len(to_update)} payment request(s)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill the payer's name on charges filed under their email")
    parser.add_argument("--account-id", help="Limit to a single account (default: all accounts)")
    parser.add_argument("--execute", action="store_true", help="Apply the updates (default: dry run)")
    args = parser.parse_args()
    run(args.account_id, args.execute)


if __name__ == "__main__":
    main()

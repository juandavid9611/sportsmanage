#!/usr/bin/env python3
"""
Script: Backfill Account.product

Sets the top-level `product` attribute from the legacy `settings.account_type` on every account that does not
have it yet. Accounts with an unknown legacy value are listed and never written. Accounts with no
`settings.account_type` at all would be guessed as club: they are listed as DEFAULTED and only written with
`--include-defaulted`, because once `product` is set the API refuses to change it.
Never touches any other attribute.

Usage:
    python migrations/backfill_account_product.py                                    # dry run
    python migrations/backfill_account_product.py --execute                          # write explicit rows only
    python migrations/backfill_account_product.py --execute --include-defaulted      # also write defaulted rows
"""

import argparse
import os
import sys

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.product import product_backfill_plan  # noqa: E402
from repositories.ddb_session import account_table  # noqa: E402


def scan_all(table) -> list[dict]:
    """Every item of the table: a scan returns at most 1 MB per page, so follow LastEvaluatedKey."""
    items: list[dict] = []
    kwargs: dict = {}
    while True:
        page = table.scan(**kwargs)
        items.extend(page.get("Items", []))
        last_key = page.get("LastEvaluatedKey")
        if not last_key:
            return items
        kwargs["ExclusiveStartKey"] = last_key


def write_product(table, account_id: str, product: str) -> None:
    table.update_item(
        Key={"id": account_id},
        UpdateExpression="SET #p = :v",
        ConditionExpression="attribute_not_exists(#p)",
        ExpressionAttributeNames={"#p": "product"},
        ExpressionAttributeValues={":v": product},
    )


def run(execute: bool, include_defaulted: bool) -> None:
    table = account_table()
    accounts = scan_all(table)
    explicit, defaulted, skipped = product_backfill_plan(accounts)
    print(
        f"Table {table.name}: {len(accounts)} accounts, {len(explicit)} explicit, "
        f"{len(defaulted)} defaulted, {len(skipped)} skipped"
    )
    to_write = list(explicit)
    for account_id, product in explicit:
        print(f"  {account_id}: product = {product}")
    for account_id, product in defaulted:
        print(f"  DEFAULTED (no settings.account_type; review before applying) {account_id}: product = {product}")
    if include_defaulted:
        to_write += defaulted
    for account_id, value in skipped:
        print(f"  SKIPPED {account_id}: unknown account_type {value!r}, decide by hand")
    if execute:
        for account_id, product in to_write:
            write_product(table, account_id, product)
        print(f"Wrote {len(to_write)} accounts.")
        if defaulted and not include_defaulted:
            print(f"{len(defaulted)} defaulted accounts NOT written. Review them, then pass --include-defaulted.")
    else:
        print("[DRY RUN] Nothing written. Run with --execute to apply.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Account.product from settings.account_type")
    parser.add_argument("--execute", action="store_true", help="Apply the change (default: dry run)")
    parser.add_argument(
        "--include-defaulted",
        action="store_true",
        help="With --execute, also write accounts that have no settings.account_type (guessed as club)",
    )
    args = parser.parse_args()
    run(args.execute, args.include_defaulted)


if __name__ == "__main__":
    main()

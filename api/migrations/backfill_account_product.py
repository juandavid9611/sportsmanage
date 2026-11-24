#!/usr/bin/env python3
"""
Script: Backfill Account.product

Sets the top-level `product` attribute from the legacy `settings.account_type` (a missing value counts as club)
on every account that does not have it yet. Accounts with an unknown legacy value are listed and skipped.
Never touches any other attribute.

Usage:
    python migrations/backfill_account_product.py            # dry run
    python migrations/backfill_account_product.py --execute  # apply
"""

import argparse
import os
import sys

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.product import product_backfill_updates  # noqa: E402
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


def run(execute: bool) -> None:
    table = account_table()
    accounts = scan_all(table)
    updates, skipped = product_backfill_updates(accounts)
    print(f"{len(accounts)} accounts, {len(updates)} to backfill, {len(skipped)} skipped")
    for account_id, product in updates:
        print(f"  {account_id}: product = {product}")
        if execute:
            table.update_item(
                Key={"id": account_id},
                UpdateExpression="SET #p = :v",
                ConditionExpression="attribute_not_exists(#p)",
                ExpressionAttributeNames={"#p": "product"},
                ExpressionAttributeValues={":v": product},
            )
    for account_id, value in skipped:
        print(f"  SKIPPED {account_id}: unknown account_type {value!r}, decide by hand")
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute to apply.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Account.product from settings.account_type")
    parser.add_argument("--execute", action="store_true", help="Apply the change (default: dry run)")
    run(parser.parse_args().execute)


if __name__ == "__main__":
    main()

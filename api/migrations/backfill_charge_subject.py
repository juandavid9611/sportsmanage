#!/usr/bin/env python3
"""
Script: Backfill the subject of existing charges (PaymentRequest), step 4.

Writes ONLY subject_type / subject_id / subject_key, and only on rows that have no subject_type yet
(create-only: a dual-written subject is never overwritten). Dry run by default.

Usage:
    python migrations/backfill_charge_subject.py            # dry run: counts per subject type
    python migrations/backfill_charge_subject.py --execute  # write
"""
import argparse
import os
import sys

from botocore.exceptions import ClientError
from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.charge_subject import make_fine_resolver, plan_subject_backfill, same_environment  # noqa: E402
from repositories.ddb_session import (  # noqa: E402
    payment_request_table, tournament_match_event_table, tournament_match_table, tournament_table,
)


def scan_all(table) -> list[dict]:
    items, start = [], None
    while True:
        kwargs = {"ConsistentRead": True, **({"ExclusiveStartKey": start} if start else {})}
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        start = resp.get("LastEvaluatedKey")
        if not start:
            return items


def _getter(table):
    return lambda item_id: table.get_item(Key={"id": item_id}).get("Item")


def build_resolver():
    return make_fine_resolver(_getter(tournament_match_event_table()), _getter(tournament_match_table()),
                              _getter(tournament_table()))


def table_names() -> list[str]:
    return [t.name for t in (payment_request_table(), tournament_match_event_table(), tournament_match_table(),
                             tournament_table())]


def write_subject(table, item_id: str, attrs: dict, *, create_only: bool, guard: dict | None = None) -> bool:
    """SET only the subject attributes (REMOVE subject_id/subject_key for manual). False if the condition failed.

    `guard` {field: value}: the write only happens if each field still equals the value just read (or is still
    absent when the value is None), so a concurrent relink is never overwritten."""
    names = {f"#{k}": k for k in attrs}
    sets = ", ".join(f"#{k} = :{k}" for k in attrs)
    removes = [f for f in ("subject_id", "subject_key") if f not in attrs]
    for f in removes:
        names[f"#{f}"] = f
    expr = f"SET {sets}" + (f" REMOVE {', '.join('#' + f for f in removes)}" if removes else "")
    condition = "attribute_exists(id)" + (" AND attribute_not_exists(subject_type)" if create_only else "")
    values = {f":{k}": v for k, v in attrs.items()}
    for field, value in (guard or {}).items():
        names[f"#g_{field}"] = field
        if value is None:
            condition += f" AND attribute_not_exists(#g_{field})"
        else:
            condition += f" AND #g_{field} = :g_{field}"
            values[f":g_{field}"] = value
    try:
        table.update_item(Key={"id": item_id}, UpdateExpression=expr, ConditionExpression=condition,
                          ExpressionAttributeNames=names, ExpressionAttributeValues=values)
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise
    return True


def run(execute: bool) -> int:
    names = table_names()
    for name in names:
        print(f"table: {name}")
    if not same_environment(*names):
        print("ABORT: the tables belong to different environments. Check the environment variables.")
        return 2
    table = payment_request_table()
    rows = scan_all(table)
    plan = plan_subject_backfill(rows, build_resolver())
    print(f"{len(rows)} charges, {plan['already']} already have a subject, {len(plan['updates'])} to write")
    print(f"by type: {plan['counts']}")
    for item_id in plan["unresolved_fines"][:50]:
        print(f"  UNRESOLVED fine {item_id} (written as manual)")
    if not execute:
        print("[DRY RUN] Nothing written. Run with --execute to apply.")
        return 0
    written = sum(1 for item_id, attrs in plan["updates"] if write_subject(table, item_id, attrs, create_only=True))
    print(f"written {written}, skipped (subject appeared meanwhile) {len(plan['updates']) - written}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill the subject of existing charges")
    parser.add_argument("--execute", action="store_true")
    sys.exit(run(parser.parse_args().execute))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Script: Reconcile the subject of every charge with its tournament_id / order_id / card-fine reference.

Read-only by default; exit 0 clean, 1 drift, 2 environment mismatch. --repair writes ONLY the subject attributes of
missing and different rows, re-reading each row strongly consistent first, then re-compares.
"""
import argparse
import os
import sys

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.charge_subject import compare_subjects, expected_subject, same_environment, subject_attrs  # noqa: E402
from migrations.backfill_charge_subject import build_resolver, scan_all, table_names, write_subject  # noqa: E402
from repositories.ddb_session import payment_request_table  # noqa: E402


def _report(drift) -> bool:
    print(f"missing {len(drift['missing'])}, different {len(drift['different'])}, "
          f"unverifiable {len(drift['unverifiable'])}")
    for item_id in drift["missing"][:20]:
        print(f"  MISSING   {item_id}")
    for item_id, expected, stored in drift["different"][:20]:
        print(f"  DIFFERENT {item_id} expected={expected} stored={stored}")
    return not (drift["missing"] or drift["different"])


def run(repair: bool) -> int:
    names = table_names()
    for name in names:
        print(f"table: {name}")
    if not same_environment(*names):
        print("ABORT: the tables belong to different environments.")
        return 2
    table = payment_request_table()
    resolve = build_resolver()
    if _report(compare_subjects(scan_all(table), resolve)):
        print("No drift.")
        return 0
    if not repair:
        print("Drift found. Re-run with --repair (writes only the subject attributes).")
        return 1
    drift = compare_subjects(scan_all(table), resolve)
    failed = 0
    for item_id in drift["missing"] + [d[0] for d in drift["different"]]:
        fresh = table.get_item(Key={"id": item_id}, ConsistentRead=True).get("Item")
        if not fresh:
            continue
        expected = expected_subject(fresh, resolve)
        if expected is None:
            if fresh.get("subject_type"):
                continue  # unverifiable (event deleted): keep what is stored
            expected = ("manual", None)  # same as the backfill: an unresolvable missing fine becomes manual
        guard = {"tournament_id": fresh.get("tournament_id"), "order_id": fresh.get("order_id")}
        try:
            if not write_subject(table, item_id, subject_attrs(*expected), create_only=False, guard=guard):
                failed += 1
                print(f"  NOT WRITTEN {item_id}: the row changed since it was read, re-run the reconcile")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  ERROR {item_id}: {type(exc).__name__}")
    clean = _report(compare_subjects(scan_all(table), resolve))
    return 0 if clean and not failed else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare the subject of every charge with its links")
    parser.add_argument("--repair", action="store_true")
    sys.exit(run(parser.parse_args().repair))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Compare ClubEvent with the events the LIVE old tables imply (remove-tour-term, M-prod step 8). Read-only.

Rebuilds every event from Calendar + Tour + ClubMatch and compares with ClubEvent: counts by origin, missing, extra
(copied events whose sources are gone) and different (the field names that differ, never values). Events the app
wrote after the copy (`app_written_at`) are listed separately and never counted as drift; events the app created
(no `migration_digest`) are listed as app-created.
Exit codes: 0 clean, 1 drift, 2 environment mismatch.

Usage:
    python -m migrations.event_migration.reconcile_event_migration --env dev
"""
import argparse
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from migrations.event_migration import common  # noqa: E402
from migrations.event_migration.migrate_events import load  # noqa: E402

# Set by the copy or by the app, never derived from the sources.
# lineup_saved_at: written by the participation fold from `lineup.saved_at` (compared through the map);
# participation_reversed_since: the mark of the fold's rollback (participation_fold/reverse_model.py).
_NOT_COMPARED = {"migrated_at", "updated_at", "app_written_at", "created_at",  # created_at: "now" without a source one
                 "lineup_saved_at", "participation_reversed_since", "participation_reversed_at"}


def _plain(value):
    from decimal import Decimal
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def compare(built: dict[str, dict], stored: dict[str, dict]) -> dict[str, list]:
    out = {"missing": [], "extra": [], "different": [], "app_written": [], "app_created": []}
    for event_id, event in built.items():
        current = stored.get(event_id)
        if current is None:
            out["missing"].append(event_id)
            continue
        if current.get("app_written_at"):
            out["app_written"].append(event_id)
            continue
        fields = sorted(f for f in (event.keys() | current.keys()) - _NOT_COMPARED
                        if _plain(event.get(f)) != _plain(current.get(f)) and f != "migration_digest")
        if fields:
            out["different"].append((event_id, fields))
    for event_id, current in stored.items():
        if event_id in built:
            continue
        if "migration_digest" not in current:
            out["app_created"].append(event_id)
        elif current.get("app_written_at"):
            out["app_written"].append(event_id)
        else:
            out["extra"].append(event_id)
    return {k: sorted(v) for k, v in out.items()}


def run(env: str) -> int:
    names = {**common.table_names(common.SOURCE_TABLES), **common.table_names(common.CLUB_EVENT)}
    code = common.check_environment(names, env)
    if code:
        return code
    built, _, _, _ = load(names, datetime.now(timezone.utc).isoformat())
    stored = {item["id"]: item for item in common.scan_all(names["ClubEvent"])}
    result = compare(built, stored)
    print(f"{len(built)} events expected, {len(stored)} stored")
    for key in ("missing", "extra"):
        common.show(key, result[key])
    common.show("different", [f"{i} fields={f}" for i, f in result["different"]])
    common.show("app_written (not drift)", result["app_written"])
    common.show("app_created (not drift)", result["app_created"])
    if result["missing"] or result["extra"] or result["different"]:
        print("Drift found.")
        return common.EXIT_DRIFT
    print("No drift.")
    return common.EXIT_OK


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare ClubEvent with the old event tables (read-only)")
    parser.add_argument("--env", choices=("dev", "prod"), required=True)
    sys.exit(run(parser.parse_args().env))


if __name__ == "__main__":
    main()

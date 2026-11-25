#!/usr/bin/env python3
"""Export the tables the event migration touches (plan remove-tour-term, M.1 and M-prod step 1). Read-only.

For Tour, Calendar, ClubMatch, Event, Participation, ClubTournament, ClubRosterEntry and PaymentRequest:
  1. point-in-time recovery must be ENABLED on every table, else exit 3 BEFORE anything is read;
  2. an on-demand backup per table ("pre-event-migration-<table>-<ts>");
  3. a strongly consistent full scan to <out>/<env>-<ts>/<table>.jsonl.gz (DynamoDB JSON, one item per line);
  4. manifest.json with item counts, the sha256 of each file and the backup ARNs.
The export holds PII: write it OUTSIDE the repo (default ~/sportsmanage-exports) and never commit it.

Usage:
    python -m migrations.event_migration.export_tables --env dev [--out ~/sportsmanage-exports]
"""
import argparse
import gzip
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from boto3.dynamodb.types import TypeSerializer  # noqa: E402

from migrations.event_migration import common  # noqa: E402

_SERIALIZER = TypeSerializer()


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(env: str, out: str, *, now: datetime | None = None) -> int:
    names = common.table_names(common.EXPORT_TABLES)
    code = common.check_environment(names, env)
    if code:
        return code
    code = common.check_pitr(names.values())
    if code:
        return code
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    folder = os.path.join(os.path.expanduser(out), f"{env}-{stamp}")
    os.makedirs(folder, exist_ok=False)
    manifest = {"env": env, "created_at": stamp, "tables": {}}
    for label, name in names.items():
        backup = common.client().create_backup(TableName=name, BackupName=f"pre-event-migration-{label}-{stamp}")
        items = common.scan_all(name)
        path = os.path.join(folder, f"{label}.jsonl.gz")
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            for item in items:
                fh.write(json.dumps({k: _SERIALIZER.serialize(v) for k, v in item.items()}, sort_keys=True) + "\n")
        manifest["tables"][label] = {"table_name": name, "items": len(items), "file": os.path.basename(path),
                                     "sha256": _sha256(path),
                                     "backup_arn": backup["BackupDetails"]["BackupArn"]}
        print(f"  {label}: {len(items)} items, backup {backup['BackupDetails']['BackupArn']}")
    with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, sort_keys=True)
    print(f"Export written to {folder} (PII: keep it outside the repo).")
    return common.EXIT_OK


def main() -> None:
    parser = argparse.ArgumentParser(description="Export and back up the event migration tables (read-only)")
    parser.add_argument("--env", choices=("dev", "prod"), required=True)
    parser.add_argument("--out", default="~/sportsmanage-exports")
    args = parser.parse_args()
    sys.exit(run(args.env, args.out))


if __name__ == "__main__":
    main()

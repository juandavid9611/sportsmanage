#!/usr/bin/env python3
"""Export the tables the participation fold reads and writes (plan participation-fold-in, P0.3). Read-only.

For ClubEvent, Participation, ClubRosterEntry and ClubTournament:
  1. point-in-time recovery must be ENABLED on every table, else exit 3 BEFORE anything is read;
  2. an on-demand backup per table ("pre-participation-fold-<table>-<ts>");
  3. a strongly consistent full scan to <out>/<env>-<ts>/<table>.jsonl.gz (DynamoDB JSON, one item per line);
  4. manifest.json with item counts, the sha256 of each file and the backup ARNs, rewritten after every table.
The folder is 0700 and every file 0600; Binary attributes are written as base64.
The export holds PII: write it OUTSIDE the repo (default ~/sportsmanage-exports) and never commit it.

Usage (table names exported in the shell):
    python -m migrations.participation_fold.export_tables --env dev [--out ~/sportsmanage-exports]
"""
import argparse
import base64
import gzip
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from boto3.dynamodb.types import Binary, TypeSerializer  # noqa: E402

from migrations.participation_fold import common  # noqa: E402

_SERIALIZER = TypeSerializer()


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json_default(value):
    """Binary attributes (DynamoDB B / BS) as base64 text; nothing else is expected."""
    if isinstance(value, Binary):
        value = value.value
    if isinstance(value, (bytes, bytearray)):
        return base64.b64encode(bytes(value)).decode("ascii")
    raise TypeError(f"cannot serialize {type(value).__name__}")


def _private_file(path: str):
    """A new file readable by the owner only (0600)."""
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb")


def _write_manifest(folder: str, manifest: dict) -> None:
    """Rewritten after every table, so a crash keeps what was exported so far."""
    path = os.path.join(folder, "manifest.json")
    tmp = path + ".tmp"
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, sort_keys=True)
    os.replace(tmp, path)


def run(env: str, out: str, *, now: datetime | None = None) -> int:
    names = common.table_names(common.TABLES)
    code = common.check_environment(names, env)
    if code:
        return code
    code = common.check_pitr(names.values())
    if code:
        return code
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    folder = os.path.join(os.path.expanduser(out), f"{env}-{stamp}")
    os.makedirs(folder, mode=0o700, exist_ok=False)
    os.chmod(folder, 0o700)  # makedirs honours the umask
    manifest = {"env": env, "created_at": stamp, "tables": {}}
    _write_manifest(folder, manifest)
    for label, name in names.items():
        backup = common.client().create_backup(TableName=name, BackupName=f"pre-participation-fold-{label}-{stamp}")
        items = common.scan_all(name)
        path = os.path.join(folder, f"{label}.jsonl.gz")
        with _private_file(path) as raw, gzip.open(raw, "wt", encoding="utf-8") as fh:
            for item in items:
                line = {k: _SERIALIZER.serialize(v) for k, v in item.items()}
                fh.write(json.dumps(line, sort_keys=True, default=_json_default) + "\n")
        manifest["tables"][label] = {"table_name": name, "items": len(items), "file": os.path.basename(path),
                                     "sha256": _sha256(path),
                                     "backup_arn": backup["BackupDetails"]["BackupArn"]}
        _write_manifest(folder, manifest)
        print(f"  {label}: {len(items)} items, backup {backup['BackupDetails']['BackupArn']}")
    print(f"Export written to {folder} (PII: keep it outside the repo).")
    return common.EXIT_OK


def main() -> None:
    parser = argparse.ArgumentParser(description="Export and back up the participation fold tables (read-only)")
    parser.add_argument("--env", choices=("dev", "prod"), required=True)
    parser.add_argument("--out", default="~/sportsmanage-exports")
    args = parser.parse_args()
    sys.exit(run(args.env, args.out))


if __name__ == "__main__":
    main()

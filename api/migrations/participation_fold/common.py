"""Shared plumbing of the participation fold scripts (plan participation-fold-in, P0.1).

A copy (not an import) of the event migration's common module, so this package outlives it. Every script prints the
table names first and refuses to run (exit 2) when one is missing, when they mix dev (`-dev-`) and prod names, or
when they do not match `--env`. Nothing here writes a table; the scripts decide what they write.
"""
import os
from decimal import Decimal
from typing import Any, Iterable

from repositories import ddb_session

EXIT_OK, EXIT_DRIFT, EXIT_ENV, EXIT_PITR, EXIT_NOT_FROZEN, EXIT_DECISIONS = 0, 1, 2, 3, 4, 5

# label -> env var of the table name (the same variables repositories/ddb_session.py reads)
TABLES = {
    "ClubEvent": "CLUB_EVENT_TABLE_NAME",
    "Participation": "PARTICIPATION_TABLE_NAME",
    "ClubRosterEntry": "CLUB_ROSTER_TABLE_NAME",
    "ClubTournament": "CLUB_TOURNAMENT_TABLE_NAME",
}


def table_names(spec: dict[str, str] = TABLES) -> dict[str, str | None]:
    return {label: os.environ.get(env_var) for label, env_var in spec.items()}


def check_environment(names: dict[str, str | None], env: str | None) -> int:
    """Print the table names; EXIT_ENV when one is missing, when they mix dev and prod, or do not match `env`."""
    for label, name in names.items():
        print(f"{label} table: {name}")
    if not all(names.values()):
        print("ABORT: a table name is missing. Check the environment variables.")
        return EXIT_ENV
    flags = {"-dev-" in name for name in names.values()}
    if len(flags) > 1:
        print("ABORT: the tables mix dev and prod. Check the environment variables.")
        return EXIT_ENV
    if env is not None and flags != {env == "dev"}:
        print(f"ABORT: --env {env} does not match the table names.")
        return EXIT_ENV
    return EXIT_OK


def table(name: str):
    return ddb_session.dynamodb.Table(name)


def client():
    return ddb_session.dynamodb.meta.client


def pitr_enabled(name: str) -> bool:
    desc = client().describe_continuous_backups(TableName=name)["ContinuousBackupsDescription"]
    return (desc.get("PointInTimeRecoveryDescription") or {}).get("PointInTimeRecoveryStatus") == "ENABLED"


def check_pitr(names: Iterable[str]) -> int:
    """EXIT_PITR unless point-in-time recovery is ENABLED on every table (checked before anything is read)."""
    disabled = [n for n in names if not pitr_enabled(n)]
    for name in disabled:
        print(f"ABORT: point-in-time recovery is not ENABLED on {name}.")
    return EXIT_PITR if disabled else EXIT_OK


def scan_all(name: str) -> list[dict[str, Any]]:
    """Every item of a table, strongly consistent, all pages."""
    items, start = [], None
    while True:
        kwargs: dict[str, Any] = {"ConsistentRead": True}
        if start:
            kwargs["ExclusiveStartKey"] = start
        resp = table(name).scan(**kwargs)
        items.extend(resp.get("Items", []))
        start = resp.get("LastEvaluatedKey")
        if not start:
            return items


def lambda_environment(function_name: str | None) -> dict | None:
    """The API Lambda's environment variables (read-only `get_function_configuration`); None without a name."""
    if not function_name:
        return None
    import boto3
    config = boto3.client("lambda").get_function_configuration(FunctionName=function_name)
    return (config.get("Environment") or {}).get("Variables") or {}


def show(label: str, ids: list[str], limit: int = 50) -> None:
    """Ids (never values) of a report list."""
    print(f"  {label}: {len(ids)}")
    for item_id in ids[:limit]:
        print(f"    {item_id}")
    if len(ids) > limit:
        print(f"    ... and {len(ids) - limit} more")


# ── private files (exports and reports hold PII: 0700 folder, 0600 files, outside the repo) ──

def private_folder(path: str) -> str:
    """Create (or reuse) a folder readable by the owner only; returns its absolute path."""
    folder = os.path.abspath(os.path.expanduser(path))
    os.makedirs(folder, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)  # makedirs honours the umask
    return folder


def write_private(path: str, text: str) -> None:
    """A NEW file readable by the owner only (0600); an existing file is never overwritten."""
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as fh:
        fh.write(text)


def to_plain(value: Any) -> Any:
    """DynamoDB values as plain JSON values (Decimal -> int when whole, else float)."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_plain(v) for v in value]
    if isinstance(value, set):
        return sorted(to_plain(v) for v in value)
    return value

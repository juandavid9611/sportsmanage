"""Shared plumbing of the event migration scripts (plan remove-tour-term, M.1).

The old tables are opened HERE, from their env vars (the app's ddb_session no longer has getters for them). Every
script prints the table names first and refuses to run (exit 2) when they mix dev (`-dev-`) and prod names, or do
not match `--env`. Nothing here writes; the scripts decide what they write.
"""
import os
from typing import Any, Iterable

from repositories import ddb_session

EXIT_OK, EXIT_DRIFT, EXIT_ENV, EXIT_PITR, EXIT_NOT_FROZEN = 0, 1, 2, 3, 4

# label -> env var of the table name
SOURCE_TABLES = {"Calendar": "CALENDAR_TABLE_NAME", "Tour": "TOUR_TABLE_NAME", "ClubMatch": "CLUB_MATCH_TABLE_NAME"}
CLUB_EVENT = {"ClubEvent": "CLUB_EVENT_TABLE_NAME"}
EXPORT_TABLES = {
    **SOURCE_TABLES,
    "Event": "EVENT_TABLE_NAME",
    "Participation": "PARTICIPATION_TABLE_NAME",
    "ClubTournament": "CLUB_TOURNAMENT_TABLE_NAME",
    "ClubRosterEntry": "CLUB_ROSTER_TABLE_NAME",
    "PaymentRequest": "PAYMENT_REQUEST_TABLE_NAME",
}


def table_names(spec: dict[str, str]) -> dict[str, str | None]:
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


def lambda_event_writes(function_name: str | None) -> str | None:
    """EVENT_WRITES on the API Lambda's environment (read-only `get_function_configuration`)."""
    if not function_name:
        return None
    import boto3
    config = boto3.client("lambda").get_function_configuration(FunctionName=function_name)
    return ((config.get("Environment") or {}).get("Variables") or {}).get("EVENT_WRITES")


def show(label: str, ids: list[str], limit: int = 50) -> None:
    """Ids (never values) of a report list."""
    print(f"  {label}: {len(ids)}")
    for item_id in ids[:limit]:
        print(f"    {item_id}")
    if len(ids) > limit:
        print(f"    ... and {len(ids) - limit} more")

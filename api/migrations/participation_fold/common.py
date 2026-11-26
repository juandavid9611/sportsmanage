"""Shared plumbing of the participation fold scripts (plan participation-fold-in, P0.1).

A copy (not an import) of the event migration's common module, so this package outlives it. Every script prints the
table names first and refuses to run (exit 2) when one is missing, when they mix dev (`-dev-`) and prod names, or
when they do not match `--env`. Nothing here writes a table on its own: `write_all` runs the conditional writes a
script decided (P1.7), and a script writes only after `check_frozen` (the API Lambda answers 503 to every event
write) and `check_pitr`.
"""
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import Any, Iterable

import boto3
from botocore.exceptions import ClientError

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


def check_frozen(env: dict | None, names: dict[str, str | None], labels: Iterable[str]) -> int:
    """EXIT_NOT_FROZEN unless the API Lambda has EVENT_WRITES=frozen; EXIT_ENV unless it serves the given tables
    (the env var of each label equals the name this run uses)."""
    if env is None:
        print("ABORT: writing needs --function <API Lambda> (read-only check of EVENT_WRITES).")
        return EXIT_ENV
    if (env.get("EVENT_WRITES") or "").strip().lower() != "frozen":
        print(f"ABORT: writing needs EVENT_WRITES=frozen on the API Lambda (got {env.get('EVENT_WRITES')!r}).")
        return EXIT_NOT_FROZEN
    for label in labels:
        if env.get(TABLES[label]) != names[label]:
            print(f"ABORT: that Lambda serves another {label} table than the one this run writes.")
            return EXIT_ENV
    return EXIT_OK


def seen_condition(stored: dict[str, Any] | None, names: dict[str, str], values: dict[str, Any]) -> str:
    """The condition "the item is still as read": it exists, its `account_id` and `updated_at` are the ones read
    (or still absent). Fills `names`/`values` of the expression."""
    names.update({"#id": "id", "#acc": "account_id", "#upd": "updated_at"})
    parts = ["attribute_exists(#id)"]
    if (stored or {}).get("account_id"):
        values[":seen_acc"] = stored["account_id"]
        parts.append("#acc = :seen_acc")
    else:
        parts.append("attribute_not_exists(#acc)")
    if (stored or {}).get("updated_at"):
        values[":seen_upd"] = stored["updated_at"]
        parts.append("#upd = :seen_upd")
    else:
        parts.append("attribute_not_exists(#upd)")
    return " AND ".join(parts)


def update_kwargs(item_id: str, sets: dict[str, Any], removes: Iterable[str],
                  stored: dict[str, Any] | None) -> dict[str, Any]:
    """UpdateItem arguments: SET `sets`, REMOVE `removes`, conditioned on the item as read."""
    names: dict[str, str] = {}
    values: dict[str, Any] = {}
    clauses = []
    set_parts = []
    for i, (name, value) in enumerate(sorted(sets.items())):
        names[f"#s{i}"] = name
        values[f":s{i}"] = value
        set_parts.append(f"#s{i} = :s{i}")
    if set_parts:
        clauses.append("SET " + ", ".join(set_parts))
    remove_parts = []
    for i, name in enumerate(sorted(removes)):
        names[f"#r{i}"] = name
        remove_parts.append(f"#r{i}")
    if remove_parts:
        clauses.append("REMOVE " + ", ".join(remove_parts))
    condition = seen_condition(stored, names, values)
    kwargs: dict[str, Any] = {"Key": {"id": item_id}, "UpdateExpression": " ".join(clauses),
                              "ConditionExpression": condition, "ExpressionAttributeNames": names}
    if values:
        kwargs["ExpressionAttributeValues"] = values
    return kwargs


def delete_kwargs(item_id: str, stored: dict[str, Any] | None) -> dict[str, Any]:
    names: dict[str, str] = {}
    values: dict[str, Any] = {}
    kwargs: dict[str, Any] = {"Key": {"id": item_id}, "ConditionExpression": seen_condition(stored, names, values),
                              "ExpressionAttributeNames": names}
    if values:
        kwargs["ExpressionAttributeValues"] = values
    return kwargs


# ── parallel conditional writes (boto3 resources are not thread-safe: one per worker thread) ──

WORKERS = 8
_local = threading.local()


def thread_table(name: str):
    """The table on this thread's own boto3 session (created on first use)."""
    tables = getattr(_local, "tables", None)
    if tables is None:
        _local.resource = boto3.session.Session().resource("dynamodb")
        tables = _local.tables = {}
    if name not in tables:
        tables[name] = _local.resource.Table(name)
    return tables[name]


def write_all(table_name: str, writes: list[tuple[str, str, dict[str, Any]]],
              workers: int = WORKERS) -> dict[str, list[str]]:
    """Run `(item id, "put" | "update" | "delete", kwargs)` writes on `workers` threads. Returns the ids by outcome:
    `ok`, `conflict` (a condition failed: the item changed since it was read, nothing written) and `error`
    (another failure; the code only, never values)."""
    def one(write):
        item_id, kind, kwargs = write
        try:
            table = thread_table(table_name)
            getattr(table, {"put": "put_item", "update": "update_item", "delete": "delete_item"}[kind])(
                **to_dynamo(kwargs))
            return "ok", item_id
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code == "ConditionalCheckFailedException":
                return "conflict", item_id
            return "error", f"{item_id} {code}"
        except Exception as exc:  # noqa: BLE001 - one bad write never hides the outcome of the others
            return "error", f"{item_id} {type(exc).__name__}"

    out: dict[str, list[str]] = {"ok": [], "conflict": [], "error": []}
    if not writes:
        return out
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for outcome, item_id in pool.map(one, writes):
            out[outcome].append(item_id)
    return {k: sorted(v) for k, v in out.items()}


def load_decisions(path: str | None) -> dict[str, Any] | None:
    """The decisions file (JSON object), or None when it cannot be read (the caller exits 5)."""
    if not path:
        return None
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        print("ABORT: the decisions file cannot be read as JSON.")
        return None
    if not isinstance(data, dict):
        print("ABORT: the decisions file must be a JSON object.")
        return None
    return data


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


def to_dynamo(value: Any) -> Any:
    """Plain values back into what boto3 writes: a float becomes a Decimal (boto3 refuses floats)."""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: to_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_dynamo(v) for v in value]
    return value


def to_plain(value: Any) -> Any:
    """DynamoDB values as plain JSON values (Decimal -> int when whole, else float)."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_plain(v) for v in value]
    if isinstance(value, set):  # a DynamoDB set becomes a sorted list: fine for reports, never written back
        return sorted(to_plain(v) for v in value)  # (reverse_model refuses maps that hold a set)
    return value

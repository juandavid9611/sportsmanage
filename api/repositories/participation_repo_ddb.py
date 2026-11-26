"""DynamoDB access for Participation (one row per event and person, core/participation.py). No business rules here.

Tenant isolation: every read checks `account_id`, every write is conditioned on it (a row of another account
behaves like a missing one). A write is one conditional UpdateItem/DeleteItem of one row (`apply`), or one
transaction for a call-up save (`transact`).
"""
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Iterable

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from core.participation import Op
from core.participation_legacy import is_booker_row
from . import ddb_session
from .ddb_session import club_event_table, participation_table
from .ddb_transactions import query_all, transact_write, tx_update

logger = logging.getLogger(__name__)

MAX_TRANSACTION_ACTIONS = 100
EVENT_QUERY_LIMIT = 25    # up to this many events: one event_index query each, in turn; more: in parallel
QUERY_THREADS = 8         # parallel event_index queries (the low-level client is thread-safe, resources are not)
MAX_EVENTS_PER_READ = 500  # a read of more events is refused (a page lists at most 200)
BATCH_GET_KEYS = 100


class _Unchecked:
    def __repr__(self) -> str:
        return "UNCHECKED"


UNCHECKED = _Unchecked()  # `seen` default: no optimistic check


def _visible(row: dict[str, Any]) -> bool:
    """The rows the app reads. TODO(P2, plan participation-fold-in): the call-up rows of the old mirror
    (`source = "lineup"`, ids `lineup#...`) are folded into the person rows by M-P; drop this filter in P2."""
    return row.get("source") != "lineup"


def _conditional_failed(exc: ClientError) -> bool:
    return exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


def _expression(op: Op, account_id: str, seen: Any) -> dict[str, Any]:
    """The UpdateItem/DeleteItem arguments of one op (Key and TableName excluded)."""
    names: dict[str, str] = {"#acc": "account_id"}
    values: dict[str, Any] = {":acc": account_id}
    expression = None
    if op.delete:
        if seen is None:
            raise ValueError("cannot expect a missing row and delete it")
        condition = "attribute_not_exists(id) OR #acc = :acc" if seen is UNCHECKED else "#acc = :acc"
    else:
        if not op.set.get("updated_at"):
            raise ValueError("every row write sets updated_at")
        if any(v is None for v in op.set.values()):
            raise ValueError("absent values are omitted, never stored as None")
        if "id" in op.set or "created_at" in op.set:
            raise ValueError("id and created_at are not set by an op")
        if op.set.get("account_id", account_id) != account_id:
            raise ValueError("a row never changes account")
        parts = []
        for i, (key, value) in enumerate(op.set.items()):
            names[f"#s{i}"], values[f":s{i}"] = key, value
            parts.append(f"#s{i} = :s{i}")
        names["#ca"], values[":ca"] = "created_at", op.set["updated_at"]
        parts.append("#ca = if_not_exists(#ca, :ca)")
        expression = "SET " + ", ".join(parts)
        removes = [f for f in op.remove if f not in op.set]
        if removes:
            names.update({f"#r{i}": f for i, f in enumerate(removes)})
            expression += " REMOVE " + ", ".join(f"#r{i}" for i in range(len(removes)))
        # A row is created only by an op that carries its identity; any other op updates an existing row.
        condition = ("attribute_not_exists(id) OR #acc = :acc" if "account_id" in op.set
                     else "attribute_exists(id) AND #acc = :acc")
    if seen is None:  # optimistic: the row must still be missing
        condition = "attribute_not_exists(id)"
        del names["#acc"], values[":acc"]
    elif seen is not UNCHECKED:  # optimistic: the row must still be the version read
        names["#u"] = "updated_at"
        if seen.get("updated_at"):
            values[":seen"] = seen["updated_at"]
            condition = f"({condition}) AND attribute_exists(id) AND #u = :seen"
        else:
            condition = f"({condition}) AND attribute_exists(id) AND attribute_not_exists(#u)"
    out: dict[str, Any] = {"ConditionExpression": condition, "ExpressionAttributeNames": names,
                           "ExpressionAttributeValues": values}
    if expression:
        out["UpdateExpression"] = expression
    return out


class ParticipationRepo:
    def __init__(self):
        self._table = participation_table()

    # ── reads (tenant-checked; the old call-up rows are never returned) ──

    @staticmethod
    def _owned(item: dict[str, Any] | None, account_id: str) -> dict[str, Any] | None:
        return item if item and item.get("account_id") == account_id and _visible(item) else None

    def get(self, pid: str, account_id: str) -> dict[str, Any] | None:
        return self._owned(self._table.get_item(Key={"id": pid}).get("Item"), account_id)

    def get_consistent(self, pid: str, account_id: str) -> dict[str, Any] | None:
        return self._owned(self._table.get_item(Key={"id": pid}, ConsistentRead=True).get("Item"), account_id)

    def _event_rows(self, event_id: str, account_id: str) -> list[dict[str, Any]]:
        """Every row of an event of this account, the old call-up rows included."""
        rows = query_all(self._table, IndexName="event_index", KeyConditionExpression=Key("event_id").eq(event_id),
                         FilterExpression=Attr("account_id").eq(account_id))
        return [r for r in rows if r.get("account_id") == account_id]

    def list_by_event(self, event_id: str, account_id: str) -> list[dict[str, Any]]:
        return [r for r in self._event_rows(event_id, account_id) if _visible(r)]

    def list_by_user(self, user_id: str, account_id: str) -> list[dict[str, Any]]:
        rows = query_all(self._table, IndexName="user_index", KeyConditionExpression=Key("user_id").eq(user_id),
                         FilterExpression=Attr("account_id").eq(account_id))
        return [r for r in rows if r.get("account_id") == account_id and _visible(r)]

    def list_by_account(self, account_id: str) -> list[dict[str, Any]]:
        rows = query_all(self._table, IndexName="account_id_index",
                         KeyConditionExpression=Key("account_id").eq(account_id))
        return [r for r in rows if r.get("account_id") == account_id and _visible(r)]

    def rows_for_events(self, event_ids: Iterable[str], account_id: str) -> dict[str, list[dict[str, Any]]]:
        """`{event_id: rows}` for every given event (an event without rows gets []): one `event_index` query per
        event, in parallel (8 threads) above 25 events; never a read of the whole account. Index reads are
        eventually consistent. Logs the read count (ids only)."""
        wanted = list(dict.fromkeys(e for e in event_ids if e))
        if len(wanted) > MAX_EVENTS_PER_READ:
            raise ValueError(f"at most {MAX_EVENTS_PER_READ} events per read")
        if len(wanted) <= EVENT_QUERY_LIMIT:
            out = {event_id: self.list_by_event(event_id, account_id) for event_id in wanted}
        else:
            client, table_name = ddb_session.dynamodb.meta.client, self._table.name
            with ThreadPoolExecutor(max_workers=QUERY_THREADS) as pool:
                found = pool.map(lambda event_id: _event_query(client, table_name, event_id, account_id), wanted)
                out = dict(zip(wanted, found))
        logger.info("participation rows read events=%d queries=%d rows=%d", len(wanted), len(wanted),
                    sum(len(rows) for rows in out.values()))
        return out

    def get_many_consistent(self, pids: Iterable[str], account_id: str) -> dict[str, dict[str, Any]]:
        """`{row id: row}` of the rows that exist (this account's, strongly consistent), by batches of 100."""
        wanted = list(dict.fromkeys(p for p in pids if p))
        out: dict[str, dict[str, Any]] = {}
        resource = ddb_session.dynamodb
        for start in range(0, len(wanted), BATCH_GET_KEYS):
            request = {self._table.name: {"Keys": [{"id": pid} for pid in wanted[start:start + BATCH_GET_KEYS]],
                                          "ConsistentRead": True}}
            while request:
                resp = resource.batch_get_item(RequestItems=request)
                for item in resp.get("Responses", {}).get(self._table.name, []):
                    owned = self._owned(item, account_id)
                    if owned:
                        out[owned["id"]] = owned
                request = resp.get("UnprocessedKeys") or None
        return out

    # ── writes ──

    def apply(self, pid: str, account_id: str, op: Op, *, seen: Any = UNCHECKED) -> bool:
        """One conditional write of one row: SET/REMOVE (`created_at` set once; a row is created only when the op
        carries `account_id`) or a delete (a missing row is fine). Refuses another account's row. With `seen` (the
        row as read; None = there was none) the write only happens while the row is still that version
        (optimistic). True when written, False when a condition failed."""
        arguments = _expression(op, account_id, seen)
        try:
            if op.delete:
                self._table.delete_item(Key={"id": pid}, **arguments)
            else:
                self._table.update_item(Key={"id": pid}, **arguments)
        except ClientError as exc:
            if _conditional_failed(exc):
                return False
            raise
        return True

    def transact(self, ops: list[tuple], event_update: dict[str, Any] | None = None) -> None:
        """All-or-nothing: the `(row id, account id, op[, seen])` writes plus an optional update of the event item
        (`{"id", "account_id", "set": {...}, "remove": [...]}`, only an existing event of that account). With `seen`
        (the row as read; None = there was none) an action happens only while the row is still that version. At
        most 100 actions. Raises ddb_transactions.TransactionConflict when a condition fails."""
        items: list[dict[str, Any]] = []
        for pid, account_id, op, *rest in ops:
            seen = rest[0] if rest else UNCHECKED
            action = {"TableName": self._table.name, "Key": {"id": pid}, **_expression(op, account_id, seen)}
            items.append({"Delete": action} if op.delete else {"Update": action})
        if event_update is not None:
            items.append(_event_action(event_update))
        if len(items) > MAX_TRANSACTION_ACTIONS:
            raise ValueError(f"a transaction holds at most {MAX_TRANSACTION_ACTIONS} actions")
        if items:
            transact_write(items)

    def delete_all_of_event(self, event_id: str, account_id: str) -> int:
        """Delete every row of an event of this account (the old call-up rows too); returns how many."""
        rows = self._event_rows(event_id, account_id)
        for row in rows:
            self.apply(row["id"], account_id, Op(delete=True))
        return len(rows)

    def delete(self, pid: str, account_id: str) -> None:
        """Delete one row; a missing row or another account's row is a no-op."""
        self.apply(pid, account_id, Op(delete=True))

    # ── INTERIM writers of the old mirrors (plan participation-fold-in P1.2): services/participation_sync.py,
    # services/event_lineup_sync.py, the step-1/step-3 scripts and migrations/event_migration/merge_events.py still
    # call them; they go with those callers in P1.5/P1.6. ──

    def upsert(self, item: dict[str, Any]) -> None:
        """Set every field of `item` (created_at only when the row is new). Refuses to touch another account's row."""
        fields = {k: v for k, v in item.items() if k not in ("id", "created_at")}
        names = {f"#f{i}": key for i, key in enumerate(fields)}
        values = {f":v{i}": value for i, value in enumerate(fields.values())}
        sets = [f"#f{i} = :v{i}" for i in range(len(fields))]
        names["#ca"] = "created_at"
        values[":ca"] = item["created_at"]
        sets.append("#ca = if_not_exists(#ca, :ca)")
        names["#acc"] = "account_id"
        values[":acc"] = item["account_id"]
        self._table.update_item(
            Key={"id": item["id"]},
            UpdateExpression="SET " + ", ".join(sets),
            ConditionExpression="attribute_not_exists(#acc) OR #acc = :acc",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )

    def create_if_absent(self, item: dict[str, Any]) -> bool:
        """Create-only write (the backfill): True when created, False when the row already existed."""
        try:
            self._table.put_item(Item=item, ConditionExpression="attribute_not_exists(id)")
            return True
        except ClientError as exc:
            if _conditional_failed(exc):
                return False
            raise

    def list_by_match(self, match_id: str, account_id: str) -> list[dict[str, Any]]:
        """The old mirror's call-up rows of a club match (sparse `match_index`)."""
        return query_all(
            self._table, IndexName="match_index",
            KeyConditionExpression=Key("club_match_id").eq(match_id), FilterExpression=Attr("account_id").eq(account_id),
        )

    def delete_by_event(self, event_id: str, account_id: str) -> int:
        """The old mirror's event delete: only the rows it owned (no `source`)."""
        rows = [r for r in self._event_rows(event_id, account_id) if is_booker_row(r)]
        for row in rows:
            self.delete(row["id"], account_id)
        return len(rows)


def _event_action(update: dict[str, Any]) -> dict[str, Any]:
    sets = update.get("set") or {}
    removes = [f for f in update.get("remove") or () if f not in sets]
    if not sets and not removes:
        raise ValueError("an event update changes something")
    if {"id", "account_id"} & (set(sets) | set(removes)):
        raise ValueError("id and account_id never change")
    if any(v is None for v in sets.values()):
        raise ValueError("absent values are omitted, never stored as None")
    names = {"#acc": "account_id"}
    values: dict[str, Any] = {":acc": update["account_id"]}
    parts = []
    for i, (key, value) in enumerate(sets.items()):
        names[f"#e{i}"], values[f":e{i}"] = key, value
        parts.append(f"#e{i} = :e{i}")
    expression = ("SET " + ", ".join(parts)) if parts else ""
    if removes:
        names.update({f"#x{i}": f for i, f in enumerate(removes)})
        expression += (" " if expression else "") + "REMOVE " + ", ".join(f"#x{i}" for i in range(len(removes)))
    return tx_update(club_event_table(), {"id": update["id"]}, expression,
                     condition="attribute_exists(id) AND #acc = :acc", names=names, values=values)


def _event_query(client, table_name: str, event_id: str, account_id: str) -> list[dict[str, Any]]:
    """One event's visible rows of this account, through the resource's (thread-safe) client, which takes and
    returns native Python values like the resource."""
    kwargs: dict[str, Any] = {
        "TableName": table_name, "IndexName": "event_index", "KeyConditionExpression": "#e = :e",
        "FilterExpression": "#a = :a", "ExpressionAttributeNames": {"#e": "event_id", "#a": "account_id"},
        "ExpressionAttributeValues": {":e": event_id, ":a": account_id},
    }
    rows: list[dict[str, Any]] = []
    while True:
        resp = client.query(**kwargs)
        for row in resp.get("Items", []):
            if row.get("account_id") == account_id and _visible(row):
                rows.append(row)
        if not resp.get("LastEvaluatedKey"):
            return rows
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]

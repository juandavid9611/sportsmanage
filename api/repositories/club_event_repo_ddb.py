"""DynamoDB access for the canonical club Event (table `ClubEvent`, env CLUB_EVENT_TABLE_NAME). No business rules
here: what an event contains is decided in core/event_model.py.

Tenant isolation: every read checks `account_id` (on the item, or as a filter on each GSI row) and every write is
conditioned on it, so an id of another account behaves exactly like a missing one. Absent values are never stored as
None and index keys never as "" (the six GSIs are sparse).

Named `ClubEventRepo` while `repositories/event_repo_ddb.py` still holds the read-model `EventRepo`; Part 3 of R2
renames it.
"""
from typing import Any

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from core.event_model import INDEX_KEYS, LINEUP_STAT_KEYS
from .ddb_session import club_event_table
from .ddb_transactions import query_all

MAP_ATTRIBUTES = ("participants", "bookers")  # the maps written one key at a time (RSVP, booker patch)
_START_KEY = {"id", "workspace_id", "start_at"}  # the table key plus the workspace_start_index keys
_MAX_MAP_ATTEMPTS = 3


class InvalidStartKey(ValueError):
    """A page start key that is not ours, or not for this workspace and window (HTTP 400)."""


def _conditional_failed(exc: ClientError) -> bool:
    return exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


def _check_values(fields: dict[str, Any]) -> None:
    for key, value in fields.items():
        if key in INDEX_KEYS and value == "":
            raise ValueError(f"{key} cannot be empty (it keys an index)")


class ClubEventRepo:
    def __init__(self):
        self._table = club_event_table()

    # ── reads ──

    def get(self, event_id: str, account_id: str, *, consistent: bool = True) -> dict[str, Any] | None:
        item = self._table.get_item(Key={"id": event_id}, ConsistentRead=consistent).get("Item")
        return item if item and item.get("account_id") == account_id else None

    def _by_index(self, index: str, key: str, value: str, account_id: str) -> dict[str, Any] | None:
        rows = query_all(self._table, IndexName=index, KeyConditionExpression=Key(key).eq(value),
                         FilterExpression=Attr("account_id").eq(account_id))
        rows = [r for r in rows if r.get("account_id") == account_id]
        # Index rows are eventually consistent: return the item itself, read fresh and tenant-checked.
        return self.get(sorted(rows, key=lambda r: r["id"])[0]["id"], account_id) if rows else None

    def resolve(self, any_id: str, account_id: str) -> dict[str, Any] | None:
        """The event an id names (D4): the event id, else a legacy Calendar id, else a legacy ClubMatch id."""
        if not any_id:
            return None
        return (self.get(any_id, account_id)
                or self._by_index("calendar_index", "calendar_event_id", any_id, account_id)
                or self._by_index("match_index", "club_match_id", any_id, account_id))

    def list_by_account(self, account_id: str, *, page_size: int | None = None) -> list[dict[str, Any]]:
        kwargs: dict[str, Any] = dict(IndexName="account_id_index",
                                      KeyConditionExpression=Key("account_id").eq(account_id))
        if page_size:
            kwargs["Limit"] = page_size
        return [r for r in query_all(self._table, **kwargs) if r.get("account_id") == account_id]

    def list_by_account_window(self, account_id: str, since: str, until: str) -> list[dict[str, Any]]:
        """Every event of the account whose `start_at` (ISO UTC) is in [since, until] (events without a start are
        not in this index), all pages."""
        rows = query_all(self._table, IndexName="account_start_index",
                         KeyConditionExpression=Key("account_id").eq(account_id) & Key("start_at").between(since, until))
        return [r for r in rows if r.get("account_id") == account_id]

    def list_by_workspace(self, workspace_id: str, account_id: str, since: str | None, until: str | None, *,
                          limit: int, start_key: dict[str, Any] | None = None, type: str | None = None):
        """One page of a workspace's events by `start_at` (ISO UTC), oldest first, this account's only. `since` and
        `until` are inclusive bounds; either may be None (no bound). Returns (items, last_key); last_key is None on
        the last page. A page can be empty and still have a last_key (the account filter runs after the limit).
        Events without a start are not in this index (see list_all_of_workspace)."""
        condition = Key("workspace_id").eq(workspace_id)
        if since and until:
            condition &= Key("start_at").between(since, until)
        elif since:
            condition &= Key("start_at").gte(since)
        elif until:
            condition &= Key("start_at").lte(until)
        row_filter = Attr("account_id").eq(account_id)
        if type:
            row_filter &= Attr("type").eq(type)
        kwargs: dict[str, Any] = dict(IndexName="workspace_start_index", KeyConditionExpression=condition,
                                      FilterExpression=row_filter, Limit=limit)
        if start_key is not None:
            kwargs["ExclusiveStartKey"] = self._checked_start_key(start_key, workspace_id, since, until)
        resp = self._table.query(**kwargs)
        items = [i for i in resp.get("Items", [])
                 if i.get("account_id") == account_id and (not type or i.get("type") == type)]
        return items, resp.get("LastEvaluatedKey")

    @staticmethod
    def _checked_start_key(key: Any, workspace_id: str, since: str | None, until: str | None) -> dict[str, str]:
        """Exactly our key, for this workspace, inside the window: a client can never page into another workspace
        or account (the query also filters the account)."""
        if (not isinstance(key, dict) or set(key) != _START_KEY
                or not all(isinstance(v, str) and v for v in key.values())
                or key["workspace_id"] != workspace_id
                or (since and key["start_at"] < since) or (until and key["start_at"] > until)):
            raise InvalidStartKey("Invalid cursor.")
        return key

    def list_all_of_workspace(self, workspace_id: str, account_id: str, type: str | None = None) -> list[dict]:
        """Every event of one workspace, with or without a start (the history lists), optionally of one type."""
        condition = Attr("workspace_id").eq(workspace_id)
        if type:
            condition &= Attr("type").eq(type)
        rows = query_all(self._table, IndexName="account_id_index",
                         KeyConditionExpression=Key("account_id").eq(account_id), FilterExpression=condition)
        return [r for r in rows if r.get("account_id") == account_id and r.get("workspace_id") == workspace_id]

    def list_by_competition(self, competition_id: str, account_id: str) -> list[dict[str, Any]]:
        """The events (matches) of a competition, newest start first, this account's only."""
        rows = query_all(self._table, IndexName="competition_index",
                         KeyConditionExpression=Key("competition_id").eq(competition_id),
                         FilterExpression=Attr("account_id").eq(account_id), ScanIndexForward=False)
        return [r for r in rows if r.get("account_id") == account_id]

    def list_for_public_overview(self, account_id: str, max_items: int = 5000) -> list[dict[str, Any]]:
        """Match and training events of the account with only what the public club overview aggregates (id, type,
        title, start_at, scores, bookers), page by page, stopping at `max_items`."""
        kwargs: dict[str, Any] = {
            "IndexName": "account_id_index",
            "KeyConditionExpression": Key("account_id").eq(account_id),
            "FilterExpression": Attr("type").is_in(["match", "training"]),
            "ProjectionExpression": "#id, #ty, #ti, #st, #sc, #bk",
            "ExpressionAttributeNames": {"#id": "id", "#ty": "type", "#ti": "title", "#st": "start_at",
                                         "#sc": "scores", "#bk": "bookers"},
        }
        items: list[dict[str, Any]] = []
        while len(items) < max_items:
            resp = self._table.query(**kwargs)
            items.extend(resp.get("Items", []))
            if not resp.get("LastEvaluatedKey"):
                break
            kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
        return items[:max_items]

    # ── writes ──

    def create(self, item: dict[str, Any]) -> bool:
        """Create-only write: True when created, False when an item with that id already exists."""
        if not item.get("id") or not item.get("account_id"):
            raise ValueError("id and account_id are required")
        if any(v is None for v in item.values()):
            raise ValueError("absent values are omitted, never stored as None")
        _check_values(item)
        try:
            self._table.put_item(Item=item, ConditionExpression="attribute_not_exists(id)")
            return True
        except ClientError as exc:
            if _conditional_failed(exc):
                return False
            raise

    def update(self, event_id: str, account_id: str, fields: dict[str, Any], *, now: str) -> dict[str, Any] | None:
        """SET the given fields (None = REMOVE), plus `updated_at` and `app_written_at` = now. Only an existing
        event of this account. Returns the stored item after the write (strongly consistent), None when not found."""
        if {"id", "account_id"} & fields.keys():
            raise ValueError("id and account_id never change")
        _check_values(fields)
        sets = {k: v for k, v in fields.items() if v is not None}
        sets.update({"updated_at": now, "app_written_at": now})
        removes = [k for k, v in fields.items() if v is None]
        names = {"#acc": "account_id"}
        values: dict[str, Any] = {":acc": account_id}
        parts = []
        for i, (key, value) in enumerate(sets.items()):
            names[f"#s{i}"], values[f":s{i}"] = key, value
            parts.append(f"#s{i} = :s{i}")
        expression = "SET " + ", ".join(parts)
        if removes:
            names.update({f"#r{i}": key for i, key in enumerate(removes)})
            expression += " REMOVE " + ", ".join(f"#r{i}" for i in range(len(removes)))
        try:
            resp = self._table.update_item(
                Key={"id": event_id}, UpdateExpression=expression,
                ConditionExpression="attribute_exists(id) AND #acc = :acc",
                ExpressionAttributeNames=names, ExpressionAttributeValues=values, ReturnValues="ALL_NEW")
        except ClientError as exc:
            if _conditional_failed(exc):
                return None
            raise
        return resp.get("Attributes")

    def set_map_entry(self, event_id: str, account_id: str, map_name: str, key: str, value: Any, *,
                      now: str) -> dict[str, Any] | None:
        """Atomically set (or, with value None, remove) one key of `participants` or `bookers`, leaving the other
        keys as they are (two RSVPs at once never lose each other). Creates the map when the item has none. Also
        sets `updated_at` and `app_written_at`. Returns the stored item after the write, None when not found."""
        if map_name not in MAP_ATTRIBUTES:
            raise ValueError(f"{map_name} is not a map written by key")
        names = {"#m": map_name, "#k": key, "#acc": "account_id", "#u": "updated_at", "#w": "app_written_at"}
        stamp = {":now": now, ":acc": account_id}
        owned = "attribute_exists(id) AND #acc = :acc"
        for _ in range(_MAX_MAP_ATTEMPTS):
            if value is None:
                attempt = dict(UpdateExpression="REMOVE #m.#k SET #u = :now, #w = :now",
                               ConditionExpression=f"{owned} AND attribute_exists(#m)",
                               ExpressionAttributeNames=names, ExpressionAttributeValues=stamp)
            else:
                attempt = dict(UpdateExpression="SET #m.#k = :v, #u = :now, #w = :now",
                               ConditionExpression=f"{owned} AND attribute_exists(#m)",
                               ExpressionAttributeNames=names, ExpressionAttributeValues={**stamp, ":v": value})
            try:
                return self._table.update_item(Key={"id": event_id}, ReturnValues="ALL_NEW", **attempt)["Attributes"]
            except ClientError as exc:
                if not _conditional_failed(exc):
                    raise
            current = self.get(event_id, account_id)
            if current is None:
                return None
            if map_name in current:
                continue  # the map was created in between: retry the per-key write
            if value is None:
                return current  # nothing to remove
            try:
                return self._table.update_item(
                    Key={"id": event_id}, ReturnValues="ALL_NEW",
                    UpdateExpression="SET #m = :map, #u = :now, #w = :now",
                    ConditionExpression=f"{owned} AND attribute_not_exists(#m)",
                    ExpressionAttributeNames={k: v for k, v in names.items() if k != "#k"},
                    ExpressionAttributeValues={**stamp, ":map": {key: value}})["Attributes"]
            except ClientError as exc:
                if not _conditional_failed(exc):
                    raise
        raise RuntimeError(f"could not write {map_name} of event {event_id}")

    def set_lineup_entry_field(self, event_id: str, account_id: str, index: int, roster_entry_id: str, field: str,
                               value: Any, *, now: str) -> bool:
        """Atomically set one stat of one lineup entry, without rewriting the rest of the lineup. Guarded on the
        entry still sitting at `index` for `roster_entry_id`, so a concurrent lineup save that reordered entries
        makes this return False instead of writing to the wrong player (also False for another account's event)."""
        if field not in LINEUP_STAT_KEYS:
            raise ValueError(f"{field} is not a lineup stat")
        index = int(index)
        try:
            self._table.update_item(
                Key={"id": event_id},
                UpdateExpression=f"SET #lineup.#entries[{index}].#field = :value, #u = :now, #w = :now",
                ExpressionAttributeNames={"#lineup": "lineup", "#entries": "entries", "#field": field,
                                          "#u": "updated_at", "#w": "app_written_at"},
                ExpressionAttributeValues={":value": value, ":now": now},
                ConditionExpression=Attr("account_id").eq(account_id)
                & Attr(f"lineup.entries[{index}].roster_entry_id").eq(roster_entry_id),
            )
        except ClientError as exc:
            if _conditional_failed(exc):
                return False
            raise
        return True

    def delete(self, event_id: str, account_id: str) -> bool:
        """Delete one event of this account: True when deleted, False when missing or another account's."""
        try:
            self._table.delete_item(Key={"id": event_id}, ConditionExpression=Attr("account_id").eq(account_id))
            return True
        except ClientError as exc:
            if _conditional_failed(exc):
                return False
            raise

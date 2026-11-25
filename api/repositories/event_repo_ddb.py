"""DynamoDB access for Event (the unified read model of Calendar, Tour and ClubMatch) and fresh reads of its sources.

No business rules here: what an event contains is decided in core/events.py."""
from typing import Any

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from core.events import OPTIONAL_FIELDS
from .ddb_session import calendar_table, club_match_table, event_table, tour_table
from .ddb_transactions import query_all


class EventRepo:
    def __init__(self):
        self._table = event_table()

    def get(self, event_id: str, account_id: str) -> dict[str, Any] | None:
        item = self._table.get_item(Key={"id": event_id}).get("Item")
        return item if item and item.get("account_id") == account_id else None

    def upsert(self, item: dict[str, Any]) -> None:
        """Make the stored event equal to `item`: set its fields, remove the optional fields it no longer has, keep
        `created_at` (set once) and any attribute the mirror does not own. Refuses another account's row."""
        fields = {k: v for k, v in item.items() if k != "id"}
        names = {f"#f{i}": key for i, key in enumerate(fields)}
        values = {f":v{i}": value for i, value in enumerate(fields.values())}
        sets = [f"#f{i} = :v{i}" for i in range(len(fields))]
        names["#ca"] = "created_at"
        values[":ca"] = item.get("synced_at") or ""
        sets.append("#ca = if_not_exists(#ca, :ca)")
        expression = "SET " + ", ".join(sets)
        removes = [f for f in OPTIONAL_FIELDS if f not in fields]
        if removes:
            names.update({f"#r{i}": key for i, key in enumerate(removes)})
            expression += " REMOVE " + ", ".join(f"#r{i}" for i in range(len(removes)))
        names["#acc"] = "account_id"
        values[":acc"] = item["account_id"]
        self._table.update_item(
            Key={"id": item["id"]},
            UpdateExpression=expression,
            ConditionExpression="attribute_not_exists(#acc) OR #acc = :acc",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )

    def create_if_absent(self, item: dict[str, Any]) -> bool:
        """Create-only write (the backfill): True when created, False when the row already existed."""
        try:
            self._table.put_item(Item={**item, "created_at": item.get("synced_at") or ""},
                                 ConditionExpression="attribute_not_exists(id)")
            return True
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise

    def delete(self, event_id: str, account_id: str) -> None:
        """Delete one event; a missing row or another account's row is a no-op."""
        try:
            self._table.delete_item(
                Key={"id": event_id},
                ConditionExpression="attribute_not_exists(account_id) OR account_id = :acc",
                ExpressionAttributeValues={":acc": account_id},
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise

    def list_by_account(self, account_id: str) -> list[dict[str, Any]]:
        return query_all(
            self._table, IndexName="account_id_index", KeyConditionExpression=Key("account_id").eq(account_id),
        )

    def list_by_account_window(self, account_id: str, since: str, until: str) -> list[dict[str, Any]]:
        """Events whose `start_at` (ISO UTC) is in [since, until]. Events without a start are not indexed."""
        return query_all(
            self._table, IndexName="account_start_index",
            KeyConditionExpression=Key("account_id").eq(account_id) & Key("start_at").between(since, until),
        )

    def list_by_workspace(self, workspace_id: str, account_id: str) -> list[dict[str, Any]]:
        """Every event of one workspace that has a start (the index skips the others); this account's only."""
        return query_all(
            self._table, IndexName="workspace_start_index",
            KeyConditionExpression=Key("workspace_id").eq(workspace_id),
            FilterExpression=Attr("account_id").eq(account_id),
        )

    def page_by_workspace_window(self, workspace_id: str, account_id: str, since: str, until: str, *, limit: int,
                                 start_key: dict[str, Any] | None = None):
        """One page of a workspace's events with `start_at` in [since, until], oldest first, this account's only.
        Returns (items, last_key); last_key is None on the last page. A page can be empty and still have a
        last_key (the account filter runs after the limit)."""
        kwargs: dict[str, Any] = dict(
            IndexName="workspace_start_index",
            KeyConditionExpression=Key("workspace_id").eq(workspace_id) & Key("start_at").between(since, until),
            FilterExpression=Attr("account_id").eq(account_id),
            Limit=limit,
        )
        if start_key:
            kwargs["ExclusiveStartKey"] = start_key
        resp = self._table.query(**kwargs)
        return resp.get("Items", []), resp.get("LastEvaluatedKey")


class EventSources:
    """Strongly consistent, tenant-checked reads of the three source tables: `get(kind, id, account_id)`."""

    def __init__(self):
        self._tables = {"calendar": calendar_table(), "tour": tour_table(), "match": club_match_table()}

    def get(self, kind: str, item_id: str, account_id: str) -> dict[str, Any] | None:
        item = self._tables[kind].get_item(Key={"id": item_id}, ConsistentRead=True).get("Item")
        return item if item and item.get("account_id") == account_id else None

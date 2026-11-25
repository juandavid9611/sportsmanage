"""DynamoDB access for Participation (one record per event and person). No business rules here."""
from typing import Any

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from core.participation_legacy import is_booker_row
from .ddb_session import participation_table
from .ddb_transactions import query_all


class ParticipationRepo:
    def __init__(self):
        self._table = participation_table()

    def get(self, pid: str, account_id: str) -> dict[str, Any] | None:
        item = self._table.get_item(Key={"id": pid}).get("Item")
        return item if item and item.get("account_id") == account_id else None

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
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise

    def delete(self, pid: str, account_id: str) -> None:
        """Delete one row; a missing row or another account's row is a no-op."""
        try:
            self._table.delete_item(
                Key={"id": pid},
                ConditionExpression="attribute_not_exists(account_id) OR account_id = :acc",
                ExpressionAttributeValues={":acc": account_id},
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise

    def list_by_event(self, event_id: str, account_id: str) -> list[dict[str, Any]]:
        return query_all(
            self._table, IndexName="event_index",
            KeyConditionExpression=Key("event_id").eq(event_id), FilterExpression=Attr("account_id").eq(account_id),
        )

    def list_by_user(self, user_id: str, account_id: str) -> list[dict[str, Any]]:
        return query_all(
            self._table, IndexName="user_index",
            KeyConditionExpression=Key("user_id").eq(user_id), FilterExpression=Attr("account_id").eq(account_id),
        )

    def list_by_match(self, match_id: str, account_id: str) -> list[dict[str, Any]]:
        """Lineup rows of a club match (sparse `match_index`: only lineup rows carry `club_match_id`)."""
        return query_all(
            self._table, IndexName="match_index",
            KeyConditionExpression=Key("club_match_id").eq(match_id), FilterExpression=Attr("account_id").eq(account_id),
        )

    def list_by_account(self, account_id: str) -> list[dict[str, Any]]:
        return query_all(
            self._table, IndexName="account_id_index", KeyConditionExpression=Key("account_id").eq(account_id),
        )

    def delete_by_event(self, event_id: str, account_id: str) -> int:
        """Delete every BOOKER row of an event in this account (rows of other sources are kept: their own mirror
        owns them); returns how many."""
        rows = [r for r in self.list_by_event(event_id, account_id) if is_booker_row(r)]
        for row in rows:
            self.delete(row["id"], account_id)
        return len(rows)

"""History and comments of a training week (PlanReview table). Row id "{week_id}#{created_at}#{suffix}", so the
account index returns the rows of a week in order."""
from typing import Any
from uuid import uuid4

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from .ddb_session import plan_review_table
from .ddb_transactions import query_all, tx_put


class PlanReviewRepo:
    def __init__(self):
        self._table = plan_review_table()

    @staticmethod
    def new_id(week_id: str, now: str) -> str:
        return f"{week_id}#{now}#{uuid4().hex[:8]}"

    def put_op(self, row: dict[str, Any]) -> dict[str, Any]:
        return tx_put(self._table, row)

    def put(self, row: dict[str, Any]) -> None:
        self._table.put_item(Item=row)

    def get(self, row_id: str, account_id: str) -> dict[str, Any] | None:
        row = self._table.get_item(Key={"id": row_id}, ConsistentRead=True).get("Item")
        return row if row and row.get("account_id") == account_id else None

    def mark_notice(self, notice_id: str, account_id: str, workspace_id: str) -> bool:
        """Remember that a notice goes out. False if it already did."""
        try:
            self._table.put_item(Item={"id": notice_id, "account_id": account_id, "workspace_id": workspace_id},
                                 ConditionExpression="attribute_not_exists(id)")
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
            return False
        return True

    def list_for_week(self, week_id: str, account_id: str) -> list[dict[str, Any]]:
        return query_all(self._table, IndexName="account_id_index",
                         KeyConditionExpression=Key("account_id").eq(account_id) & Key("id").begins_with(f"{week_id}#"))

    def set_resolved(self, row_id: str, resolved: bool, user_id: str, now: str) -> None:
        self._table.update_item(
            Key={"id": row_id}, UpdateExpression="SET resolved = :r, resolved_by = :u, resolved_at = :n",
            ConditionExpression="attribute_exists(id)",
            ExpressionAttributeValues={":r": resolved, ":u": user_id, ":n": now})

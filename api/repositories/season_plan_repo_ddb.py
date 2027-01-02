"""Season plans (SeasonPlan table), one row each, with their periods and mesocycles inside."""
from typing import Any

from boto3.dynamodb.conditions import Attr, Key

from .ddb_session import season_plan_table
from .ddb_transactions import TransactionConflict, query_all, transact_write, tx_put, tx_update
from .training_session_repo_ddb import StatusConflict


class SeasonPlanRepo:
    def __init__(self):
        self._table = season_plan_table()

    def get_in(self, plan_id: str, workspace_id: str, account_id: str) -> dict[str, Any] | None:
        item = self._table.get_item(Key={"id": plan_id}, ConsistentRead=True).get("Item")
        mine = item and item.get("account_id") == account_id and item.get("workspace_id") == workspace_id
        return item if mine else None

    def list_by_workspace(self, workspace_id: str, account_id: str) -> list[dict[str, Any]]:
        """Newest season first."""
        return query_all(self._table, IndexName="workspace_start_index", ScanIndexForward=False,
                         KeyConditionExpression=Key("workspace_id").eq(workspace_id),
                         FilterExpression=Attr("account_id").eq(account_id))

    def create(self, item: dict[str, Any]) -> None:
        self._write([tx_put(self._table, item, condition="attribute_not_exists(id)")],
                    "You already have a season that starts that day")

    def update(self, item: dict[str, Any], updates: dict[str, Any], *with_it: dict[str, Any]) -> None:
        """Set attributes only if nobody changed the plan since `item` was read, together with other operations."""
        self._write([tx_update(
            self._table, {"id": item["id"]}, "SET " + ", ".join(f"#{k} = :{k}" for k in updates),
            condition="#updated_at = :read", names={"#updated_at": "updated_at", **{f"#{k}": k for k in updates}},
            values={":read": item["updated_at"], **{f":{k}": v for k, v in updates.items()}}), *with_it])

    def delete(self, item: dict[str, Any]) -> None:
        self._write([{"Delete": {"TableName": self._table.name, "Key": {"id": item["id"]},
                                 "ConditionExpression": "updated_at = :read",
                                 "ExpressionAttributeValues": {":read": item["updated_at"]}}}])

    @staticmethod
    def _write(ops: list[dict[str, Any]], conflict: str = "Somebody saved this season meanwhile, reload and retry"):
        try:
            transact_write(ops)
        except TransactionConflict as e:
            raise StatusConflict(conflict) from e

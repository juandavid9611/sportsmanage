"""The task library (TrainingTask table) of a club.

Two kinds of row: a task (id = uuid, in the account index), with its drawing in the TrainingDiagram table under
"task#{id}"; and the favourites of a person (id = "favorites#{account}#{user}", without `account_id` so they stay
out of that index).
"""
from typing import Any

from boto3.dynamodb.conditions import Key

from .ddb_session import training_diagram_table, training_task_table
from .ddb_transactions import TransactionConflict, query_all, transact_write, tx_put, tx_update
from .training_diagram_repo_ddb import diagram_id, load_diagram
from .training_session_repo_ddb import StatusConflict

DIAGRAM_OWNER = "task"


class TrainingTaskRepo:
    def __init__(self):
        self._table = training_task_table()

    def get(self, task_id: str, account_id: str) -> dict[str, Any] | None:
        item = self._table.get_item(Key={"id": task_id}, ConsistentRead=True).get("Item")
        return item if item and item.get("account_id") == account_id else None

    def list_by_account(self, account_id: str) -> list[dict[str, Any]]:
        return query_all(self._table, IndexName="account_id_index",
                         KeyConditionExpression=Key("account_id").eq(account_id))

    def get_diagram(self, task_id: str, account_id: str) -> Any:
        row = training_diagram_table().get_item(
            Key={"id": diagram_id(DIAGRAM_OWNER, task_id)}, ConsistentRead=True).get("Item")
        return load_diagram(row) if row and row.get("account_id") == account_id else None

    def put(self, item: dict[str, Any], diagram: dict[str, Any] | None, *, read_at: str | None = None) -> None:
        """Store a task and its drawing together. `read_at`: the `updated_at` it had when it was read (an edit)."""
        values = {":read": read_at} if read_at else None
        condition = "updated_at = :read" if read_at else "attribute_not_exists(id)"
        self._write([
            tx_put(self._table, item, condition=condition, values=values),
            tx_put(training_diagram_table(), diagram) if diagram else self._drop_diagram(item["id"]),
        ])

    def delete(self, item: dict[str, Any]) -> None:
        self._write([
            {"Delete": {"TableName": self._table.name, "Key": {"id": item["id"]},
                        "ConditionExpression": "updated_at = :read",
                        "ExpressionAttributeValues": {":read": item["updated_at"]}}},
            self._drop_diagram(item["id"]),
        ])

    def set_share(self, task: dict[str, Any], share: str, user_id: str, now: str) -> None:
        self._write([tx_update(
            self._table, {"id": task["id"]}, "SET #share = :share, shared_by = :user, updated_at = :now",
            condition="updated_at = :read", names={"#share": "share"},
            values={":share": share, ":user": user_id, ":now": now, ":read": task["updated_at"]})])

    def favorites(self, account_id: str, user_id: str) -> set[str]:
        item = self._table.get_item(Key={"id": self._favorites_id(account_id, user_id)}).get("Item") or {}
        return set(item.get("task_ids") or ())

    def set_favorite(self, account_id: str, user_id: str, task_id: str, favorite: bool) -> None:
        self._table.update_item(Key={"id": self._favorites_id(account_id, user_id)},
                                UpdateExpression=f"{'ADD' if favorite else 'DELETE'} task_ids :task",
                                ExpressionAttributeValues={":task": {task_id}})

    @staticmethod
    def _favorites_id(account_id: str, user_id: str) -> str:
        return f"favorites#{account_id}#{user_id}"

    @staticmethod
    def _drop_diagram(task_id: str) -> dict[str, Any]:
        return {"Delete": {"TableName": training_diagram_table().name,
                           "Key": {"id": diagram_id(DIAGRAM_OWNER, task_id)}}}

    @staticmethod
    def _write(ops: list[dict[str, Any]]) -> None:
        try:
            transact_write(ops)
        except TransactionConflict as e:
            raise StatusConflict("The task changed meanwhile, reload and retry") from e

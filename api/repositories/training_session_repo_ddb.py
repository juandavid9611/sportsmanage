from typing import Any, Iterable

from boto3.dynamodb.conditions import Attr, Key

from .ddb_session import training_diagram_table, training_session_table
from .ddb_transactions import TransactionConflict, query_all, transact_write, tx_put, tx_update


class StatusConflict(Exception):
    """The session is no longer in the state the caller expected."""


class TrainingSessionRepo:
    """DynamoDB-backed repository for the TrainingSession table."""

    def __init__(self):
        self._table = training_session_table()
        self._account_gsi = "account_id_index"

    def get(self, session_id: str, account_id: str) -> dict[str, Any] | None:
        resp = self._table.get_item(Key={"id": session_id}, ConsistentRead=True)
        item = resp.get("Item")
        if item and item.get("account_id") != account_id:
            return None
        return item

    def list_by_workspace(self, workspace_id: str, account_id: str) -> list[dict[str, Any]]:
        return query_all(
            self._table,
            IndexName=self._account_gsi,
            KeyConditionExpression=Key("account_id").eq(account_id),
            FilterExpression=Attr("workspace_id").eq(workspace_id),
        )

    def put(self, item: dict[str, Any], diagrams: Iterable[dict[str, Any]] = ()) -> None:
        """Store a new session together with its diagram rows."""
        if "account_id" not in item:
            raise ValueError("account_id is required")
        self._write([tx_put(self._table, item, condition="attribute_not_exists(id)"), *self._diagram_puts(diagrams)])

    def update(
        self,
        session_id: str,
        account_id: str,
        updates: dict[str, Any],
        expected_statuses: list[str] | None = None,
        *,
        expected_updated_at: str | None = None,
        diagrams: Iterable[dict[str, Any]] = (),
    ) -> None:
        """Set attributes and store `diagrams`, all or nothing. StatusConflict if the session left
        `expected_statuses`, or somebody saved it after `expected_updated_at`."""
        if not updates:
            return
        condition, names, values = self._condition(account_id, expected_statuses, expected_updated_at)
        names.update({f"#{k}": k for k in updates})
        values.update({f":{k}": v for k, v in updates.items()})
        self._write([
            tx_update(self._table, {"id": session_id}, "SET " + ", ".join(f"#{k} = :{k}" for k in updates),
                      condition=condition, names=names, values=values),
            *self._diagram_puts(diagrams),
        ])

    def delete(self, session_id: str, account_id: str, expected_statuses: list[str] | None = None,
               diagram_ids: Iterable[str] = ()) -> None:
        """Delete a session and its diagrams; fails with StatusConflict if it left `expected_statuses` meanwhile."""
        condition, names, values = self._condition(account_id, expected_statuses)
        self._write([
            {"Delete": {"TableName": self._table.name, "Key": {"id": session_id}, "ConditionExpression": condition,
                        "ExpressionAttributeNames": names, "ExpressionAttributeValues": values}},
            *({"Delete": {"TableName": training_diagram_table().name, "Key": {"id": i}}} for i in diagram_ids),
        ])

    @staticmethod
    def delete_diagrams(diagram_ids: Iterable[str]) -> None:
        """Rows of exercises that are no longer in a saved session (nothing points at them)."""
        with training_diagram_table().batch_writer() as batch:
            for i in diagram_ids:
                batch.delete_item(Key={"id": i})

    @staticmethod
    def _diagram_puts(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        return [tx_put(training_diagram_table(), row) for row in rows]

    @staticmethod
    def _condition(account_id: str, statuses: list[str] | None = None,
                   updated_at: str | None = None) -> tuple[str, dict[str, str], dict[str, Any]]:
        parts, names, values = ["#c_account = :c_account"], {"#c_account": "account_id"}, {":c_account": account_id}
        if statuses:
            parts.append(f"#c_status IN ({', '.join(f':c_status{i}' for i in range(len(statuses)))})")
            names["#c_status"] = "status"
            values.update({f":c_status{i}": status for i, status in enumerate(statuses)})
        if updated_at:
            parts.append("#c_updated = :c_updated")
            names["#c_updated"] = "updated_at"
            values[":c_updated"] = updated_at
        return " AND ".join(parts), names, values

    @staticmethod
    def _write(ops: list[dict[str, Any]]) -> None:
        try:
            transact_write(ops)
        except TransactionConflict as e:
            raise StatusConflict("The session changed meanwhile, reload and retry") from e

"""Training weeks (Microcycle table). A week holds the ids of its sessions in a string set (`session_ids`), changed in
the same transaction as the session: the week row alone says what belongs to it, without waiting for an index."""
from datetime import date, timedelta
from typing import Any

from boto3.dynamodb.conditions import Attr, Key

from core.microcycle import MAX_DAYS

from .ddb_session import microcycle_table
from .ddb_transactions import query_all, tx_put, tx_update

MAX_SESSIONS = 30
EDITABLE_STATUSES = ("draft", "rejected")


class MicrocycleRepo:
    def __init__(self):
        self._table = microcycle_table()

    def get(self, microcycle_id: str, account_id: str) -> dict[str, Any] | None:
        item = self._table.get_item(Key={"id": microcycle_id}, ConsistentRead=True).get("Item")
        return item if item and item.get("account_id") == account_id else None

    def get_in(self, microcycle_id: str, workspace_id: str, account_id: str) -> dict[str, Any] | None:
        item = self.get(microcycle_id, account_id)
        return item if item and item.get("workspace_id") == workspace_id else None

    def list_overlapping(self, workspace_id: str, account_id: str, since: str, until: str) -> list[dict[str, Any]]:
        """The weeks of a category that touch [since, until] (YYYY-MM-DD, inclusive), oldest first."""
        earliest = (date.fromisoformat(since) - timedelta(days=MAX_DAYS - 1)).isoformat()
        return query_all(
            self._table,
            IndexName="workspace_start_index",
            KeyConditionExpression=Key("workspace_id").eq(workspace_id) & Key("start_date").between(earliest, until),
            FilterExpression=Attr("account_id").eq(account_id) & Attr("end_date").gte(since),
        )

    # ── transaction operations ──

    def create_op(self, item: dict[str, Any]) -> dict[str, Any]:
        return tx_put(self._table, item, condition="attribute_not_exists(id)")

    def update_op(self, item: dict[str, Any], updates: dict[str, Any], *,
                  same_sessions: bool = False) -> dict[str, Any]:
        """Set attributes only if nobody changed the week since `item` was read (`same_sessions`: nor its sessions)."""
        names = {"#c_updated": "updated_at", "#c_status": "status", **{f"#{k}": k for k in updates}}
        values = {":c_updated": item["updated_at"], ":c_status": item["status"], **{f":{k}": v for k, v in updates.items()}}
        condition = "#c_updated = :c_updated AND #c_status = :c_status"
        if same_sessions:
            condition += " AND " + self._same_sessions(item, values)
        return tx_update(self._table, {"id": item["id"]}, "SET " + ", ".join(f"#{k} = :{k}" for k in updates),
                         condition=condition, names=names, values=values)

    @staticmethod
    def _same_sessions(item: dict[str, Any], values: dict[str, Any]) -> str:
        if not item.get("session_ids"):
            return "attribute_not_exists(session_ids)"
        values[":ids"] = item["session_ids"]
        return "session_ids = :ids"

    def delete_op(self, item: dict[str, Any]) -> dict[str, Any]:
        """Delete the week exactly as read: same status and same sessions."""
        values = {":s": item["status"]}
        condition = "#s = :s AND " + self._same_sessions(item, values)
        return {"Delete": {
            "TableName": self._table.name, "Key": {"id": item["id"]},
            "ConditionExpression": condition, "ExpressionAttributeNames": {"#s": "status"},
            "ExpressionAttributeValues": values,
        }}

    def link_op(self, microcycle_id: str, account_id: str, session_id: str) -> dict[str, Any]:
        return self._sessions_op(microcycle_id, account_id, "ADD", session_id,
                                 " AND (attribute_not_exists(session_ids) OR size(session_ids) < :max)", {":max": MAX_SESSIONS})

    def unlink_op(self, microcycle_id: str, account_id: str, session_id: str) -> dict[str, Any]:
        return self._sessions_op(microcycle_id, account_id, "DELETE", session_id)

    def _sessions_op(self, microcycle_id, account_id, action, session_id, extra="", extra_values=None):
        return tx_update(
            self._table, {"id": microcycle_id}, f"{action} session_ids :sid",
            condition="account_id = :account AND #s IN (:draft, :rejected)" + extra, names={"#s": "status"},
            values={":sid": {session_id}, ":account": account_id, ":draft": "draft", ":rejected": "rejected",
                    **(extra_values or {})})

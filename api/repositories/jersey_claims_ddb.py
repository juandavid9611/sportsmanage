"""Jersey number claims in the Order table (rules and item shape in core/jersey_numbers.py).

The writes are transaction items built here (pure, unit-tested) and run by `OrderRepo` in the SAME
`TransactWriteItems` as the order put (create) or the status change (cancel / refund), so a claim never exists for
an order that was not written and an order is never cancelled while keeping its numbers.

Reading the 100 numbers of a workspace is ONE BatchGetItem of the 100 deterministic keys
(`jersey#<account>#<workspace>#0..99`): no index, no scan, no infra change.
"""
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from core.jersey_numbers import (
    CLAIM_FOR, RELEASE_BACK_TO_RESERVED, RELEASE_DELETE, RELEASE_REMOVE_ORDER, STATE_RESERVED, STATE_TAKEN,
    claim_id, release_action, workspace_claim_ids,
)

from .ddb_batch import batch_get_items
from .ddb_session import order_table

_NAMES = {"#acc": "account", "#ws": "workspace", "#num": "number", "#st": "state", "#own": "owner_user_ids"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_claim_update(table_name: str, account_id: str, workspace_id: str, number: int, user_id: str,
                       order_id: str, now: Optional[str] = None) -> Dict[str, Any]:
    """Take (or keep) `number` for `user_id` and add `order_id` to the orders holding it.

    The condition is the whole race guard: the write succeeds only if the item does not exist yet (a free number)
    or `user_id` is one of its owners (their reserved number, or one they already hold). Two buyers of the same
    free number: DynamoDB applies the two conditional writes one after the other; the second finds the item with
    another owner and fails, which cancels its whole transaction (no order, no stock taken)."""
    now = now or _now_iso()
    return {
        "Update": {
            "TableName": table_name,
            "Key": {"id": claim_id(account_id, workspace_id, number)},
            "UpdateExpression": (
                "SET claim_for = :cf, #acc = :acc, #ws = :ws, #num = :num, #st = :taken, "
                "owner_user_id = if_not_exists(owner_user_id, :u), #own = if_not_exists(#own, :us), "
                "created_at = if_not_exists(created_at, :now), updated_at = :now "
                "ADD order_ids :oids"
            ),
            "ConditionExpression": (
                "attribute_not_exists(id) OR (contains(#own, :u) AND #acc = :acc AND #ws = :ws)"
            ),
            "ExpressionAttributeNames": dict(_NAMES),
            "ExpressionAttributeValues": {
                ":cf": CLAIM_FOR, ":acc": account_id, ":ws": workspace_id, ":num": int(number),
                ":taken": STATE_TAKEN, ":u": user_id, ":us": [user_id], ":now": now, ":oids": {order_id},
            },
        }
    }


def build_release(table_name: str, claim: Dict[str, Any], order_id: str,
                  now: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The transaction item that releases `order_id` from `claim` as read, or None when there is nothing to do.

    Each write is conditioned on the claim still being as read (the order holds it, and it is the last one or not),
    so a concurrent claim by another order of the same owner is never lost: the transaction is cancelled and the
    caller re-reads and retries."""
    action = release_action(claim, order_id)
    key = {"id": claim["id"]} if claim else None
    oid = {":oid": order_id, ":one": 1}
    if action == RELEASE_REMOVE_ORDER:
        return {"Update": {
            "TableName": table_name, "Key": key,
            "UpdateExpression": "SET updated_at = :now DELETE order_ids :oids",
            "ConditionExpression": "contains(order_ids, :oid) AND size(order_ids) > :one",
            "ExpressionAttributeValues": {**oid, ":now": now or _now_iso(), ":oids": {order_id}},
        }}
    if action == RELEASE_BACK_TO_RESERVED:
        return {"Update": {
            "TableName": table_name, "Key": key,
            "UpdateExpression": "SET #st = :reserved, updated_at = :now REMOVE order_ids",
            "ConditionExpression": "contains(order_ids, :oid) AND size(order_ids) = :one AND reserved = :yes",
            "ExpressionAttributeNames": {"#st": "state"},
            "ExpressionAttributeValues": {**oid, ":reserved": STATE_RESERVED, ":now": now or _now_iso(),
                                          ":yes": True},
        }}
    if action == RELEASE_DELETE:
        return {"Delete": {
            "TableName": table_name, "Key": key,
            "ConditionExpression": ("contains(order_ids, :oid) AND size(order_ids) = :one "
                                    "AND attribute_not_exists(reserved)"),
            "ExpressionAttributeValues": oid,
        }}
    return None


def build_reserved_put(table_name: str, account_id: str, workspace_id: str, number: int, user_ids: List[str],
                       now: Optional[str] = None) -> Dict[str, Any]:
    """Create-only put of a reserved number (the load script): never overwrites an existing claim."""
    now = now or _now_iso()
    return {
        "TableName": table_name,
        "Item": {
            "id": claim_id(account_id, workspace_id, number), "claim_for": CLAIM_FOR, "account": account_id,
            "workspace": workspace_id, "number": int(number), "state": STATE_RESERVED, "reserved": True,
            "owner_user_id": user_ids[0], "owner_user_ids": list(user_ids), "created_at": now, "updated_at": now,
        },
        "ConditionExpression": "attribute_not_exists(id)",
    }


def build_reservation_upgrade(table_name: str, claim: Dict[str, Any], new_owners: List[str],
                              now: Optional[str] = None) -> Dict[str, Any]:
    """Make an existing claim (held by, or reserved for, one of the reserved player's ids) a reserved number with
    `new_owners`, keeping its state and orders (the load script). Conditioned on the claim being exactly as read
    (`updated_at`) and still having its holder, so a concurrent order or release is never overwritten."""
    values: Dict[str, Any] = {":yes": True, ":owners": list(new_owners), ":now": now or _now_iso()}
    if claim.get("updated_at"):
        condition = "attribute_exists(id) AND updated_at = :seen"
        values[":seen"] = claim["updated_at"]
    else:
        condition = "attribute_exists(id) AND attribute_not_exists(updated_at)"
    if claim.get("owner_user_id"):
        condition += " AND contains(owner_user_ids, :holder)"
        values[":holder"] = claim["owner_user_id"]
    return {
        "TableName": table_name,
        "Key": {"id": claim["id"]},
        "UpdateExpression": "SET reserved = :yes, owner_user_ids = :owners, updated_at = :now",
        "ConditionExpression": condition,
        "ExpressionAttributeValues": values,
    }


class JerseyClaimRepo:
    def __init__(self, table=None):
        self.table = table or order_table()

    def _batch_get(self, ids: Iterable[str]) -> List[Dict[str, Any]]:
        client = self.table.meta.client
        return batch_get_items(
            lambda request: client.batch_get_item(RequestItems=request),
            self.table.name, [{"id": i} for i in ids], consistent_read=True,
        )

    def list_workspace(self, account_id: str, workspace_id: str) -> List[Dict[str, Any]]:
        """Every claim of the workspace: ONE BatchGetItem of its 100 known keys (absent keys are free numbers)."""
        return self._batch_get(workspace_claim_ids(account_id, workspace_id))

    def get_many(self, account_id: str, workspace_id: str, numbers: Iterable[int]) -> Dict[int, Dict[str, Any]]:
        """The claims of `numbers` as stored now (strongly consistent), by number; a free number is absent."""
        wanted = {claim_id(account_id, workspace_id, n): int(n) for n in numbers}
        if not wanted:
            return {}
        return {wanted[item["id"]]: item for item in self._batch_get(wanted) if item["id"] in wanted}

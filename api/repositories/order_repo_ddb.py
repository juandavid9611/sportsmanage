import logging
import os
import random
import time
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Attr, Key

from decimal import Decimal
from .ddb_session import order_table, product_table
from .jersey_claims_ddb import JerseyClaimRepo, build_claim_update, build_release

logger = logging.getLogger(__name__)

# DynamoDB limit of items in one TransactWriteItems.
MAX_TRANSACTION_ITEMS = 100
# A release that loses a race with another order of the same owner is re-read and retried this many times.
RELEASE_ATTEMPTS = 3


class StockConflictError(Exception):
    """A product no longer has enough stock (or is gone/unpublished) at write time."""


class StatusConflictError(Exception):
    """The order status changed concurrently; the transition was not applied."""


class JerseyConflictError(Exception):
    """A jersey number of the order is held by (or reserved for) another user; nothing was written."""

    def __init__(self, numbers: List[int]):
        super().__init__(f"jersey numbers not available: {numbers}")
        self.numbers = numbers


class BusyError(Exception):
    """The transaction kept colliding with others in flight on the same items (TransactionConflict); nothing was
    written and the caller may simply try again."""


# A transaction cancelled only by TransactionConflict (another transaction in flight on the same product or claim
# item, no condition failed) is sent again, as is, this many times after a short jittered pause.
TRANSIENT_RETRIES = 3


def _cancellation_codes(exc: Exception) -> List[str]:
    reasons = getattr(exc, "response", {}).get("CancellationReasons") or []
    return [(r or {}).get("Code", "None") for r in reasons]


def is_transient(codes: List[str]) -> bool:
    """Every reason is None or TransactionConflict, and at least one is TransactionConflict: no condition failed,
    nothing was written, and resending the same transaction is safe (the order put is attribute_not_exists(id) and
    every claim is conditional)."""
    return bool(codes) and "TransactionConflict" in codes and all(
        c in ("None", "TransactionConflict") for c in codes)


def _jitter() -> float:
    return random.uniform(0.02, 0.08)


def to_decimal(value: Any) -> Decimal:
    """Convierte int/float/str/None a Decimal de forma segura."""
    if isinstance(value, Decimal):
        return value
    if value is None:
        return Decimal("0")
    return Decimal(str(value))


# ---- pure transaction item builders (unit-tested; no AWS calls) ---------------

def build_stock_decrement(product_table_name: str, product_id: str, account_id: str, qty: int) -> Dict[str, Any]:
    """Atomically take `qty` units. Fails the whole transaction unless the product belongs to
    the account, is published and has available >= qty."""
    return {
        "Update": {
            "TableName": product_table_name,
            "Key": {"pk": f"PRODUCT#{product_id}", "sk": "PRODUCT"},
            "UpdateExpression": "ADD available :negq, total_sold :q, gsi2_sk :negq, neg_total_sold :negq",
            "ConditionExpression": "attribute_exists(pk) AND account_id = :acc AND (attribute_not_exists(publish) OR publish = :pub) AND available >= :q",
            "ExpressionAttributeValues": {
                ":q": int(qty),
                ":negq": -int(qty),
                ":acc": account_id,
                ":pub": "published",
            },
        }
    }


def build_stock_restore(product_table_name: str, product_id: str, account_id: str, qty: int) -> Dict[str, Any]:
    """Give `qty` units back (cancel / refund)."""
    return {
        "Update": {
            "TableName": product_table_name,
            "Key": {"pk": f"PRODUCT#{product_id}", "sk": "PRODUCT"},
            "UpdateExpression": "ADD available :q, total_sold :negq, gsi2_sk :q, neg_total_sold :q",
            "ConditionExpression": "attribute_exists(pk) AND account_id = :acc",
            "ExpressionAttributeValues": {":q": int(qty), ":negq": -int(qty), ":acc": account_id},
        }
    }


def build_order_put(order_table_name: str, item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "Put": {
            "TableName": order_table_name,
            "Item": item,
            "ConditionExpression": "attribute_not_exists(id)",
        }
    }


def build_status_update(
    order_table_name: str, order_id: str, account_id: str, old: str, new: str, event: Dict[str, Any]
) -> Dict[str, Any]:
    """Conditional status change + history append in one expression (no whole-item put)."""
    return {
        "TableName": order_table_name,
        "Key": {"id": order_id},
        "UpdateExpression": "SET #st = :new, history = list_append(if_not_exists(history, :empty), :evt)",
        "ConditionExpression": "#st = :old AND account_id = :acc",
        "ExpressionAttributeNames": {"#st": "status"},
        "ExpressionAttributeValues": {
            ":new": new, ":old": old, ":acc": account_id, ":empty": [], ":evt": [event],
        },
    }


def build_create_transaction(
    order_table_name: str,
    product_table_name: str,
    order_item: Dict[str, Any],
    account_id: str,
    quantities: Dict[str, int],
    jersey: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Order put, one stock decrement per product, then one claim per distinct jersey number
    (`jersey` = {workspace_id, user_id, numbers}); the claims come last so their index is known."""
    items = [build_order_put(order_table_name, order_item)]
    items += [build_stock_decrement(product_table_name, pid, account_id, q) for pid, q in quantities.items()]
    for number in sorted(set((jersey or {}).get("numbers") or [])):
        items.append(build_claim_update(
            order_table_name, account_id, jersey["workspace_id"], number, jersey["user_id"], order_item["id"],
        ))
    return items


def build_status_transaction(
    order_table_name: str,
    product_table_name: str,
    order_id: str,
    account_id: str,
    old: str,
    new: str,
    event: Dict[str, Any],
    restock: Dict[str, int],
    releases: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Status change first (index 0), then the stock restores, then the jersey claim releases."""
    items = [{"Update": build_status_update(order_table_name, order_id, account_id, old, new, event)}]
    items += [build_stock_restore(product_table_name, pid, account_id, q) for pid, q in restock.items()]
    items += list(releases or [])
    return items


ORDER_COUNTER_PREFIX = "order-counter#"


def format_order_number(seq: int) -> str:
    """1 -> "001", 42 -> "042", 1000 -> "1000"."""
    return f"{seq:03d}"


class OrderRepo:
    def __init__(self):
        self.table = order_table()
        self._product_table = product_table()
        self._account_gsi = os.getenv("ORDER_ACCOUNT_GSI", "account_id_index")
        self._sleep = time.sleep  # injectable: the tests do not wait

    def _now_iso(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def new_order_number(self, account_id: str) -> str:
        """Sequential shop order code per club: "001", "002", ... (Daniel, 2026-11-25: a record of every shop order).

        One counter item per account in the Order table (`id = order-counter#<account>`), incremented atomically with
        `ADD seq :one`, so two orders at the same time never get the same number. The item has no `account_id`
        attribute: it never shows in the account GSI (order lists) nor passes the tenant check of `get_by_id`.
        A number whose order fails later is not reused (a gap, never a duplicate)."""
        resp = self.table.update_item(
            Key={"id": f"{ORDER_COUNTER_PREFIX}{account_id}"},
            UpdateExpression="ADD seq :one SET counter_for = :acc",
            ExpressionAttributeValues={":one": 1, ":acc": account_id},
            ReturnValues="UPDATED_NEW",
        )
        return format_order_number(int(resp["Attributes"]["seq"]))

    def _transact(self, items: List[Dict[str, Any]]) -> None:
        self.table.meta.client.transact_write_items(TransactItems=items)

    def _is_cancel(self, exc: Exception) -> bool:
        return getattr(exc, "response", {}).get("Error", {}).get("Code") == "TransactionCanceledException"

    def create_with_stock(
        self, order_item: Dict[str, Any], account_id: str, quantities: Dict[str, int],
        jersey: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Write the order, decrement stock and claim its jersey numbers in ONE transaction.
        Raises JerseyConflictError (a number held by someone else), StockConflictError (a stock condition failed)
        or BusyError (only TransactionConflict, still after TRANSIENT_RETRIES resends of the same transaction)."""
        tx = build_create_transaction(
            self.table.name, self._product_table.name, order_item, account_id, quantities, jersey
        )
        if len(tx) > MAX_TRANSACTION_ITEMS:
            raise ValueError(f"an order writes at most {MAX_TRANSACTION_ITEMS} items in one transaction")
        first_claim = 1 + len(quantities)
        claimed = sorted(set((jersey or {}).get("numbers") or []))
        for attempt in range(TRANSIENT_RETRIES + 1):
            try:
                self._transact(tx)
                return order_item
            except Exception as e:
                if not self._is_cancel(e):
                    raise
                codes = _cancellation_codes(e)
                if is_transient(codes):
                    if attempt < TRANSIENT_RETRIES:
                        self._sleep(_jitter())
                        continue
                    raise BusyError(str(e)) from e
                lost = [claimed[i - first_claim] for i, code in enumerate(codes)
                        if i >= first_claim and code == "ConditionalCheckFailed"]
                if lost:
                    raise JerseyConflictError(lost) from e
                raise StockConflictError(str(e)) from e
        return order_item  # not reached

    def transition_status(
        self,
        order_id: str,
        account_id: str,
        old: str,
        new: str,
        event: Dict[str, Any],
        restock: Optional[Dict[str, int]] = None,
        release: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Move old -> new only if the order is still in `old`; restores stock and releases the order's jersey
        numbers (`release` = {workspace_id, numbers}) in the same transaction. Raises StatusConflictError.

        A release is built from the claims as read; if another order of the same owner changes one of them between
        the read and the write, the transaction is cancelled on that claim's condition and is re-read and retried
        (the status condition failing is a real conflict and is never retried). A cancel caused only by
        TransactionConflict (another transaction in flight on a claim or product) is retried the same way, after a
        short pause, and answers BusyError if it never goes through."""
        numbers = sorted(set((release or {}).get("numbers") or []))
        for attempt in range(RELEASE_ATTEMPTS):
            releases = self._releases(account_id, release.get("workspace_id"), numbers, order_id) if numbers else []
            try:
                self._apply_transition(order_id, account_id, old, new, event, restock, releases)
                return
            except StatusConflictError as e:
                codes = _cancellation_codes(e.__cause__)
                transient = is_transient(codes)
                release_lost = bool(codes) and codes[0] != "ConditionalCheckFailed" and any(
                    c == "ConditionalCheckFailed" for c in codes[1 + len(restock or {}):])
                if not (transient or release_lost):
                    raise
                if attempt == RELEASE_ATTEMPTS - 1:
                    if transient:
                        raise BusyError(str(e)) from e
                    raise
                if transient:
                    self._sleep(_jitter())

    def jersey_claims(self, account_id: str, workspace_id: str, numbers: List[int]) -> Dict[int, Dict[str, Any]]:
        """The stored claims of these numbers in the workspace, by number (a free number is absent)."""
        return JerseyClaimRepo(self.table).get_many(account_id, workspace_id, numbers)

    def _releases(self, account_id: str, workspace_id: Optional[str], numbers: List[int],
                  order_id: str) -> List[Dict[str, Any]]:
        if not workspace_id:
            return []
        claims = self.jersey_claims(account_id, workspace_id, numbers)
        ops = [build_release(self.table.name, claims.get(n), order_id) for n in numbers]
        return [op for op in ops if op]

    def _apply_transition(self, order_id, account_id, old, new, event, restock, releases) -> None:
        try:
            if restock or releases:
                self._transact(build_status_transaction(
                    self.table.name, self._product_table.name, order_id, account_id, old, new, event,
                    restock or {}, releases,
                ))
            else:
                upd = build_status_update(self.table.name, order_id, account_id, old, new, event)
                self.table.update_item(
                    Key=upd["Key"],
                    UpdateExpression=upd["UpdateExpression"],
                    ConditionExpression=upd["ConditionExpression"],
                    ExpressionAttributeNames=upd["ExpressionAttributeNames"],
                    ExpressionAttributeValues=upd["ExpressionAttributeValues"],
                )
        except Exception as e:
            code = getattr(e, "response", {}).get("Error", {}).get("Code")
            if code == "ConditionalCheckFailedException" or self._is_cancel(e):
                raise StatusConflictError(str(e)) from e
            raise

    def existing_product_ids(self, account_id: str, product_ids: List[str]) -> set:
        """Products that still exist in the account (restock skips deleted ones)."""
        found = set()
        for pid in product_ids:
            item = self._product_table.get_item(Key={"pk": f"PRODUCT#{pid}", "sk": "PRODUCT"}).get("Item")
            if item and item.get("account_id") == account_id:
                found.add(pid)
        return found

    def list_all(
        self,
        account_id: str,
        workspace_id: Optional[str] = None,
        customer_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Orders of the account, optionally narrowed by workspace and/or customer.
        Queries the account GSI; falls back to a scan (with a warning) if the query raises."""
        flt = None
        if workspace_id:
            flt = Attr("workspace_id").eq(workspace_id)
        if customer_id:
            c = Attr("customer.id").eq(customer_id)
            flt = c if flt is None else flt & c
        try:
            return self._paginate(
                self.table.query,
                IndexName=self._account_gsi,
                KeyConditionExpression=Key("account_id").eq(account_id),
                **({"FilterExpression": flt} if flt is not None else {}),
            )
        except Exception:
            logger.warning("Order account GSI query failed; falling back to scan", exc_info=True)
            account_filter = Attr("account_id").eq(account_id)
            return self._paginate(
                self.table.scan,
                FilterExpression=account_filter if flt is None else account_filter & flt,
            )

    @staticmethod
    def _paginate(fn, **kwargs) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        while True:
            resp = fn(**kwargs)
            items.extend(resp.get("Items", []))
            last = resp.get("LastEvaluatedKey")
            if not last:
                return items
            kwargs["ExclusiveStartKey"] = last

    def get_by_id(self, order_id: str, account_id: str) -> Optional[Dict[str, Any]]:
        """Get order by ID, validating it belongs to the account"""
        response = self.table.get_item(Key={"id": order_id})
        item = response.get("Item")

        if item and item.get("account_id") != account_id:
            return None

        return item

    def set_delivery(self, order_id: str, account_id: str, delivery: Dict[str, Any]) -> None:
        """Targeted update of the delivery attribute (never a whole-item put)."""
        self.table.update_item(
            Key={"id": order_id},
            UpdateExpression="SET delivery = :d",
            ConditionExpression=Attr("account_id").eq(account_id),
            ExpressionAttributeValues={":d": delivery},
        )

    def set_payment_request_id(self, order_id: str, account_id: str, payment_request_id: str) -> None:
        """Link a payment request to an existing order."""
        self.table.update_item(
            Key={"id": order_id},
            UpdateExpression="SET payment_request_id = :prid",
            ConditionExpression=Attr("account_id").eq(account_id),
            ExpressionAttributeValues={":prid": payment_request_id},
        )

    def set_check(
        self,
        order_id: str,
        account_id: str,
        field: str,
        value: Optional[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """Set an admin check field (provider_check / delivery_check) atomically."""
        if field not in ("provider_check", "delivery_check"):
            raise ValueError(f"Unsupported check field: {field}")
        current = self.get_by_id(order_id, account_id)
        if not current:
            return None
        self.table.update_item(
            Key={"id": order_id},
            UpdateExpression=f"SET {field} = :val",
            ConditionExpression=Attr("account_id").eq(account_id),
            ExpressionAttributeValues={":val": value},
        )
        current[field] = value
        return current

    def append_event(
        self,
        order_id: str,
        account_id: str,
        event: Dict[str, Any],
    ) -> None:
        """Atomically append an event to order.history using DDB list_append."""
        self.table.update_item(
            Key={"id": order_id},
            UpdateExpression="SET history = list_append(if_not_exists(history, :empty), :evt)",
            ConditionExpression=Attr("account_id").eq(account_id),
            ExpressionAttributeValues={":empty": [], ":evt": [event]},
        )

"""Storage of the order requests to partners. Stock moves in the same transaction as the order (Product table)."""

from typing import Any, Optional

from boto3.dynamodb.conditions import Key

from .ddb_session import partner_order_table, product_table
from .ddb_transactions import TransactionConflict, query_all, transact_write
from .order_repo_ddb import build_stock_decrement, build_stock_restore


class PartnerOrderConflict(Exception):
    """The order or a product changed while writing (stock taken, status moved): nothing was written."""


def _sold_bump(table_name: str, product_id: str, owner: str, qty: int) -> dict:
    """A product without stock control: only count it as sold (still must exist, belong and be published)."""
    return {
        "Update": {
            "TableName": table_name,
            "Key": {"pk": f"PRODUCT#{product_id}", "sk": "PRODUCT"},
            "UpdateExpression": "ADD total_sold :q",
            "ConditionExpression": "attribute_exists(pk) AND account_id = :acc AND (attribute_not_exists(publish) OR publish = :pub)",
            "ExpressionAttributeValues": {":q": int(qty), ":acc": owner, ":pub": "published"},
        }
    }


def _sold_unbump(table_name: str, product_id: str, owner: str, qty: int) -> dict:
    return {
        "Update": {
            "TableName": table_name,
            "Key": {"pk": f"PRODUCT#{product_id}", "sk": "PRODUCT"},
            "UpdateExpression": "ADD total_sold :negq",
            "ConditionExpression": "attribute_exists(pk) AND account_id = :acc",
            "ExpressionAttributeValues": {":negq": -int(qty), ":acc": owner},
        }
    }


class PartnerOrderRepo:
    def __init__(self):
        self._table = partner_order_table()
        self._products = product_table()

    def _write(self, items: list[dict]) -> None:
        try:
            transact_write(items)
        except TransactionConflict as exc:
            raise PartnerOrderConflict() from exc

    def create(self, order: dict, owner: str) -> dict:
        """Put the order and take the stock of each line (or count it as sold), all or nothing."""
        ops = [{"Put": {"TableName": self._table.name, "Item": order, "ConditionExpression": "attribute_not_exists(id)"}}]
        for item in order["items"]:
            build = _sold_bump if item.get("unlimited") else build_stock_decrement
            ops.append(build(self._products.name, item["product_id"], owner, item["quantity"]))
        self._write(ops)
        return order

    def get(self, order_id: str) -> Optional[dict]:
        return self._table.get_item(Key={"id": order_id}).get("Item")

    def transition(self, order: dict, new_status: str, event: dict, owner: str, restock_items: list[dict]) -> None:
        """Move the status if it is still the one read; give back the stock of `restock_items` (a cancel) in the
        same transaction."""
        ops = [{
            "Update": {
                "TableName": self._table.name,
                "Key": {"id": order["id"]},
                "UpdateExpression": "SET #s = :new, updated_at = :at, history = list_append(if_not_exists(history, :empty), :ev)",
                "ConditionExpression": "#s = :old",
                "ExpressionAttributeNames": {"#s": "status"},
                "ExpressionAttributeValues": {":new": new_status, ":old": order["status"], ":at": event["at"],
                                              ":ev": [event], ":empty": []},
            }
        }]
        for item in restock_items:
            build = _sold_unbump if item.get("unlimited") else build_stock_restore
            ops.append(build(self._products.name, item["product_id"], owner, int(item["quantity"])))
        self._write(ops)

    def list_by_partner(self, partner_id: str) -> list[dict]:
        return query_all(self._table, IndexName="partner_index", KeyConditionExpression=Key("partner_id").eq(partner_id),
                         ScanIndexForward=False)

    def list_by_user(self, user_id: str) -> list[dict]:
        return query_all(self._table, IndexName="user_index", KeyConditionExpression=Key("user_id").eq(user_id),
                         ScanIndexForward=False)

    def list_by_account(self, account_id: str) -> list[dict]:
        return query_all(self._table, IndexName="account_id_index", KeyConditionExpression=Key("account_id").eq(account_id))


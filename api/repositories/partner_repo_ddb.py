"""Storage of partners ("aliados"): the company, its links to clubs and its users. DynamoDB only, no rules."""

from typing import Any, Optional

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from .ddb_session import partner_link_table, partner_table, partner_user_table
from .ddb_transactions import query_all


class PartnerConflict(Exception):
    """A conditional write lost: the row exists already (or not any more) in a state the write did not expect."""


def _put_new(table, item: dict) -> None:
    try:
        table.put_item(Item=item, ConditionExpression="attribute_not_exists(id)")
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise PartnerConflict() from exc
        raise


def _update(table, item_id: str, fields: dict[str, Any]) -> dict:
    """SET the given fields on an existing row (the row must exist)."""
    names = {f"#f{i}": k for i, k in enumerate(fields)}
    values = {f":v{i}": v for i, v in enumerate(fields.values())}
    expr = "SET " + ", ".join(f"#f{i} = :v{i}" for i in range(len(fields)))
    try:
        resp = table.update_item(
            Key={"id": item_id},
            UpdateExpression=expr,
            ConditionExpression="attribute_exists(id)",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise PartnerConflict() from exc
        raise
    return resp["Attributes"]


class PartnerRepo:
    def __init__(self):
        self._table = partner_table()

    def create(self, item: dict) -> dict:
        _put_new(self._table, item)
        return item

    def get(self, partner_id: str) -> Optional[dict]:
        return self._table.get_item(Key={"id": partner_id}).get("Item")

    def update(self, partner_id: str, fields: dict[str, Any]) -> dict:
        return _update(self._table, partner_id, fields)


class PartnerLinkRepo:
    def __init__(self):
        self._table = partner_link_table()

    def create(self, item: dict) -> dict:
        _put_new(self._table, item)
        return item

    def get(self, link_id: str) -> Optional[dict]:
        return self._table.get_item(Key={"id": link_id}).get("Item")

    def update(self, link_id: str, fields: dict[str, Any]) -> dict:
        return _update(self._table, link_id, fields)

    def set_club_price(self, link_id: str, product_id: str, value: dict) -> None:
        """The club's price for one product. Each product is its own key of the map, so two admins approving
        different products at once never overwrite each other."""
        key, condition = {"id": link_id}, "attribute_exists(id)"
        try:
            self._table.update_item(Key=key, ConditionExpression=condition,
                                    UpdateExpression="SET club_prices = if_not_exists(club_prices, :empty)",
                                    ExpressionAttributeValues={":empty": {}})
            self._table.update_item(Key=key, ConditionExpression=condition, UpdateExpression="SET club_prices.#p = :v",
                                    ExpressionAttributeNames={"#p": product_id}, ExpressionAttributeValues={":v": value})
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise PartnerConflict() from exc
            raise

    def list_by_account(self, account_id: str) -> list[dict]:
        return query_all(self._table, IndexName="account_id_index", KeyConditionExpression=Key("account_id").eq(account_id))

    def list_by_partner(self, partner_id: str) -> list[dict]:
        return query_all(self._table, IndexName="partner_index", KeyConditionExpression=Key("partner_id").eq(partner_id))


class PartnerUserRepo:
    def __init__(self):
        self._table = partner_user_table()

    def create(self, item: dict) -> dict:
        _put_new(self._table, item)
        return item

    def get(self, user_id: str) -> Optional[dict]:
        return self._table.get_item(Key={"id": user_id}).get("Item")

    def list_by_partner(self, partner_id: str) -> list[dict]:
        return query_all(self._table, IndexName="partner_index", KeyConditionExpression=Key("partner_id").eq(partner_id))

import os
from functools import reduce
from typing import Any

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from .bank_account_repo_ddb import ConditionFailed
from .ddb_session import bank_adjustment_table
from .ddb_transactions import query_all, tx_put


class AdjustmentExists(Exception):
    """An adjustment with that id already exists (idempotent retries)."""


class BankAdjustmentRepo:
    """Money that enters/leaves a bank account without being the payment of an expense.

    Adjustments created by payment requests have a deterministic id
    (`adj_pr_<paymentRequestId>_<submissionId>`), so a retry can never duplicate them.
    """

    def __init__(self):
        self._table = bank_adjustment_table()
        self._bank_gsi = os.getenv("BANK_ADJUSTMENT_BANK_GSI", "bank_account_id_index")
        self._account_gsi = os.getenv("BANK_ADJUSTMENT_ACCOUNT_GSI", "account_id_index")
        self.page_limit: int | None = None  # tests force small pages to exercise pagination

    @property
    def table(self):
        return self._table

    def get(self, adjustment_id: str, account_id: str) -> dict[str, Any] | None:
        item = self._table.get_item(Key={"id": adjustment_id}).get("Item")
        return item if item and item.get("account_id") == account_id else None

    def list_by_bank_account(self, bank_account_id: str, account_id: str) -> list[dict[str, Any]]:
        items = query_all(
            self._table,
            IndexName=self._bank_gsi,
            KeyConditionExpression=Key("bank_account_id").eq(bank_account_id),
        )
        return [i for i in items if i.get("account_id") == account_id]

    def list_by_id_prefix(self, account_id: str, id_prefix: str, *, date_from: str | None = None,
                          date_to: str | None = None, include_voided: bool = True) -> list[dict[str, Any]]:
        """Movements of the club whose id starts with `id_prefix` (account GSI, sort key `id`, fully paginated).

        The key condition bounds the read to those rows (the incomes, `inc_`): the charge-payment and manual
        adjustments of the club are never read. Date range and voided rows are filtered by DynamoDB.
        """
        filters = []
        if date_from:
            filters.append(Attr("date").gte(date_from))
        if date_to:
            filters.append(Attr("date").lte(date_to))
        if not include_voided:
            filters.append(Attr("voided_at").not_exists())
        kwargs: dict[str, Any] = {
            "IndexName": self._account_gsi,
            "KeyConditionExpression": Key("account_id").eq(account_id) & Key("id").begins_with(id_prefix),
        }
        if filters:
            kwargs["FilterExpression"] = reduce(lambda a, b: a & b, filters)
        if self.page_limit:
            kwargs["Limit"] = self.page_limit
        return query_all(self._table, **kwargs)

    def update_income(self, adjustment_id: str, account_id: str, sets: dict[str, Any], *,
                      expected_updated_at: str | None = None, check_version: bool = True) -> None:
        """SET `sets` on an income of this club that is not voided and, with `check_version`, unchanged since it was
        read (`updated_at` still `expected_updated_at`, or never set when that is None). ConditionFailed otherwise:
        another club, not an income, voided, edited meanwhile or gone."""
        names = {f"#k{i}": k for i, k in enumerate(sets)}
        values = {f":v{i}": v for i, v in enumerate(sets.values())}
        expr = "SET " + ", ".join(f"#k{i} = :v{i}" for i in range(len(sets)))
        condition = "account_id = :acc AND #src = :income AND attribute_not_exists(voided_at)"
        if check_version and expected_updated_at:
            condition += " AND updated_at = :prev"
            values[":prev"] = expected_updated_at
        elif check_version:
            condition += " AND attribute_not_exists(updated_at)"
        try:
            self._table.update_item(
                Key={"id": adjustment_id},
                UpdateExpression=expr,
                ConditionExpression=condition,
                ExpressionAttributeNames={**names, "#src": "source"},
                ExpressionAttributeValues={**values, ":acc": account_id, ":income": "income"},
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ConditionFailed() from exc
            raise

    def create(self, item: dict[str, Any]) -> dict[str, Any]:
        try:
            self._table.put_item(Item=item, ConditionExpression="attribute_not_exists(id)")
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise AdjustmentExists(item["id"]) from exc
            raise
        return item

    def tx_create(self, item: dict[str, Any]) -> dict[str, Any]:
        """The same insert as a transaction item (use together with the payment-request update)."""
        return tx_put(self._table, item, condition="attribute_not_exists(id)")


def payment_request_adjustment_id(payment_request_id: str, submission_id: str) -> str:
    return f"adj_pr_{payment_request_id}_{submission_id}"

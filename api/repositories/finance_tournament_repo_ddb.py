from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from .bank_account_repo_ddb import ConditionFailed
from .ddb_session import finance_tournament_table
from .ddb_transactions import query_all

ACCOUNT_GSI = "account_id_index"


def _conditional(call, **kwargs) -> None:
    try:
        call(**kwargs)
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise ConditionFailed() from exc
        raise


class FinanceTournamentRepo:
    """Tournaments the club budgets in Finanzas (table FinanceTournament, partition key `id`).

    Not the "Torneos del Club" of the sports module: this is the club's own financial record of a tournament
    (price per player, expected players, cost lines). Writes are guarded by the tenant and by `revision`."""

    def __init__(self):
        self._table = finance_tournament_table()
        self.page_limit: int | None = None  # tests force small pages to exercise pagination

    def get(self, tournament_id: str, account_id: str, *, consistent: bool = False) -> dict[str, Any] | None:
        """The tournament, or None when it does not exist or belongs to another account (tenant check)."""
        kwargs: dict[str, Any] = {"Key": {"id": tournament_id}}
        if consistent:
            kwargs["ConsistentRead"] = True
        item = self._table.get_item(**kwargs).get("Item")
        if item and item.get("account_id") != account_id:
            return None
        return item

    def list_by_account(self, account_id: str) -> list[dict[str, Any]]:
        """Every tournament of the club (account GSI, following pagination)."""
        kwargs: dict[str, Any] = {
            "IndexName": ACCOUNT_GSI,
            "KeyConditionExpression": Key("account_id").eq(account_id),
        }
        if self.page_limit:
            kwargs["Limit"] = self.page_limit
        return query_all(self._table, **kwargs)

    def create(self, item: dict[str, Any]) -> None:
        self._table.put_item(Item=item, ConditionExpression="attribute_not_exists(id)")

    def replace(self, item: dict[str, Any], *, expected_revision: int) -> None:
        """Overwrite the tournament if it is still of the same account at the revision the caller read
        (ConditionFailed otherwise: deleted, or another admin saved meanwhile)."""
        _conditional(
            self._table.put_item,
            Item=item,
            ConditionExpression="account_id = :a AND revision = :r",
            ExpressionAttributeValues={":a": item["account_id"], ":r": expected_revision},
        )

    def delete(self, tournament_id: str, account_id: str, *, expected_revision: int) -> None:
        _conditional(
            self._table.delete_item,
            Key={"id": tournament_id},
            ConditionExpression="account_id = :a AND revision = :r",
            ExpressionAttributeValues={":a": account_id, ":r": expected_revision},
        )

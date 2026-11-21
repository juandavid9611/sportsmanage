from typing import Any

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from .bank_account_repo_ddb import ConditionFailed
from .ddb_session import club_tournament_table


def _query_all(table, **kwargs) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    start_key = None
    while True:
        if start_key:
            kwargs["ExclusiveStartKey"] = start_key
        resp = table.query(**kwargs)
        items.extend(resp.get("Items", []))
        start_key = resp.get("LastEvaluatedKey")
        if not start_key:
            break
    return items


class ClubTournamentRepo:
    """DynamoDB-backed repository for the ClubTournament table."""

    def __init__(self):
        self._table = club_tournament_table()
        self._account_gsi = "account_id_index"

    def get(self, tournament_id: str, account_id: str) -> dict[str, Any] | None:
        resp = self._table.get_item(Key={"id": tournament_id})
        item = resp.get("Item")
        if item and item.get("account_id") != account_id:
            return None
        return item

    def list_by_account(self, account_id: str) -> list[dict[str, Any]]:
        """Every tournament of the club, all categories (account GSI, fully paginated)."""
        return _query_all(self._table, IndexName=self._account_gsi, KeyConditionExpression=Key("account_id").eq(account_id))

    def list_by_workspace(self, workspace_id: str, account_id: str) -> list[dict[str, Any]]:
        return _query_all(
            self._table,
            IndexName=self._account_gsi,
            KeyConditionExpression=Key("account_id").eq(account_id),
            FilterExpression=Attr("workspace_id").eq(workspace_id),
        )

    def put(self, item: dict[str, Any]) -> None:
        if "account_id" not in item:
            raise ValueError("account_id is required")
        self._table.put_item(Item=item)

    def update(self, tournament_id: str, account_id: str, updates: dict[str, Any]) -> None:
        if not updates:
            return
        self._table.update_item(
            Key={"id": tournament_id},
            UpdateExpression="SET " + ", ".join(f"#{k} = :{k}" for k in updates),
            ExpressionAttributeNames={f"#{k}": k for k in updates},
            ExpressionAttributeValues={f":{k}": v for k, v in updates.items()},
            ConditionExpression=Attr("account_id").eq(account_id),
        )

    def set_budget(
        self, tournament_id: str, account_id: str, budget: dict[str, Any], *, expected_revision: int
    ) -> None:
        """SET only the `budget` attribute (the rest of the tournament is untouched), guarded by the tenant and by
        the revision the caller read (0 = there was no budget). ConditionFailed when either does not hold."""
        if expected_revision:
            revision_guard, values = "#budget.#revision = :rev", {":rev": expected_revision}
        else:
            revision_guard, values = "(attribute_not_exists(#budget) OR attribute_not_exists(#budget.#revision))", {}
        try:
            self._table.update_item(
                Key={"id": tournament_id},
                UpdateExpression="SET #budget = :budget",
                ConditionExpression=f"attribute_exists(id) AND account_id = :tenant AND {revision_guard}",
                ExpressionAttributeNames={"#budget": "budget", "#revision": "revision"},
                ExpressionAttributeValues={":budget": budget, ":tenant": account_id, **values},
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ConditionFailed() from exc
            raise

    def delete(self, tournament_id: str, account_id: str) -> None:
        self._table.delete_item(
            Key={"id": tournament_id},
            ConditionExpression=Attr("account_id").eq(account_id),
        )

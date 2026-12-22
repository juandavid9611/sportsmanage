import os
from .ddb_session import user_table, dynamodb
from .ddb_batch import batch_get_items
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import ClientError
from typing import Iterable, Any

def _scan_all(table, **kwargs) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    start_key = None
    while True:
        if start_key:
            kwargs["ExclusiveStartKey"] = start_key
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        start_key = resp.get("LastEvaluatedKey")
        if not start_key:
            break
    return items

def stored_name(item: dict[str, Any] | None) -> str:
    """Display name of a raw user row. The table stores it as `user_name` (UserService maps it to `name` only
    on its responses); `name` is accepted too for rows or fakes already in the API shape."""
    if not item:
        return ""
    return (item.get("user_name") or item.get("name") or "").strip()


class UserRepo:
    """DynamoDB-backed repository for user table. No business rules here."""
    def __init__(self):
        self._table = user_table()
        self._group_gsi = os.getenv("USER_GROUP_GSI", "group_index")

    def get(self, user_id: str, account_id: str) -> dict[str, Any] | None:
        """Get user by ID
        
        Note: account_id parameter is kept for API compatibility but not used.
        Access control is enforced at the service/API layer via memberships.
        """
        resp = self._table.get_item(Key={"id": user_id})
        return resp.get("Item")

    def batch_get(self, user_ids: Iterable[str]) -> list[dict[str, Any]]:
        """Fetch many users by id (BatchGetItem, chunks of 100, unprocessed-key retry).

        Like get(), no account check here: callers must derive ids from account memberships.
        Missing ids are simply absent from the result; order is not guaranteed.
        """
        keys = [{"id": uid} for uid in dict.fromkeys(user_ids)]
        return batch_get_items(
            lambda req: dynamodb.batch_get_item(RequestItems=req),
            self._table.name,
            keys,
        )

    def list_all(self, account_id: str) -> Iterable[dict[str, Any]]:
        """List all users
        
        Note: account_id parameter is kept for API compatibility but not used.
        Returns all users. Account filtering should be done via memberships at service layer.
        """
        return _scan_all(self._table)

    def list_by_group(self, group: str, account_id: str) -> Iterable[dict[str, Any]]:
        """List users by group
        
        Note: account_id parameter is kept for API compatibility but not used.
        Returns all users in the group. Account filtering should be done via memberships at service layer.
        """
        return _scan_all(
            self._table,
            FilterExpression=Attr("user_group").eq(group)
        )

    def put(self, item: dict[str, Any]) -> None:
        self._table.put_item(Item=item)

    def update(self, user_id: str, account_id: str, updates: dict[str, Any]) -> None:
        """Update user
        
        Note: account_id parameter is kept for API compatibility but not used.
        Access control is enforced at the service/API layer via memberships.
        """
        update_expr_parts = []
        expr_attr_values = {}
        expr_attr_names = {}
        for field, value in updates.items():
            placeholder = f":{field}"
            name_placeholder = f"#{field}"
            update_expr_parts.append(f"{name_placeholder} = {placeholder}")
            expr_attr_values[placeholder] = value
            expr_attr_names[name_placeholder] = field
        if not update_expr_parts:
            return  # Nothing to update
        update_expression = "SET " + ", ".join(update_expr_parts)
        self._table.update_item(
            Key={"id": user_id},
            UpdateExpression=update_expression,
            ExpressionAttributeValues=expr_attr_values,
            ExpressionAttributeNames=expr_attr_names,
            ReturnValues="ALL_NEW",
        )

    def set_if_absent(self, user_id: str, field: str, value: Any, extra: dict[str, Any] | None = None) -> bool:
        """SET `field` (and `extra`) only while `field` does not exist on an existing user. False when it already
        exists (another request set it first) or the user is gone; other fields are never touched."""
        values = {field: value, **(extra or {})}
        names = {f"#f{i}": k for i, k in enumerate(values)}
        try:
            self._table.update_item(
                Key={"id": user_id},
                UpdateExpression="SET " + ", ".join(f"{n} = :v{i}" for i, n in enumerate(names)),
                ExpressionAttributeNames={**names, "#id": "id"},
                ExpressionAttributeValues={f":v{i}": v for i, v in enumerate(values.values())},
                ConditionExpression="attribute_exists(#id) AND attribute_not_exists(#f0)",
            )
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise
        return True

    def delete(self, user_id: str, account_id: str) -> None:
        """Delete user

        Note: account_id parameter is kept for API compatibility but not used.
        Access control is enforced at the service/API layer via memberships.
        """
        self._table.delete_item(Key={"id": user_id})

    def create(self, item: dict[str, Any]) -> None:
        """Create a new user record."""
        self._table.put_item(Item=item)

    def get_by_email(self, email: str) -> dict[str, Any] | None:
        """Lookup user by email via scan-and-filter.

        TODO: Replace with a proper email GSI for production scale — full-table
        scans are acceptable at current user count but will degrade as the table grows.
        """
        items = _scan_all(
            self._table,
            FilterExpression=Attr("email").eq(email),
        )
        return items[0] if items else None

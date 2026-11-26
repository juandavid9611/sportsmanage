import logging
import os
from botocore.exceptions import ClientError
from core.charge_subject import subject_key
from . import ddb_session
from .ddb_session import payment_request_table
from .ddb_transactions import is_missing_index, query_all, tx_update
from boto3.dynamodb.conditions import Key, Attr
from typing import Iterable, Any

logger = logging.getLogger(__name__)
_user_index_warned = False  # the missing-user_index WARNING is logged once per process, not per request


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

class PaymentRequestsRepo:
    """DynamoDB-backed repository for payment requests table. No business rules here."""
    def __init__(self, subject_reads=None):
        self._subject_reads = subject_reads
        self._table = payment_request_table()
        self._user_gsi = os.getenv("PAYMENT_REQUEST_USER_GSI", "user_index")
        self._status_gsi = os.getenv("PAYMENT_REQUEST_STATUS_GSI", "status_index")
        self._account_gsi = os.getenv("PAYMENT_REQUEST_ACCOUNT_GSI", "account_id_index")
        self._subject_gsi = os.getenv("PAYMENT_REQUEST_SUBJECT_GSI", "subject_index")

    def get(self, payment_request_id: str, account_id: str, *, consistent: bool = False) -> dict[str, Any] | None:
        """Get payment request by ID, validating it belongs to the account.

        `consistent=True` is a strongly consistent read (for re-reads after a TransactionConflict)."""
        kwargs = {"ConsistentRead": True} if consistent else {}
        resp = self._table.get_item(Key={"id": payment_request_id}, **kwargs)
        item = resp.get("Item")
        
        # Validate account ownership
        if item and item.get("account_id") != account_id:
            return None
            
        return item

    def get_statuses(self, payment_request_ids: Iterable[str], account_id: str) -> dict[str, str]:
        """{id: status} for the given ids of this account, in BatchGetItem pages of 100 (ids of other accounts
        or missing ones are left out). Used to show each shop order's payment state."""
        ids = list(dict.fromkeys(i for i in payment_request_ids if i))
        client = ddb_session.dynamodb.meta.client  # resource client: plain Python values in and out
        name = self._table.name
        out: dict[str, str] = {}
        for start in range(0, len(ids), 100):
            request = {name: {
                "Keys": [{"id": i} for i in ids[start:start + 100]],
                "ProjectionExpression": "#id, payment_status, account_id",
                "ExpressionAttributeNames": {"#id": "id"},
            }}
            for _ in range(5):  # retry unprocessed keys (throttling) a few times
                resp = client.batch_get_item(RequestItems=request)
                for item in resp.get("Responses", {}).get(name, []):
                    status = item.get("payment_status")  # stored name; the service exposes it as `status`
                    if item.get("account_id") == account_id and status:
                        out[item["id"]] = getattr(status, "value", status)
                request = resp.get("UnprocessedKeys") or {}
                if not request:
                    break
        return out

    def list_all(self, account_id: str) -> Iterable[dict[str, Any]]:
        """List all payment requests for the specified account"""
        try:
            # A query returns at most 1 MB per page: follow LastEvaluatedKey or large
            # accounts are silently truncated.
            items: list[dict[str, Any]] = []
            kwargs: dict[str, Any] = {
                "IndexName": self._account_gsi,
                "KeyConditionExpression": Key("account_id").eq(account_id),
            }
            while True:
                resp = self._table.query(**kwargs)
                items.extend(resp.get("Items", []))
                last = resp.get("LastEvaluatedKey")
                if not last:
                    return items
                kwargs["ExclusiveStartKey"] = last
        except Exception:
            # Fallback to scan with filter
            return _scan_all(
                self._table,
                FilterExpression=Attr("account_id").eq(account_id)
            )

    def list_by_user(self, account_id: str, user_id: str) -> list[dict[str, Any]]:
        """One person's charges in this account, from `user_index` (paginated, tenant filtered server-side and
        re-checked on every row). When the index is missing it falls back to the account rows filtered by user."""
        try:
            items = query_all(
                self._table,
                IndexName=self._user_gsi,
                KeyConditionExpression=Key("user_id").eq(user_id),
                FilterExpression=Attr("account_id").eq(account_id),
            )
        except ClientError as exc:
            if not is_missing_index(exc):
                raise
            global _user_index_warned
            if not _user_index_warned:
                _user_index_warned = True
                logger.warning("%s not available, falling back to %s", self._user_gsi, self._account_gsi)
            # Only this account's rows, from the account index (paginated). Never `list_all`: its broad except falls
            # back to a scan of every club's charges.
            items = query_all(self._table, IndexName=self._account_gsi,
                              KeyConditionExpression=Key("account_id").eq(account_id))
        return [i for i in items if i.get("account_id") == account_id and i.get("user_id") == user_id]

    def list_by_tournament(self, account_id: str, tournament_id: str) -> list[dict[str, Any]]:
        """Charges linked to a finance tournament, from the sparse `subject_index` (finance_tournament#<id>: only
        that tournament's rows, tenant checked on every row). When the index is missing it falls back to the account
        GSI filtered by `tournament_id`: the same rows in the same order (both indexes sort by id). With the shared
        ChargeSubjectReads any failure of the subject read falls back (and alerts); without it only a missing index
        does. The superseded `tournament_id_index` is no longer read (dropped in R5)."""
        subject = lambda: self.list_by_subject(account_id, "finance_tournament", tournament_id)  # noqa: E731
        fallback = lambda: self._list_by_tournament_via_account(account_id, tournament_id)  # noqa: E731
        if self._subject_reads is not None:
            return self._subject_reads.read("finance_tournament", account_id, subject, fallback)
        try:
            return subject()
        except ClientError as exc:
            if not is_missing_index(exc):
                raise
            logger.warning("%s not available, falling back to %s", self._subject_gsi, self._account_gsi)
            return fallback()

    def _list_by_tournament_via_account(self, account_id: str, tournament_id: str) -> list[dict[str, Any]]:
        return query_all(
            self._table,
            IndexName=self._account_gsi,
            KeyConditionExpression=Key("account_id").eq(account_id),
            FilterExpression=Attr("tournament_id").eq(tournament_id),
        )

    def list_with_tournament(self, account_id: str, tournament_ids: Iterable[str] | None = None) -> list[dict[str, Any]]:
        """Payment requests of the account linked to a finance tournament, for the totals of the tournaments list.
        With `tournament_ids`: one `list_by_tournament` query per id (bounded by the club's tournaments, each reading
        only its own rows). Without: the account GSI with `attribute_exists(tournament_id)` (reads the whole history)."""
        if tournament_ids is not None:
            return [row for tid in dict.fromkeys(tournament_ids) for row in self.list_by_tournament(account_id, tid)]
        return query_all(
            self._table,
            IndexName=self._account_gsi,
            KeyConditionExpression=Key("account_id").eq(account_id),
            FilterExpression=Attr("tournament_id").exists(),
        )

    def list_by_subject(self, account_id: str, subject_type: str, subject_id: str) -> list[dict[str, Any]]:
        """Charges of one subject, from the sparse `subject_index` (tenant filtered server-side and re-checked).
        Raises ClientError while the index does not exist (list_by_tournament falls back on it)."""
        key = subject_key(subject_type, subject_id)
        if key is None:
            raise ValueError("a subject without id (manual) is not indexed")
        items = query_all(
            self._table,
            IndexName=self._subject_gsi,
            KeyConditionExpression=Key("subject_key").eq(key),
            FilterExpression=Attr("account_id").eq(account_id),
        )
        return [i for i in items if i.get("account_id") == account_id]

    def list_filtered(self, account_id: str, user_id: str | None = None, group: str | None = None) -> Iterable[dict[str, Any]]:
        """List payment requests with optional filters within the specified account"""
        filter_expr = Attr("account_id").eq(account_id)
        if user_id:
            filter_expr = filter_expr & Attr("user_id").eq(user_id)
        if group:
            filter_expr = filter_expr & Attr("user_group").eq(group)
        
        return _scan_all(
            self._table,
            FilterExpression=filter_expr
        )

    
    def list_by_status(self, status: str, account_id: str) -> Iterable[dict[str, Any]]:
        """List payment requests by status within the specified account"""
        status = getattr(status, "value", status)
        return [i for i in self.list_by_status_all_accounts(status) if i.get("account_id") == account_id]

    def list_by_status_all_accounts(self, status: str) -> list[dict[str, Any]]:
        """All payment requests in `status`, across accounts (status GSI, paginated)."""
        status = getattr(status, "value", status)
        try:
            items: list[dict[str, Any]] = []
            kwargs: dict[str, Any] = {
                "IndexName": self._status_gsi,
                "KeyConditionExpression": Key("payment_status").eq(status),
            }
            while True:
                resp = self._table.query(**kwargs)
                items.extend(resp.get("Items", []))
                last = resp.get("LastEvaluatedKey")
                if not last:
                    return items
                kwargs["ExclusiveStartKey"] = last
        except Exception:
            return _scan_all(self._table, FilterExpression=Attr("payment_status").eq(status))


    # ------------- Writes -------------
    def put(self, item: dict[str, Any]) -> None:
        """Put payment request item (account_id must be in item)"""
        if "account_id" not in item:
            raise ValueError("account_id is required")
        self._table.put_item(Item=item)

    def put_new(self, item: dict[str, Any]) -> bool:
        """Put only if no item has this id (`attribute_not_exists(id)`). False when it already exists."""
        if "account_id" not in item:
            raise ValueError("account_id is required")
        try:
            self._table.put_item(Item=item, ConditionExpression="attribute_not_exists(id)")
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise
        return True

    @staticmethod
    def _build_update(
        updates: dict[str, Any], remove: Iterable[str] = (), raw_sets: Iterable[str] = ()
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        names: dict[str, str] = {}
        values: dict[str, Any] = {}
        sets = list(raw_sets)
        for field, value in updates.items():
            value = getattr(value, "value", value)  # str-enums are stored as plain strings
            names[f"#{field}"] = field
            values[f":{field}"] = value
            sets.append(f"#{field} = :{field}")
        removes = []
        for field in remove:
            names[f"#{field}"] = field
            removes.append(f"#{field}")
        parts = []
        if sets:
            parts.append("SET " + ", ".join(sets))
        if removes:
            parts.append("REMOVE " + ", ".join(removes))
        return " ".join(parts), names, values

    def update(
        self,
        payment_request_id: str,
        account_id: str,
        updates: dict[str, Any],
        *,
        expected_status: str | None = None,
        remove: Iterable[str] = (),
    ) -> bool:
        """Update payment request, validating it belongs to the account.

        With `expected_status` the write only happens while the item still has that status
        (returns False when it changed meanwhile). `remove` drops attributes.
        """
        # Verify ownership
        current = self.get(payment_request_id, account_id)
        if not current:
            raise ValueError(f"Payment request {payment_request_id} not found in account {account_id}")

        # Prevent account_id from being changed
        updates = {k: v for k, v in updates.items() if k != "account_id"}
        expr, names, values = self._build_update(updates, remove)
        if not expr:
            return True
        kwargs: dict[str, Any] = {}
        if expected_status is not None:
            names["#__status"] = "payment_status"
            values[":__expected"] = getattr(expected_status, "value", expected_status)
            kwargs["ConditionExpression"] = "#__status = :__expected"
        if values:
            kwargs["ExpressionAttributeValues"] = values
        try:
            self._table.update_item(
                Key={"id": payment_request_id},
                UpdateExpression=expr,
                ExpressionAttributeNames=names,
                ReturnValues="ALL_NEW",
                **kwargs,
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise
        return True

    def tx_update(
        self,
        payment_request_id: str,
        updates: dict[str, Any],
        *,
        remove: Iterable[str] = (),
        raw_sets: Iterable[str] = (),
        condition: str | None = None,
        names: dict[str, str] | None = None,
        values: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """The same update as a transaction item. `raw_sets` are extra SET clauses
        (e.g. `images = list_append(...)`); `names`/`values` carry their placeholders and the condition's."""
        expr, set_names, set_values = self._build_update(updates, remove, raw_sets)
        return tx_update(
            self._table,
            {"id": payment_request_id},
            expr,
            condition=condition,
            names={**set_names, **(names or {})} or None,
            values={**set_values, **(values or {})} or None,
        )

    def delete(self, payment_request_id: str, account_id: str) -> None:
        """Delete payment request, validating it belongs to the account"""
        # Verify ownership before deleting
        current = self.get(payment_request_id, account_id)
        if not current:
            raise ValueError(f"Payment request {payment_request_id} not found in account {account_id}")
        self._table.delete_item(Key={"id": payment_request_id})
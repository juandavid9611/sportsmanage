"""Incomes (ingresos) of the club: money that enters a bank account outside of the payment requests (sponsorships,
donations, raffles, events...). Until now only the money of the payment requests counted.

Storage: an income IS a movement of its bank account, so it lives in the BankAccountAdjustment table (no new table
or index) with `source = "income"` plus `category` (INCOME_CATEGORIES), `note` (the detail) and the club category
it belongs to (`category_workspace_id`). The account balance (opening + adjustments - expense payments) therefore
includes it with no extra code. Movements created by payment requests (`source = "payment_request"`) and manual
balance adjustments (`source = "manual"`) are not incomes and are never listed or edited here.

- Club category: every income has one, like charges (`group`) and expenses (`workspace_id`), so the per-category
  figures add up to the club total. New incomes default to the category of their bank account; older rows without a
  label fall back to it too (`income_category`).
- Every income id starts with `inc_`: the list queries the account GSI with `begins_with(id, "inc_")`, so it reads
  only incomes, and answers pages (`limit` + `next_cursor`, newest first).
- `idempotency_key` (one per form) derives the id and the request fingerprint is stored (`request_hash`): a replay of
  the same request returns the stored income (200), even after it was edited or its account deactivated;
  the same key with different data, or for an income voided since, answers 409.
- Edits are conditioned on the `updated_at` read (and on the client's `expected_version`): a concurrent edit answers
  409 instead of being silently overwritten. Voiding stays stored (`voided_at`) and stops counting.
Access: club finance admin (router); another club's income => 404.
"""
import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from api.schemas.finance_constants import ID_PREFIXES, INCOME_CATEGORIES
from core.finance_money import new_id, plain_number, valid_idempotency_key
from repositories.bank_account_repo_ddb import ConditionFailed
from repositories.bank_adjustment_repo_ddb import AdjustmentExists
from services.bank_account_service import FinanceError, iso_date, money, now_iso, require_club_workspace

INCOME_SOURCE = "income"
# Every income id starts with this prefix, so the account GSI (sort key `id`) reads only the incomes of the club.
INCOME_ID_PREFIX = f"{ID_PREFIXES['income']}_"
CLUB_TZ = ZoneInfo("America/Bogota")
DEFAULT_PAGE = 100
MAX_PAGE = 500


def income_id_for_key(account_id: str, idempotency_key: str) -> str:
    """Deterministic id of the income created with `idempotency_key` in this club (a replay finds it)."""
    digest = hashlib.sha256(f"{account_id}:{idempotency_key}".encode()).hexdigest()[:32]
    return f"{INCOME_ID_PREFIX}{digest}"


def income_version(item: dict[str, Any]) -> str:
    """What `expected_version` must carry to edit this income: its last change (or creation) timestamp."""
    return item.get("updated_at") or item.get("created_at") or ""


def income_category(item: dict[str, Any]) -> str | None:
    """The club category of an income: its label, else the category of its bank account (older unlabeled rows)."""
    return item.get("category_workspace_id") or item.get("workspace_id")


def is_income(item: dict[str, Any] | None) -> bool:
    return bool(item) and item.get("source") == INCOME_SOURCE


def is_voided(item: dict[str, Any] | None) -> bool:
    return bool((item or {}).get("voided_at"))


def wire_income(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": item["id"],
        "date": item.get("date"),
        "amount": plain_number(item.get("amount")),
        "currency": item.get("currency"),
        "bank_account_id": item.get("bank_account_id"),
        "category": item.get("category"),
        "detail": item.get("note", ""),
        "workspace_id": income_category(item),
        "voided": is_voided(item),
        "voided_at": item.get("voided_at"),
        "voided_by": item.get("voided_by"),
        "void_reason": item.get("void_reason"),
        "created_by": item.get("created_by"),
        "created_at": item.get("created_at"),
        "updated_by": item.get("updated_by"),
        "updated_at": item.get("updated_at"),
        "version": income_version(item),
    }


def club_today():
    return datetime.now(timezone.utc).astimezone(CLUB_TZ).date()


def _income_date(value: Any) -> str:
    """ISO date, at most one day in the future (club time, like the payment of an expense)."""
    day = iso_date(value, field="date")
    if datetime.fromisoformat(day).date() > club_today() + timedelta(days=1):
        raise FinanceError(422, "date cannot be in the future")
    return day


def _category(value: Any) -> str:
    if value not in INCOME_CATEGORIES:
        raise FinanceError(422, f"category must be one of {', '.join(INCOME_CATEGORIES)}")
    return value


def _detail(value: Any) -> str:
    text = (value or "").strip()
    if not text:
        raise FinanceError(422, "detail cannot be blank")
    return text


def _sort_key(item: dict[str, Any]) -> tuple[str, str, str]:
    return (item.get("date") or "", item.get("created_at") or "", item["id"])


def encode_cursor(item: dict[str, Any] | None) -> str | None:
    if not item:
        return None
    return base64.urlsafe_b64encode(json.dumps(list(_sort_key(item))).encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> tuple[str, str, str] | None:
    if not cursor:
        return None
    try:
        key = json.loads(base64.urlsafe_b64decode((cursor + "=" * (-len(cursor) % 4)).encode()).decode())
    except (ValueError, UnicodeDecodeError) as exc:
        raise FinanceError(422, "Invalid cursor") from exc
    if not (isinstance(key, list) and len(key) == 3 and all(isinstance(k, str) for k in key)):
        raise FinanceError(422, "Invalid cursor")
    return tuple(key)


class IncomeService:
    def __init__(self, adjustments, bank_accounts, workspaces):
        self.adjustments = adjustments  # BankAdjustmentRepo
        self.bank_accounts = bank_accounts  # BankAccountRepo: get(id, account_id) (tenant checked)
        self.workspaces = workspaces  # WorkspaceRepo: get(workspace_id, account_id) (tenant checked)

    # ------------------------------------------------------------------ helpers
    def _bank(self, bank_account_id: str | None, account_id: str) -> dict[str, Any]:
        bank = self.bank_accounts.get(bank_account_id, account_id) if bank_account_id else None
        if not bank:
            raise FinanceError(422, "bank_account_id is not an account of this club")
        if bank.get("is_active") is False:
            raise FinanceError(409, "Bank account is inactive")
        return bank

    def _get_or_404(self, income_id: str, account_id: str) -> dict[str, Any]:
        item = self.adjustments.get(income_id, account_id)  # another club => None
        if not is_income(item):
            raise FinanceError(404, "Income not found")
        return item

    # ------------------------------------------------------------------ reads
    def _matching(self, account_id: str, *, date_from=None, date_to=None, bank_account_id=None, category=None,
                  workspace_id=None, include_voided: bool = False) -> list[dict[str, Any]]:
        date_from = iso_date(date_from, field="date_from") if date_from else None
        date_to = iso_date(date_to, field="date_to") if date_to else None
        # Reads only the incomes of the club (id prefix on the GSI sort key), dates and voided filtered by DynamoDB.
        items = self.adjustments.list_by_id_prefix(account_id, INCOME_ID_PREFIX, date_from=date_from,
                                                   date_to=date_to, include_voided=include_voided)
        out = [i for i in items if is_income(i)
               and (not bank_account_id or i.get("bank_account_id") == bank_account_id)
               and (not category or i.get("category") == category)
               and (not workspace_id or income_category(i) == workspace_id)]
        out.sort(key=_sort_key, reverse=True)
        return out

    def list_incomes(self, account_id: str, **filters) -> list[dict[str, Any]]:
        """Every matching income, newest first (internal callers and tests; the route answers pages)."""
        return [wire_income(i) for i in self._matching(account_id, **filters)]

    def list_page(self, account_id: str, *, limit: int = DEFAULT_PAGE, cursor: str | None = None,
                  **filters) -> dict[str, Any]:
        """One page of the matching incomes, newest first: `{items, next_cursor}` (null on the last page). The cursor
        is the sort key of the last row, so incomes added meanwhile never shift or repeat a page."""
        if not 1 <= limit <= MAX_PAGE:
            raise FinanceError(422, f"limit must be between 1 and {MAX_PAGE}")
        after = decode_cursor(cursor)
        rows = self._matching(account_id, **filters)
        if after:
            rows = [r for r in rows if _sort_key(r) < after]
        page = rows[:limit]
        return {"items": [wire_income(i) for i in page],
                "next_cursor": encode_cursor(page[-1]) if len(rows) > limit else None}

    def get_income(self, income_id: str, account_id: str) -> dict[str, Any]:
        return wire_income(self._get_or_404(income_id, account_id))

    # ------------------------------------------------------------------ writes
    @staticmethod
    def _request_hash(request: dict[str, Any]) -> str:
        """Fingerprint of a create request as the client sent it (normalized): a replay is recognized by it even
        after the income was edited or its account deactivated."""
        raw = json.dumps([str(request["amount"]), request["bank_account_id"], request["date"], request["category"],
                          request["note"], request["workspace_id"] or ""], ensure_ascii=False)
        return hashlib.sha256(raw.encode()).hexdigest()

    @staticmethod
    def _replay(existing: dict[str, Any] | None, request_hash: str) -> dict[str, Any]:
        """The income a previous request with the same idempotency_key stored: only when it is the same request and
        it still counts. Different data or a voided income: 409, never a silent success."""
        if not is_income(existing):
            raise FinanceError(409, "This idempotency_key was already used")
        if is_voided(existing):
            raise FinanceError(409, "The income of this idempotency_key was voided")
        if existing.get("request_hash") != request_hash:
            raise FinanceError(409, "This idempotency_key was already used with different data")
        return wire_income(existing)

    def create_income(self, body, account_id: str, user_id: str) -> dict[str, Any]:
        return self.create_income_with_status(body, account_id, user_id)[0]

    def create_income_with_status(self, body, account_id: str, user_id: str) -> tuple[dict[str, Any], bool]:
        """(income, replayed): `replayed` = the same request was already stored (the route answers 200, not 201).

        The key is looked up before the account and the date are validated: a late retry of a create that already
        succeeded answers the stored income even if the account was deactivated or the day changed meanwhile."""
        key = body.idempotency_key
        if key is not None and not valid_idempotency_key(key):
            raise FinanceError(422, "idempotency_key must be 8-64 characters of [A-Za-z0-9_-]")
        request = {
            "amount": money(body.amount),  # > 0
            "bank_account_id": body.bank_account_id,
            "date": iso_date(body.date, field="date"),
            "category": _category(body.category),
            "note": _detail(body.detail),
            "workspace_id": body.workspace_id,
        }
        request_hash = self._request_hash(request)
        income_id = income_id_for_key(account_id, key) if key else new_id(ID_PREFIXES["income"])
        if key:
            existing = self.adjustments.get(income_id, account_id)
            if existing:
                return self._replay(existing, request_hash), True
        # A new income: now the account must be active and the date at most tomorrow.
        bank = self._bank(body.bank_account_id, account_id)
        item = {
            "id": income_id,
            "account_id": account_id,
            "workspace_id": bank["workspace_id"],  # a movement lives with its bank account
            "bank_account_id": bank["id"],
            "amount": request["amount"],
            "date": _income_date(request["date"]),
            "category": request["category"],
            "note": request["note"],
            "category_workspace_id": (require_club_workspace(self.workspaces, body.workspace_id, account_id)
                                      if body.workspace_id else bank["workspace_id"]),
            "request_hash": request_hash if key else None,
            "source": INCOME_SOURCE,
            "payment_request_id": None,
            "submission_id": None,
            "currency": bank.get("currency", "COP"),
            "created_by": user_id,
            "created_at": now_iso(),
        }
        try:
            self.adjustments.create(item)
        except AdjustmentExists:  # a concurrent retry with the same key won the insert
            return self._replay(self.adjustments.get(income_id, account_id), request_hash), True
        return wire_income(item), False

    def update_income(self, income_id: str, body, account_id: str, user_id: str) -> dict[str, Any]:
        current = self._get_or_404(income_id, account_id)
        if is_voided(current):
            raise FinanceError(409, "The income is voided")
        if body.expected_version and body.expected_version != income_version(current):
            raise FinanceError(409, "The income was changed by someone else; reload it")
        fields = body.model_fields_set
        for name in ("amount", "date", "category", "detail", "bank_account_id"):
            if name in fields and getattr(body, name) is None:  # absent = keep; an explicit null is a mistake
                raise FinanceError(422, f"{name} cannot be null")
        sets: dict[str, Any] = {}
        if "amount" in fields:
            sets["amount"] = money(body.amount)
        if "date" in fields:
            sets["date"] = _income_date(body.date)
        if "category" in fields:
            sets["category"] = _category(body.category)
        if "detail" in fields:
            sets["note"] = _detail(body.detail)
        bank_workspace = current.get("workspace_id")
        if "bank_account_id" in fields and body.bank_account_id != current.get("bank_account_id"):
            bank = self._bank(body.bank_account_id, account_id)
            bank_workspace = bank["workspace_id"]
            sets.update({"bank_account_id": bank["id"], "workspace_id": bank["workspace_id"],
                         "currency": bank.get("currency", "COP")})
        if "workspace_id" in fields:
            # null/blank = back to the category of its bank account (an income always has one)
            wanted = (require_club_workspace(self.workspaces, body.workspace_id, account_id) if body.workspace_id
                      else bank_workspace)
            if wanted != current.get("category_workspace_id"):
                sets["category_workspace_id"] = wanted
        sets = {k: v for k, v in sets.items() if current.get(k) != v}
        if not sets:
            return wire_income(current)
        sets.update({"updated_by": user_id, "updated_at": now_iso()})
        try:
            # Conditioned on the version read above: a concurrent edit or void makes this fail instead of being lost.
            self.adjustments.update_income(income_id, account_id, sets,
                                           expected_updated_at=current.get("updated_at"))
        except ConditionFailed:
            raise FinanceError(409, "The income was changed or voided meanwhile; reload it") from None
        return wire_income({**current, **sets})

    def void_income(self, income_id: str, body, account_id: str, user_id: str) -> dict[str, Any]:
        """Void (not delete): it stays stored for the record and stops counting. Voiding twice is a no-op. Voiding
        is a change: it moves `updated_at`, so an edit opened before it gets 409."""
        current = self._get_or_404(income_id, account_id)
        if is_voided(current):
            return wire_income(current)
        now = now_iso()
        sets = {"voided_at": now, "voided_by": user_id, "void_reason": (body.reason or "").strip(),
                "updated_at": now, "updated_by": user_id}
        try:
            # Voiding the latest version is fine even if it was edited meanwhile: no version check.
            self.adjustments.update_income(income_id, account_id, sets, check_version=False)
        except ConditionFailed:
            refreshed = self.adjustments.get(income_id, account_id)
            if is_voided(refreshed):
                return wire_income(refreshed)
            raise FinanceError(409, "The income was changed meanwhile; reload it") from None
        return wire_income({**current, **sets})


def incomes_total(items: list[dict[str, Any]]) -> Decimal:
    """Sum of the (wired) incomes that are not voided."""
    return sum((Decimal(str(i["amount"])) for i in items if not i.get("voided")), Decimal("0"))

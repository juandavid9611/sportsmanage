"""Incomes (ingresos) of the club: money that enters a bank account outside of the payment requests.

Daniel (2026-12-01): "solo tenemos egresos; a veces hay ingresos extras a las cuentas (patrocinios, donaciones,
rifas...) y quiero poder anotarlos". Until now only the money of the payment requests counted.

Storage: an income IS a movement of its bank account, so it lives in the BankAccountAdjustment table (no new table
or index) with `source = "income"` plus `category` (INCOME_CATEGORIES), `note` (the detail) and an optional club
category label `category_workspace_id`. The account balance (opening + adjustments - expense payments) therefore
includes it with no extra code. Movements created by payment requests (`source = "payment_request"`) and manual
balance adjustments (`source = "manual"`) are not incomes and are never listed or edited here.

An income can be edited (amount, date, account, category, detail) and voided (`voided_at`): a voided income stays
stored for the record but no longer counts in the balance nor in the lists. Access: club finance admin (router);
`workspace_id` is only a label; another club's income => 404.
"""
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from api.schemas.finance_constants import ID_PREFIXES, INCOME_CATEGORIES
from core.finance_money import new_id, plain_number
from repositories.bank_account_repo_ddb import ConditionFailed
from services.bank_account_service import FinanceError, iso_date, money, now_iso, require_club_workspace

INCOME_SOURCE = "income"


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
        "workspace_id": item.get("category_workspace_id"),
        "voided": is_voided(item),
        "voided_at": item.get("voided_at"),
        "void_reason": item.get("void_reason"),
        "created_by": item.get("created_by"),
        "created_at": item.get("created_at"),
        "updated_by": item.get("updated_by"),
        "updated_at": item.get("updated_at"),
    }


def _income_date(value: Any) -> str:
    """ISO date, at most one day in the future (like the payment of an expense)."""
    day = iso_date(value, field="date")
    if date.fromisoformat(day) > date.today() + timedelta(days=1):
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
    def list_incomes(self, account_id: str, *, date_from=None, date_to=None, bank_account_id=None, category=None,
                     workspace_id=None, include_voided: bool = False) -> list[dict[str, Any]]:
        date_from = iso_date(date_from, field="date_from") if date_from else None
        date_to = iso_date(date_to, field="date_to") if date_to else None
        out = []
        for item in self.adjustments.list_by_account(account_id):
            if not is_income(item) or (is_voided(item) and not include_voided):
                continue
            day = item.get("date", "")
            if (date_from and day < date_from) or (date_to and day > date_to):
                continue
            if bank_account_id and item.get("bank_account_id") != bank_account_id:
                continue
            if category and item.get("category") != category:
                continue
            if workspace_id and item.get("category_workspace_id") != workspace_id:
                continue
            out.append(item)
        out.sort(key=lambda i: (i.get("date", ""), i.get("created_at", ""), i["id"]), reverse=True)
        return [wire_income(i) for i in out]

    def get_income(self, income_id: str, account_id: str) -> dict[str, Any]:
        return wire_income(self._get_or_404(income_id, account_id))

    # ------------------------------------------------------------------ writes
    def create_income(self, body, account_id: str, user_id: str) -> dict[str, Any]:
        bank = self._bank(body.bank_account_id, account_id)
        item = {
            "id": new_id(ID_PREFIXES["income"]),
            "account_id": account_id,
            "workspace_id": bank["workspace_id"],  # a movement lives with its bank account
            "bank_account_id": bank["id"],
            "amount": money(body.amount),  # > 0
            "date": _income_date(body.date),
            "note": _detail(body.detail),
            "source": INCOME_SOURCE,
            "category": _category(body.category),
            "payment_request_id": None,
            "submission_id": None,
            "currency": bank.get("currency", "COP"),
            "created_by": user_id,
            "created_at": now_iso(),
        }
        if body.workspace_id:
            item["category_workspace_id"] = require_club_workspace(self.workspaces, body.workspace_id, account_id)
        self.adjustments.create(item)
        return wire_income(item)

    def update_income(self, income_id: str, body, account_id: str, user_id: str) -> dict[str, Any]:
        current = self._get_or_404(income_id, account_id)
        if is_voided(current):
            raise FinanceError(409, "The income is voided")
        fields = body.model_fields_set
        sets: dict[str, Any] = {}
        if "amount" in fields and body.amount is not None:
            sets["amount"] = money(body.amount)
        if "date" in fields and body.date is not None:
            sets["date"] = _income_date(body.date)
        if "category" in fields and body.category is not None:
            sets["category"] = _category(body.category)
        if "detail" in fields and body.detail is not None:
            sets["note"] = _detail(body.detail)
        if "bank_account_id" in fields and body.bank_account_id and body.bank_account_id != current.get("bank_account_id"):
            bank = self._bank(body.bank_account_id, account_id)
            sets.update({"bank_account_id": bank["id"], "workspace_id": bank["workspace_id"],
                         "currency": bank.get("currency", "COP")})
        if "workspace_id" in fields and body.workspace_id != current.get("category_workspace_id"):
            sets["category_workspace_id"] = (
                require_club_workspace(self.workspaces, body.workspace_id, account_id) if body.workspace_id else None)
        if not sets:
            return wire_income(current)
        sets.update({"updated_by": user_id, "updated_at": now_iso()})
        try:
            self.adjustments.update_income(income_id, account_id, sets)
        except ConditionFailed:
            raise FinanceError(409, "The income was changed or voided meanwhile; reload it") from None
        return wire_income({**current, **sets})

    def void_income(self, income_id: str, body, account_id: str, user_id: str) -> dict[str, Any]:
        """Void (not delete): it stays stored for the record and stops counting. Voiding twice is a no-op."""
        current = self._get_or_404(income_id, account_id)
        if is_voided(current):
            return wire_income(current)
        sets = {"voided_at": now_iso(), "voided_by": user_id, "void_reason": (body.reason or "").strip()}
        try:
            self.adjustments.update_income(income_id, account_id, sets)
        except ConditionFailed:
            refreshed = self.adjustments.get(income_id, account_id)
            if is_voided(refreshed):
                return wire_income(refreshed)
            raise FinanceError(409, "The income was changed meanwhile; reload it") from None
        return wire_income({**current, **sets})


def incomes_total(items: list[dict[str, Any]]) -> Decimal:
    """Sum of the (wired) incomes that are not voided."""
    return sum((Decimal(str(i["amount"])) for i in items if not i.get("voided")), Decimal("0"))

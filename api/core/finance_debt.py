"""A person's debt, computed from their unpaid charges (replaces the hand-typed user_metrics.deuda_acumulada)."""
from decimal import Decimal
from typing import Any, Iterable

OPEN_STATES = ("pending", "overdue", "partial", "approval_pending")


def _dec(value: Any) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value or 0))


def outstanding(row: dict[str, Any]) -> Decimal:
    status = getattr(row.get("payment_status"), "value", row.get("payment_status"))
    if status not in OPEN_STATES:
        return Decimal("0")
    return max(Decimal("0"), _dec(row.get("user_price")) - _dec(row.get("paid_amount")))


def debt_by_user(rows: Iterable[dict[str, Any]]) -> dict[str, Decimal]:
    debt: dict[str, Decimal] = {}
    for row in rows:
        user_id = row.get("user_id")
        amount = outstanding(row)
        if user_id and amount > 0:
            debt[user_id] = debt.get(user_id, Decimal("0")) + amount
    return debt

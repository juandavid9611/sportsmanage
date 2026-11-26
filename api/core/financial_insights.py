"""Financial pillar: pure functions that turn stored charges, expenses, the monthly budget and bank accounts into cards.

No I/O. Rows are stored items (snake_case, Decimal). The money rules are the existing ones, reused, not re-implemented:
debt = `core.finance_debt` (open states minus what was paid), paid = `finance_debt.paid_amount`, a charge's month =
its due date, else its creation date (`GET /payment_requests/club?month=`), budget lines = `core.budget_model`. The
period rules mirror the web (`sections/finanzas/income-budget.js::summarizeIncome`,
`budget-logic.js::computeBudgetStatus`, `income-budget.js::computeMonthBalance`).
"""
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Iterable

from core.budget_model import monthly_budget
from core.capabilities import FINANCE_MANAGE, capabilities_for
from core.finance_debt import OPEN_STATES, _dec, debt_by_user, outstanding, paid_amount
from core.finance_money import plain_number
from core.finance_month import month_bounds, month_key_of
from core.insights import ScopeError, _active
from core.product import CLUB, account_product

# Not income: canceled; 'rejected' is a submission status, excluded defensively (as the web does).
NOT_INCOME = ("canceled", "rejected")
EXPENSE_REJECTED = "rechazado"
ZERO = Decimal("0")


@dataclass(frozen=True)
class FinancialScope:
    kind: str                                   # "account" | "self"
    workspace_ids: frozenset[str] | None        # None = every workspace of the account
    club_wide_omitted: bool                     # an admin narrowed: budget, month balance and cash are left out


def require_club(account: dict[str, Any] | None) -> str:
    """The financial pillar is a club feature: a missing account, a tournament account or an unknown product is
    refused (ScopeError -> 403) whatever the router guard's mode, as `ClubFinanceAdminChecker` does."""
    product = account_product(account) if account is not None else None
    if product != CLUB:
        raise ScopeError("the financial pillar is only available for club accounts")
    return product


def resolve_financial_scope(memberships: Iterable[dict[str, Any]], account_id: str,
                            requested_workspace_id: str | None, *, product: str) -> FinancialScope:
    """`finance:manage` on the account's real `product` (any ACTIVE workspace admin of a club) -> the whole account;
    any other active member -> their own charges only. Memberships are the only source; `requested_workspace_id` can
    only narrow."""
    memberships = list(memberships)
    if FINANCE_MANAGE in capabilities_for(product, memberships, account_id):
        if requested_workspace_id:
            return FinancialScope("account", frozenset({requested_workspace_id}), True)
        return FinancialScope("account", None, False)
    mine = frozenset(m["workspace_id"] for m in _active(memberships, account_id))
    if not mine:
        raise ScopeError("no active membership in this account")
    if requested_workspace_id:
        if requested_workspace_id not in mine:
            raise ScopeError("workspace outside your scope")
        return FinancialScope("self", frozenset({requested_workspace_id}), False)
    return FinancialScope("self", mine, False)


def filter_by_workspace(rows: Iterable[dict[str, Any]], workspace_ids: frozenset[str] | None,
                        key: str) -> list[dict[str, Any]]:
    """Rows whose `key` is one of `workspace_ids` (None = every row)."""
    rows = list(rows)
    return rows if workspace_ids is None else [r for r in rows if r.get(key) in workspace_ids]


def to_plain(value: Any) -> Any:
    """Make a card JSON-serializable: Decimals become int (whole) or float (`finance_money.plain_number`)."""
    if isinstance(value, Decimal):
        return plain_number(value)
    if isinstance(value, dict):
        return {k: to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_plain(v) for v in value]
    return value


def _status(row: dict[str, Any]) -> Any:
    return getattr(row.get("payment_status"), "value", row.get("payment_status"))


def progress_pct(part: Decimal, whole: Decimal) -> int:
    """The web's `progressPercent` (0..100; a zero base with something on it is full), rounded half up."""
    if not whole > 0:
        return 100 if part > 0 else 0
    pct = min(Decimal(100), max(ZERO, part * 100 / whole))
    return int(pct.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _created(row: dict[str, Any]) -> Decimal:
    """`created_time` for ordering only; a legacy missing or non-numeric value sorts first (never raises)."""
    value = row.get("created_time")
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, str)):
        return Decimal("-Infinity")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("-Infinity")
    return number if number.is_finite() else Decimal("-Infinity")


def _due_day(row: dict[str, Any]) -> str | None:
    due = row.get("due_date")
    return due[:10] if isinstance(due, str) and month_key_of(due) else None


# ---------------------------------------------------------------- charges

def my_payments(rows: Iterable[dict[str, Any]], today: date) -> dict[str, Any]:
    """The caller's own charges: what is owed now, overdue, and the next due date (open rows due today or later)."""
    rows = list(rows)
    open_rows = [r for r in rows if _status(r) in OPEN_STATES]
    overdue = [r for r in rows if _status(r) == "overdue"]
    upcoming: dict[str, Decimal] = {}
    for r in open_rows:
        day, amount = _due_day(r), outstanding(r)
        if day and day >= today.isoformat() and amount > 0:
            upcoming[day] = upcoming.get(day, ZERO) + amount
    next_day = min(upcoming) if upcoming else None
    return {
        "outstanding": sum((outstanding(r) for r in rows), ZERO),
        "openCharges": len(open_rows),
        "overdueCharges": len(overdue),
        "overdueAmount": sum((outstanding(r) for r in overdue), ZERO),
        "nextDueDate": next_day,
        "nextDueAmount": upcoming[next_day] if next_day else None,
    }


def charge_month(row: dict[str, Any]) -> str | None:
    """The month a charge belongs to: its due date, else its creation date (same as `GET /payment_requests/club`)."""
    return month_key_of(row.get("due_date")) or month_key_of(row.get("create_date"))


def collection(rows: Iterable[dict[str, Any]], period: str) -> dict[str, Any]:
    """Charges of the month (not canceled): billed, collected, pending, how many and how many paid in full."""
    billed = collected = ZERO
    charges = paid_full = 0
    for r in rows:
        if charge_month(r) != period or _status(r) in NOT_INCOME:
            continue
        price, paid = _dec(r.get("user_price")), paid_amount(r)
        billed, collected, charges = billed + price, collected + paid, charges + 1
        paid_full += _status(r) == "paid" or (price > 0 and paid >= price)
    return {"billed": billed, "collected": collected, "pending": max(billed - collected, ZERO), "charges": charges,
            "paidFull": paid_full, "collectionPct": progress_pct(collected, billed)}


def receivables(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Snapshot over every charge: outstanding now, overdue, open charges and people who owe something."""
    rows = list(rows)
    overdue = [r for r in rows if _status(r) == "overdue"]
    return {
        "outstanding": sum((outstanding(r) for r in rows), ZERO),
        "overdueAmount": sum((outstanding(r) for r in overdue), ZERO),
        "overdueCharges": len(overdue),
        "openCharges": sum(1 for r in rows if _status(r) in OPEN_STATES),
        "debtors": len(debt_by_user(rows)),
    }


def top_debtors(rows: Iterable[dict[str, Any]], top: int = 5) -> list[dict[str, Any]]:
    """Biggest outstanding balances (ties by user id). The name comes from the person's most recent charge;
    never the e-mail."""
    rows = list(rows)
    debt = debt_by_user(rows)
    latest: dict[str, dict[str, Any]] = {}
    overdue: set[str] = set()
    for r in rows:
        uid = r.get("user_id")
        if uid not in debt:
            continue
        if uid not in latest or _created(r) > _created(latest[uid]):
            latest[uid] = r
        if _status(r) == "overdue" and outstanding(r) > 0:
            overdue.add(uid)
    ranked = sorted(debt.items(), key=lambda kv: (-kv[1], kv[0]))[:top]
    return [{"userId": uid, "name": ((latest[uid].get("payment_request_to") or {}).get("name") or ""),
             "outstanding": amount, "hasOverdue": uid in overdue} for uid, amount in ranked]


# ---------------------------------------------------------------- expenses, budget, cash

def expense_in_month(expense: dict[str, Any], period: str) -> bool:
    """`GET /expenses?month=` rule: first day <= expense_date <= last day (string compare, as the repo filter)."""
    first, last = month_bounds(period)
    day = expense.get("expense_date")
    return isinstance(day, str) and first <= day <= last


def budget(items: Iterable[dict[str, Any]], quantities: Iterable[dict[str, Any]], expenses: Iterable[dict[str, Any]],
           period: str) -> dict[str, Any]:
    """Budget of the month vs its spending. Lines = items with a positive quantity that month (budget_model);
    counted expenses = the month's, not rejected; in budget = linked to a line of the month, else out of budget."""
    selected = [q for q in quantities if _dec(q.get("quantity")) > 0]
    lines = monthly_budget(period, items, selected)["lines"]
    line_ids = {line["id"] for line in lines}
    budgeted = sum((_dec(line["amount"]) for line in lines), ZERO)
    spent_in = out_amount = ZERO
    out_count = 0
    for e in expenses:
        if e.get("status") == EXPENSE_REJECTED or not expense_in_month(e, period):
            continue
        amount = _dec(e.get("total_amount"))
        if e.get("budget_item_id") and e["budget_item_id"] in line_ids:
            spent_in += amount
        else:
            out_amount, out_count = out_amount + amount, out_count + 1
    return {"budgeted": budgeted, "spentInBudget": spent_in, "outOfBudget": out_amount, "outOfBudgetCount": out_count,
            "spentAll": spent_in + out_amount, "remaining": budgeted - spent_in,
            "progressPct": progress_pct(spent_in, budgeted), "over": spent_in > budgeted}


def month_balance(collection_stats: dict[str, Any], budget_stats: dict[str, Any]) -> dict[str, Any]:
    """expected = billed - budgeted; actual = collected - everything spent (web `computeMonthBalance`)."""
    return {"expected": _dec(collection_stats.get("billed")) - _dec(budget_stats.get("budgeted")),
            "actual": _dec(collection_stats.get("collected")) - _dec(budget_stats.get("spentAll"))}


def cash(accounts: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Active bank accounts (with their computed `balance`) sorted by name, and their total."""
    active = [a for a in accounts if a.get("is_active") is not False]
    active.sort(key=lambda a: (str(a.get("name") or "").casefold(), a.get("id") or ""))
    rows = [{"id": a.get("id"), "name": a.get("name") or "", "balance": _dec(a.get("balance"))} for a in active]
    return {"total": sum((r["balance"] for r in rows), ZERO), "rows": rows}


def expenses_pending(expenses: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """All time: expenses waiting for approval, and approved ones not fully paid (what is left to pay)."""
    pending = approved = 0
    pending_amount = approved_amount = ZERO
    for e in expenses:
        total = _dec(e.get("total_amount"))
        if e.get("status") == "pendiente":
            pending, pending_amount = pending + 1, pending_amount + total
        elif e.get("status") == "aprobado" and _dec(e.get("paid_amount")) < total:
            approved, approved_amount = approved + 1, approved_amount + total - _dec(e.get("paid_amount"))
    return {"pendingApprovalCount": pending, "pendingApprovalAmount": pending_amount,
            "approvedUnpaidCount": approved, "approvedUnpaidAmount": approved_amount}

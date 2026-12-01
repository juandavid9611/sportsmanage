"""Resumen financiero del club (`GET /finance/summary`): pure functions, no I/O.

Rows are stored items (snake_case, Decimal). The money rules are the existing ones, reused:
- a charge belongs to the day of its due date, else its creation date (`financial_insights.charge_month`, by day);
  collected = `finance_debt.paid_amount`, debt = `finance_debt.outstanding`; canceled charges never count;
- other incomes = bank-account movements with `source = "income"` that are not voided (`income_service`);
- paid expenses = expense payments by their `paid_at` (cash basis: the money that left in the period);
- the balance of an account on a day = opening balance (from its opening date) + movements dated up to that day -
  expense payments paid up to that day (`bank_account_service.balance_of`, at a date).

Filters: `workspace_id` (the club category) applies to charges (`user_group`), expenses and their payments
(`workspace_id` of the expense) and incomes (`category_workspace_id`); the cash in the accounts is the club's, never
narrowed by category. `bank_account_id` narrows incomes, expense payments, the cash and the collected money (then the
charge payments credited to that account by their date); the collection rate and the receivables are about charges,
not accounts, so they ignore it (the response says so in `scope`).

Daniel, 2026-12-01: the history of charges paid without a bank account makes the result and the cash disagree; the
`reconciliation` block counts the collected money that never reached an account.
"""
import calendar
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Iterable

from core.finance_debt import _dec, debt_by_user, outstanding, paid_amount
from core.financial_insights import NOT_INCOME, _status

ZERO = Decimal("0")
MAX_SPAN_DAYS = 3 * 366
SERIES_MONTHS = 12
CASH_MONTHS_WINDOW = 3  # average monthly expenses of the last 3 months


class PeriodError(ValueError):
    pass


# ---------------------------------------------------------------- dates

def _day(value: Any) -> str | None:
    """'YYYY-MM-DD' of a stored date or ISO datetime; None when unusable."""
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        date.fromisoformat(value[:10])
    except ValueError:
        return None
    return value[:10]


def _parse(value: str, field: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise PeriodError(f"{field} must be YYYY-MM-DD") from None


def month_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def add_months(d: date, months: int) -> date:
    index = d.year * 12 + d.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(d.day, calendar.monthrange(year, month + 1)[1]))


def resolve_period(date_from: str | None, date_to: str | None, today: date) -> tuple[date, date]:
    """The period asked (both or none); by default the current month. PeriodError for a bad or too long range."""
    if not date_from and not date_to:
        return today.replace(day=1), month_end(today)
    if not (date_from and date_to):
        raise PeriodError("date_from and date_to go together")
    start, end = _parse(date_from, "date_from"), _parse(date_to, "date_to")
    if start > end:
        raise PeriodError("date_from cannot be after date_to")
    if (end - start).days > MAX_SPAN_DAYS:
        raise PeriodError("the period can be at most 3 years")
    return start, end


def previous_period(start: date, end: date) -> tuple[date, date]:
    """The period right before, of the same size: whole months shift by months (March -> February, a quarter -> the
    quarter before), anything else by the same number of days."""
    if start.day == 1 and end == month_end(end):
        months = (end.year - start.year) * 12 + end.month - start.month + 1
        prev_start = add_months(start, -months)
        return prev_start, month_end(add_months(prev_start, months - 1))
    days = (end - start).days + 1
    return start - timedelta(days=days), start - timedelta(days=1)


def series_months(end: date, count: int = SERIES_MONTHS) -> list[tuple[date, date]]:
    """The `count` calendar months ending with the month of `end` (oldest first)."""
    first = end.replace(day=1)
    return [(add_months(first, -i), month_end(add_months(first, -i))) for i in range(count - 1, -1, -1)]


def _between(day: str | None, start: date, end: date) -> bool:
    return day is not None and start.isoformat() <= day <= end.isoformat()


# ---------------------------------------------------------------- measures

def charge_day(row: dict[str, Any]) -> str | None:
    return _day(row.get("due_date")) or _day(row.get("create_date"))


def counts_as_charge(row: dict[str, Any]) -> bool:
    return _status(row) not in NOT_INCOME


def charges_in(rows: Iterable[dict[str, Any]], start: date, end: date) -> list[dict[str, Any]]:
    return [r for r in rows if counts_as_charge(r) and _between(charge_day(r), start, end)]


def billed(rows: Iterable[dict[str, Any]]) -> Decimal:
    return sum((_dec(r.get("user_price")) for r in rows), ZERO)


def collected(rows: Iterable[dict[str, Any]]) -> Decimal:
    return sum((paid_amount(r) for r in rows), ZERO)


def movements_in(rows: Iterable[dict[str, Any]], start: date, end: date, *, source: str) -> Decimal:
    """Bank-account movements of one `source` dated in the period (voided ones never count)."""
    return sum((_dec(r.get("amount")) for r in rows
                if r.get("source") == source and not r.get("voided_at") and _between(_day(r.get("date")), start, end)),
               ZERO)


def expenses_paid_in(payments: Iterable[dict[str, Any]], start: date, end: date) -> Decimal:
    return sum((_dec(p.get("amount")) for p in payments if _between(_day(p.get("paid_at")), start, end)), ZERO)


def balance_at(bank: dict[str, Any], movements: Iterable[dict[str, Any]], payments: Iterable[dict[str, Any]],
               day: date) -> Decimal:
    """The balance of one account at the end of `day` (0 before its opening date)."""
    opening_day = _day(bank.get("opening_balance_date"))
    if opening_day and day.isoformat() < opening_day:
        return ZERO
    limit = day.isoformat()
    total = _dec(bank.get("opening_balance"))
    total += sum((_dec(m.get("amount")) for m in movements
                  if not m.get("voided_at") and (_day(m.get("date")) or "") <= limit), ZERO)
    total -= sum((_dec(p.get("amount")) for p in payments if (_day(p.get("paid_at")) or "") <= limit), ZERO)
    return total


def ratio_pct(part: Decimal, whole: Decimal) -> Decimal | None:
    """part / whole in % with 1 decimal; None when there is no base."""
    if not whole:
        return None
    return (part * 100 / whole).quantize(Decimal("0.1"))


def cash_months(cash: Decimal, monthly_expenses: list[Decimal]) -> Decimal | None:
    """Cash / average monthly expenses of the window; None when nothing was spent (it covers indefinitely)."""
    if not monthly_expenses:
        return None
    average = sum(monthly_expenses, ZERO) / len(monthly_expenses)
    if average <= 0:
        return None
    return (cash / average).quantize(Decimal("0.1"))


def cash_months_level(months: Decimal | None) -> str:
    """Traffic light: green >= 3 months, yellow 1-3, red < 1 (no spending: green)."""
    if months is None or months >= 3:
        return "success"
    return "warning" if months >= 1 else "error"


def change(current: Decimal | None, previous: Decimal | None, unit: str) -> Decimal | None:
    """Variation vs the previous period: `pct` = relative % (None without a base), `pts` = difference in points."""
    if current is None or previous is None:
        return None
    if unit == "pts":
        return (current - previous).quantize(Decimal("0.1"))
    if previous == 0:
        return None
    return ((current - previous) * 100 / abs(previous)).quantize(Decimal("0.1"))


def receivables(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Now (not by period): what is owed on pending, overdue, partial or in-review charges, and by how many people."""
    rows = [r for r in rows if outstanding(r) > 0]
    overdue = [r for r in rows if _status(r) == "overdue"]
    return {"amount": sum((outstanding(r) for r in rows), ZERO), "charges": len(rows),
            "debtors": len(debt_by_user(rows)), "overdue_amount": sum((outstanding(r) for r in overdue), ZERO),
            "overdue_charges": len(overdue)}


def reconciliation(charges: Iterable[dict[str, Any]], credited: dict[str, Decimal]) -> dict[str, Any]:
    """Charges of the period whose collected money was not (fully) credited to a bank account."""
    count, amount = 0, ZERO
    for r in charges:
        missing = paid_amount(r) - credited.get(r.get("id"), ZERO)
        if missing > 0:
            count, amount = count + 1, amount + missing
    return {"charges": count, "amount": amount}


def expenses_by_status(expenses: Iterable[dict[str, Any]], start: date, end: date) -> dict[str, dict[str, Any]]:
    """Expenses dated in the period by status (count and total)."""
    out = {s: {"count": 0, "amount": ZERO} for s in ("pendiente", "aprobado", "pagado", "rechazado")}
    for e in expenses:
        status = e.get("status")
        if status in out and _between(_day(e.get("expense_date")), start, end):
            out[status]["count"] += 1
            out[status]["amount"] += _dec(e.get("total_amount"))
    return out


# ---------------------------------------------------------------- the summary

class SummaryInput:
    """Everything already read and narrowed to the club (the service filters by category and account)."""

    def __init__(self, *, charges, expenses, expense_payments, movements_by_bank, payments_by_bank, banks,
                 credited_movements):
        self.charges = list(charges)                    # charges of the category (any account)
        self.expenses = list(expenses)                  # expenses of the category
        self.expense_payments = list(expense_payments)  # payments of those expenses (and of the account, if any)
        self.movements_by_bank = movements_by_bank      # {bank_id: [movements]} of the banks in scope (cash)
        self.payments_by_bank = payments_by_bank        # {bank_id: [expense payments]} of the banks in scope (cash)
        self.banks = list(banks)                        # banks in scope (all active, or the one asked)
        # income movements of the category (and account) + charge credits of the account (when one is asked)
        self.credited_movements = list(credited_movements)


def _cash(data: SummaryInput, day: date) -> Decimal:
    return sum((balance_at(b, data.movements_by_bank.get(b["id"], []), data.payments_by_bank.get(b["id"], []), day)
                for b in data.banks), ZERO)


def _period_values(data: SummaryInput, start: date, end: date, today: date, *, by_account: bool) -> dict[str, Any]:
    charges = charges_in(data.charges, start, end)
    payment_income = (movements_in(data.credited_movements, start, end, source="payment_request") if by_account
                      else collected(charges))
    other_income = movements_in(data.credited_movements, start, end, source="income")
    total_income = payment_income + other_income
    expenses_paid = expenses_paid_in(data.expense_payments, start, end)
    net = total_income - expenses_paid
    cash_day = min(end, today)
    cash = _cash(data, cash_day)
    window = [expenses_paid_in(data.expense_payments, s, e)
              for s, e in series_months(add_months(cash_day.replace(day=1), -1), CASH_MONTHS_WINDOW)]
    return {
        "payment_income": payment_income, "other_income": other_income, "total_income": total_income,
        "expenses_paid": expenses_paid, "net_balance": net, "cash_balance": cash,
        "collection_rate": ratio_pct(collected(charges), billed(charges)),
        "billed": billed(charges), "collected": collected(charges),
        "cash_months": cash_months(cash, window), "operating_margin": ratio_pct(net, total_income),
    }


# KPI -> (unit of the variation, more is better)
KPIS = {
    "total_income": ("pct", True),
    "expenses_paid": ("pct", False),
    "net_balance": ("pct", True),
    "cash_balance": ("pct", True),
    "collection_rate": ("pts", True),
    "receivables": ("pct", False),
    "cash_months": ("pct", True),
    "operating_margin": ("pts", True),
}


def build_summary(data: SummaryInput, start: date, end: date, today: date, *, by_account: bool) -> dict[str, Any]:
    prev_start, prev_end = previous_period(start, end)
    current = _period_values(data, start, end, today, by_account=by_account)
    previous = _period_values(data, prev_start, prev_end, today, by_account=by_account)
    months = series_months(min(end, today))
    series = [_period_values(data, s, e, today, by_account=by_account) for s, e in months]
    owed = receivables(data.charges)

    def kpi(key: str, value, prev, history) -> dict[str, Any]:
        unit, up_is_good = KPIS[key]
        return {"value": value, "previous": prev, "change": change(value, prev, unit), "change_unit": unit,
                "up_is_good": up_is_good, "series": history}

    kpis = {key: kpi(key, current[key], previous[key], [m[key] for m in series])
            for key in ("total_income", "expenses_paid", "net_balance", "cash_balance", "collection_rate",
                        "cash_months", "operating_margin")}
    # The receivables are a snapshot of today: no history to compare with (charges do not keep when they were paid).
    kpis["receivables"] = {**kpi("receivables", owed["amount"], None, None), "debtors": owed["debtors"],
                           "charges": owed["charges"], "overdue_amount": owed["overdue_amount"],
                           "overdue_charges": owed["overdue_charges"]}
    kpis["cash_months"]["level"] = cash_months_level(current["cash_months"])
    kpis["collection_rate"].update(billed=current["billed"], collected=current["collected"])

    credited: dict[str, Decimal] = {}
    for m in data.credited_movements:
        if m.get("source") == "payment_request" and m.get("payment_request_id"):
            credited[m["payment_request_id"]] = credited.get(m["payment_request_id"], ZERO) + _dec(m.get("amount"))
    return {
        "period": {"from": start.isoformat(), "to": end.isoformat(),
                   "previous_from": prev_start.isoformat(), "previous_to": prev_end.isoformat()},
        "kpis": kpis,
        "income": {"payment_income": current["payment_income"], "other_income": current["other_income"],
                   "total_income": current["total_income"], "expenses_paid": current["expenses_paid"],
                   "net_balance": current["net_balance"]},
        "expenses_by_status": expenses_by_status(data.expenses, start, end),
        "reconciliation": reconciliation(charges_in(data.charges, start, end), credited) if not by_account else None,
        "months": [s.strftime("%Y-%m") for s, _ in months],
    }

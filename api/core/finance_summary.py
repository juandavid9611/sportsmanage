"""Resumen financiero del club (`GET /finance/summary`): pure functions, no I/O.

Rows are stored items (snake_case, Decimal). The money rules are the existing ones, reused:
- the money of the charges ("Cobros pagados") counts on the day it was credited to a bank account (the
  `payment_request` movement), like the expenses (paid_at) and the cash: the net of a period is the change of the cash
  it explains. The due date (else the creation date) of a charge only says what was billed in a
  period: billed, the collection rate and the reconciliation. Debt = `finance_debt.outstanding`; canceled charges
  never count;
- other incomes = bank-account movements with `source = "income"` that are not voided (`income_service`);
- paid expenses = expense payments by their `paid_at` (cash basis: the money that left in the period);
- the balance of an account on a day = opening balance (from its opening date) + movements dated up to that day -
  expense payments paid up to that day (`bank_account_service.balance_of`, at a date).

Filters: `workspace_id` (the club category) applies to charges (`user_group`), expenses and their payments
(`workspace_id` of the expense) and incomes (`category_workspace_id`); the cash in the accounts is the club's, never
narrowed by category. `bank_account_id` narrows incomes, expense payments, the cash, the collected money (the charge
payments credited to that account) and the expenses of the funnel; the collection rate and the receivables are about
charges, not accounts, so they ignore it (the response says so in `scope`). The cash includes inactive accounts, like
the bank-account screen.

Charges paid without choosing a bank account make the result and the cash disagree: the `reconciliation` block
counts the collected money of the period that never reached an account.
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
               day: date | None) -> Decimal:
    """The balance of one account at the end of `day` (0 before its opening date). `day=None` = every movement and
    payment, exactly `BankAccountService.balance_of` (the "today" balance of the bank screen, rows dated tomorrow
    included)."""
    if day is None:
        return (_dec(bank.get("opening_balance"))
                + sum((_dec(m.get("amount")) for m in movements if not m.get("voided_at")), ZERO)
                - sum((_dec(p.get("amount")) for p in payments), ZERO))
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


def cash_cut(end: date, today: date) -> date | None:
    """The day the cash of a period is read at: its end, or no cut at all when the period reaches today."""
    return end if end < today else None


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


# ---------------------------------------------------------------- charts (phase 2)

# "Gasto deportivo" = staff of the teams. The club's expense categories (web `expense-categories.js`) only have
# "Entrenador" for that today; add "Nómina" here if the club starts using it.
SPORTING_EXPENSE_CATEGORIES = ("Entrenador", "Nómina", "Cuerpo técnico")
CONCENTRATION_SHARE = Decimal(60)  # % of the income from a single source that is a risk
AGING_BUCKETS = (("d1_30", 1, 30), ("d31_60", 31, 60), ("d61_90", 61, 90), ("d90_plus", 91, None))


def _group(pairs: Iterable[tuple[str, Decimal]]) -> dict[str, Decimal]:
    out: dict[str, Decimal] = {}
    for key, amount in pairs:
        if amount:
            out[key] = out.get(key, ZERO) + amount
    return out


def _ranked(groups: dict[str, Decimal], source: str) -> list[dict[str, Any]]:
    return [{"source": source, "key": k, "amount": v} for k, v in groups.items()]


def income_composition(charges: list[dict[str, Any]], credited: list[dict[str, Any]], start: date,
                       end: date) -> dict[str, Any]:
    """Where the money of the period came from: the charge payments credited in the period by the type of their
    charge (`category`: monthly, order, Torneos...) and other incomes by their income category. `concentration` = the
    single biggest source when it is over 60%."""
    type_of = {c.get("id"): (c.get("category") or "").strip() or "other" for c in charges}
    charge_groups = _group((type_of.get(m.get("payment_request_id"), "other"), _dec(m.get("amount")))
                           for m in credited if m.get("source") == "payment_request" and not m.get("voided_at")
                           and _between(_day(m.get("date")), start, end))
    income_groups = _group(((m.get("category") or "Otros"), _dec(m.get("amount")))
                           for m in credited if m.get("source") == "income" and not m.get("voided_at")
                           and _between(_day(m.get("date")), start, end))
    items = _ranked(charge_groups, "charge") + _ranked(income_groups, "income")
    items.sort(key=lambda i: (-i["amount"], i["source"], i["key"]))
    total = sum((i["amount"] for i in items), ZERO)
    for item in items:
        item["share"] = ratio_pct(item["amount"], total)
    top = items[0] if items else None
    concentration = ({"source": top["source"], "key": top["key"], "share": top["share"]}
                     if top and top["share"] is not None and top["share"] > CONCENTRATION_SHARE else None)
    return {"total": total, "items": items, "concentration": concentration}


def expense_composition(expenses: list[dict[str, Any]], payments: list[dict[str, Any]], start: date, end: date,
                        total_income: Decimal) -> dict[str, Any]:
    """Money paid out in the period by expense category, and the sporting spend (staff) over the income."""
    category_of = {e.get("id"): e.get("category") or "Otros" for e in expenses}
    groups = _group((category_of.get(p.get("expense_id"), "Otros"), _dec(p.get("amount")))
                    for p in payments if _between(_day(p.get("paid_at")), start, end))
    items = sorted(({"key": k, "amount": v} for k, v in groups.items()), key=lambda i: (-i["amount"], i["key"]))
    total = sum((i["amount"] for i in items), ZERO)
    for item in items:
        item["share"] = ratio_pct(item["amount"], total)
    sporting = sum((v for k, v in groups.items() if k in SPORTING_EXPENSE_CATEGORIES), ZERO)
    return {"total": total, "items": items, "sporting_amount": sporting,
            "sporting_categories": list(SPORTING_EXPENSE_CATEGORIES),
            "sporting_share_of_income": ratio_pct(sporting, total_income)}


def receivables_aging(rows: Iterable[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    """What is owed today by how late it is: not due yet (or no due date), 1-30, 31-60, 61-90 and 90+ days. Each
    bucket carries its due-date range so the web can open those charges."""
    buckets = {"current": {"key": "current", "amount": ZERO, "charges": 0, "due_from": today.isoformat(),
                           "due_to": None}}
    for key, low, high in AGING_BUCKETS:
        buckets[key] = {"key": key, "amount": ZERO, "charges": 0,
                        "due_from": (today - timedelta(days=high)).isoformat() if high else None,
                        "due_to": (today - timedelta(days=low)).isoformat()}
    for r in rows:
        owed = outstanding(r)
        if owed <= 0:
            continue
        due = _day(r.get("due_date"))
        late = (today - date.fromisoformat(due)).days if due else 0
        key = "current"
        for name, low, high in AGING_BUCKETS:
            if late >= low and (high is None or late <= high):
                key = name
        buckets[key]["amount"] += owed
        buckets[key]["charges"] += 1
    return list(buckets.values())


def expense_funnel(expenses: Iterable[dict[str, Any]], start: date, end: date) -> list[dict[str, Any]]:
    """Expenses of the period through approval: registered -> approved (approved or paid) -> paid; and rejected."""
    rows = [e for e in expenses if _between(_day(e.get("expense_date")), start, end)]

    def stage(key, keep):
        chosen = [e for e in rows if keep(e.get("status"))]
        return {"key": key, "count": len(chosen), "amount": sum((_dec(e.get("total_amount")) for e in chosen), ZERO)}

    return [stage("registered", lambda s: True),
            stage("approved", lambda s: s in ("aprobado", "pagado")),
            stage("paid", lambda s: s == "pagado"),
            stage("rejected", lambda s: s == "rechazado")]


def monthly_chart(months: list[tuple[date, date]], series: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Income vs expenses per month with the running net balance of the 12 months and the cash at month end."""
    running = ZERO
    out = []
    for (start, _end), values in zip(months, series):
        running += values["net_balance"]
        out.append({"month": start.strftime("%Y-%m"), "payment_income": values["payment_income"],
                    "other_income": values["other_income"], "income": values["total_income"],
                    "expenses": values["expenses_paid"], "net": values["net_balance"], "cumulative_net": running,
                    "cash": values["cash_balance"]})
    return out


# ---------------------------------------------------------------- the summary

class SummaryInput:
    """Everything already read and narrowed to the club (the service filters by category and account)."""

    def __init__(self, *, charges, expenses, expense_payments, movements_by_bank, payments_by_bank, banks,
                 credited_movements, listed_expenses=None):
        self.charges = list(charges)                    # charges of the category (any account)
        self.expenses = list(expenses)                  # expenses of the category (category of each payment)
        # expenses of the funnel and of the status counts: also narrowed by the account when one is asked
        self.listed_expenses = list(self.expenses if listed_expenses is None else listed_expenses)
        self.expense_payments = list(expense_payments)  # payments of those expenses (and of the account, if any)
        self.movements_by_bank = movements_by_bank      # {bank_id: [movements]} of the banks in scope (cash)
        self.payments_by_bank = payments_by_bank        # {bank_id: [expense payments]} of the banks in scope (cash)
        self.banks = list(banks)                        # banks in scope (all of the club, or the one asked)
        # income movements of the category (and account) + charge credits of the account (when one is asked)
        self.credited_movements = list(credited_movements)


def _cash(data: SummaryInput, day: date | None) -> Decimal:
    return sum((balance_at(b, data.movements_by_bank.get(b["id"], []), data.payments_by_bank.get(b["id"], []), day)
                for b in data.banks), ZERO)


def _period_values(data: SummaryInput, start: date, end: date, today: date) -> dict[str, Any]:
    charges = charges_in(data.charges, start, end)  # billed in the period (by due date)
    # The money that entered: charge payments and other incomes by the day they were credited to an account.
    payment_income = movements_in(data.credited_movements, start, end, source="payment_request")
    other_income = movements_in(data.credited_movements, start, end, source="income")
    total_income = payment_income + other_income
    expenses_paid = expenses_paid_in(data.expense_payments, start, end)
    net = total_income - expenses_paid
    cash = _cash(data, cash_cut(end, today))
    window = [expenses_paid_in(data.expense_payments, s, e)
              for s, e in series_months(add_months(min(end, today).replace(day=1), -1), CASH_MONTHS_WINDOW)]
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
    current = _period_values(data, start, end, today)
    previous = _period_values(data, prev_start, prev_end, today)
    months = series_months(min(end, today))
    series = [_period_values(data, s, e, today) for s, e in months]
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
        if m.get("source") == "payment_request" and m.get("payment_request_id") and not m.get("voided_at"):
            credited[m["payment_request_id"]] = credited.get(m["payment_request_id"], ZERO) + _dec(m.get("amount"))
    return {
        "period": {"from": start.isoformat(), "to": end.isoformat(),
                   "previous_from": prev_start.isoformat(), "previous_to": prev_end.isoformat()},
        "kpis": kpis,
        "income": {"payment_income": current["payment_income"], "other_income": current["other_income"],
                   "total_income": current["total_income"], "expenses_paid": current["expenses_paid"],
                   "net_balance": current["net_balance"]},
        "expenses_by_status": expenses_by_status(data.listed_expenses, start, end),
        "reconciliation": reconciliation(charges_in(data.charges, start, end), credited) if not by_account else None,
        "months": [s.strftime("%Y-%m") for s, _ in months],
        "charts": {
            "monthly": monthly_chart(months, series),
            "income_composition": income_composition(data.charges, data.credited_movements, start, end),
            "expense_composition": expense_composition(data.expenses, data.expense_payments, start, end,
                                                       current["total_income"]),
            "aging": receivables_aging(data.charges, today),
            "expense_funnel": expense_funnel(data.listed_expenses, start, end),
        },
    }


# ---------------------------------------------------------------- movements (`GET /finance/movements`)

MOVEMENT_KINDS = ("charge", "income", "expense")
# One request answers the Movements screen (every page would re-read the club history): the newest rows up to this
# cap, and the totals of everything that matches. A cursor still reads further when a client needs it.
MAX_MOVEMENTS_PAGE = 2000
MOVEMENTS_PAGE = MAX_MOVEMENTS_PAGE


def movement_rows(credited: Iterable[dict[str, Any]], expense_payments: Iterable[dict[str, Any]],
                  charges: Iterable[dict[str, Any]], expenses: Iterable[dict[str, Any]], bank_names: dict[str, str],
                  start: date, end: date) -> list[dict[str, Any]]:
    """The rows the summary adds up, newest first: charge payments credited to an account and other incomes (by
    their movement date) and expense payments (by `paid_at`). Voided movements never appear. `type` is the charge
    type (category), the income category or the expense category, the same keys as the composition charts."""
    charge_by_id = {c.get("id"): c for c in charges}
    expense_by_id = {e.get("id"): e for e in expenses}
    rows = []
    for m in credited:
        day = _day(m.get("date"))
        if m.get("voided_at") or not _between(day, start, end):
            continue
        if m.get("source") == "payment_request":
            charge = charge_by_id.get(m.get("payment_request_id")) or {}
            rows.append({"id": m["id"], "kind": "charge", "date": day, "amount": _dec(m.get("amount")),
                         "bank_account_id": m.get("bank_account_id"),
                         "bank_name": bank_names.get(m.get("bank_account_id"), ""),
                         "detail": charge.get("concept") or m.get("note") or "",
                         "person": (charge.get("payment_request_to") or {}).get("name") or "",
                         "type": (charge.get("category") or "").strip() or "other",
                         "workspace_id": charge.get("user_group"),
                         "payment_request_id": m.get("payment_request_id"), "created_at": m.get("created_at") or ""})
        elif m.get("source") == "income":
            rows.append({"id": m["id"], "kind": "income", "date": day, "amount": _dec(m.get("amount")),
                         "bank_account_id": m.get("bank_account_id"),
                         "bank_name": bank_names.get(m.get("bank_account_id"), ""),
                         "detail": m.get("note") or "", "person": "", "type": m.get("category") or "Otros",
                         "workspace_id": m.get("category_workspace_id") or m.get("workspace_id"),
                         "income_id": m["id"], "created_at": m.get("created_at") or ""})
    for p in expense_payments:
        day = _day(p.get("paid_at"))
        if not _between(day, start, end):
            continue
        expense = expense_by_id.get(p.get("expense_id")) or {}
        rows.append({"id": p["id"], "kind": "expense", "date": day, "amount": _dec(p.get("amount")),
                     "bank_account_id": p.get("bank_account_id"),
                     "bank_name": bank_names.get(p.get("bank_account_id"), ""),
                     "detail": expense.get("detail") or "", "person": expense.get("beneficiary_name") or "",
                     "type": expense.get("category") or "Otros", "workspace_id": expense.get("workspace_id"),
                     "expense_id": p.get("expense_id"), "created_at": p.get("created_at") or ""})
    rows.sort(key=_movement_key, reverse=True)
    return rows


def _movement_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (row.get("date") or "", row.get("created_at") or "", row["id"])


def _encode(key: tuple[str, str, str]) -> str:
    import base64
    import json
    return base64.urlsafe_b64encode(json.dumps(list(key)).encode()).decode().rstrip("=")


def _decode(cursor: str) -> tuple[str, str, str]:
    import base64
    import json
    try:
        key = json.loads(base64.urlsafe_b64decode((cursor + "=" * (-len(cursor) % 4)).encode()).decode())
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("Invalid cursor") from exc
    if not (isinstance(key, list) and len(key) == 3 and all(isinstance(k, str) for k in key)):
        raise ValueError("Invalid cursor")
    return tuple(key)


def movements_page(rows: list[dict[str, Any]], *, kinds: list[str] | None = None, type_key: str | None = None,
                   limit: int = MOVEMENTS_PAGE, cursor: str | None = None) -> dict[str, Any]:
    """Filter by kind (charge / income / expense) and type, total everything that matches, and cut one page."""
    kinds = [k for k in (kinds or []) if k]
    unknown = [k for k in kinds if k not in MOVEMENT_KINDS]
    if unknown:
        raise ValueError(f"kind must be one of {', '.join(MOVEMENT_KINDS)}")
    if not 1 <= limit <= MAX_MOVEMENTS_PAGE:
        raise ValueError(f"limit must be between 1 and {MAX_MOVEMENTS_PAGE}")
    chosen = [r for r in rows if (not kinds or r["kind"] in kinds) and (not type_key or r["type"] == type_key)]
    totals = {kind: sum((r["amount"] for r in chosen if r["kind"] == kind), ZERO) for kind in MOVEMENT_KINDS}
    totals["in"] = totals["charge"] + totals["income"]
    totals["out"] = totals["expense"]
    totals["net"] = totals["in"] - totals["out"]
    totals["count"] = len(chosen)
    if cursor:
        after = _decode(cursor)
        chosen = [r for r in chosen if _movement_key(r) < after]
    page = chosen[:limit]
    return {"items": [{k: v for k, v in r.items() if k != "created_at"} for r in page], "totals": totals,
            "next_cursor": _encode(_movement_key(page[-1])) if len(chosen) > limit else None}

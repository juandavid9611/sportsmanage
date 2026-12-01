"""Resumen financiero del club (`GET /finance/summary`): reads, tenant checks and filters; the math is in
`core/finance_summary.py` (pure, tested).

Reads (all tenant-scoped, every row re-checked): the club's charges (account GSI), its expenses (account GSI), its
bank accounts and, per account, its movements and expense payments (bank GSIs). DynamoDB has no aggregations, so the
totals are computed here; the browser receives only the summary, never the rows.
"""
from datetime import date, datetime, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

from core import finance_summary as fs
from core.financial_insights import to_plain
from services.bank_account_service import FinanceError
from services.income_service import income_category

CLUB_TZ = ZoneInfo("America/Bogota")


class FinanceSummaryService:
    def __init__(self, charges, expenses, banks, adjustments, expense_payments, workspaces,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.charges = charges                    # PaymentRequestsRepo.list_all(account_id)
        self.expenses = expenses                  # ExpenseRepo.list_filtered(account_id)
        self.banks = banks                        # BankAccountRepo.list_by_account / get
        self.adjustments = adjustments            # BankAdjustmentRepo.list_by_bank_account
        self.expense_payments = expense_payments  # ExpensePaymentRepo.list_by_bank_account
        self.workspaces = workspaces              # WorkspaceRepo.get(workspace_id, account_id)
        self.clock = clock

    def today(self) -> date:
        return self.clock().astimezone(CLUB_TZ).date()

    def get(self, account_id: str, *, date_from: str | None = None, date_to: str | None = None,
            workspace_id: str | None = None, bank_account_id: str | None = None) -> dict[str, Any]:
        today = self.today()
        try:
            start, end = fs.resolve_period(date_from, date_to, today)
        except fs.PeriodError as exc:
            raise FinanceError(422, str(exc)) from None
        # Another club's category or account: 404, like BankAccountService (nothing of it is ever read).
        if workspace_id and not self.workspaces.get(workspace_id, account_id):
            raise FinanceError(404, "Category not found")

        all_banks = [b for b in self.banks.list_by_account(account_id) if b.get("account_id") == account_id]
        if bank_account_id:
            banks = [b for b in all_banks if b["id"] == bank_account_id]
            if not banks:
                raise FinanceError(404, "Bank account not found")
        else:
            banks = all_banks  # inactive accounts still hold money: the bank screen counts them too

        charges = [c for c in self.charges.list_all(account_id) if c.get("account_id") == account_id]
        group_of = {c["id"]: c.get("user_group") for c in charges if c.get("id")}
        if workspace_id:
            charges = [c for c in charges if c.get("user_group") == workspace_id]
        expenses = [e for e in self.expenses.list_filtered(account_id) if e.get("account_id") == account_id]
        if workspace_id:
            expenses = [e for e in expenses if e.get("workspace_id") == workspace_id]
        expense_ids = {e["id"] for e in expenses}

        # Every account's movements and expense payments: the cash of the accounts in scope, the incomes and charge
        # credits (any account: the reconciliation needs them all) and the payments of the expenses in scope.
        movements_by_bank: dict[str, list] = {}
        payments_by_bank: dict[str, list] = {}
        for bank in all_banks:
            movements_by_bank[bank["id"]] = [m for m in self.adjustments.list_by_bank_account(bank["id"], account_id)
                                             if m.get("account_id") == account_id]
            payments_by_bank[bank["id"]] = [p for p in self.expense_payments.list_by_bank_account(bank["id"], account_id)
                                            if p.get("account_id") == account_id]
        scope_bank_ids = {b["id"] for b in banks} if bank_account_id else set(movements_by_bank)

        credited = []
        for bank_id in scope_bank_ids:
            for m in movements_by_bank.get(bank_id, []):
                if m.get("source") == "income":
                    if not workspace_id or income_category(m) == workspace_id:  # same rule as /incomes
                        credited.append(m)
                elif m.get("source") == "payment_request":
                    if not workspace_id or group_of.get(m.get("payment_request_id")) == workspace_id:
                        credited.append(m)
        expense_payments = [p for bank_id in scope_bank_ids for p in payments_by_bank.get(bank_id, [])
                            if p.get("expense_id") in expense_ids]

        listed_expenses = ([e for e in expenses if e.get("bank_account_id") == bank_account_id] if bank_account_id
                           else expenses)
        data = fs.SummaryInput(
            charges=charges, expenses=expenses, expense_payments=expense_payments, listed_expenses=listed_expenses,
            movements_by_bank={b["id"]: movements_by_bank.get(b["id"], []) for b in banks},
            payments_by_bank={b["id"]: payments_by_bank.get(b["id"], []) for b in banks},
            banks=banks, credited_movements=credited,
        )
        summary = fs.build_summary(data, start, end, today, by_account=bool(bank_account_id))
        cut = fs.cash_cut(end, today)
        accounts = [{"id": b["id"], "name": b.get("name") or "", "is_active": b.get("is_active") is not False,
                     "balance": fs.balance_at(b, movements_by_bank[b["id"]], payments_by_bank[b["id"]], cut)}
                    for b in all_banks]
        # Active accounts, plus inactive ones that still hold money (they are part of the cash).
        summary["accounts"] = sorted(
            (a for a in accounts if a["is_active"] or a["balance"] or a["id"] == bank_account_id),
            key=lambda a: (not a["is_active"], a["name"].casefold(), a["id"]))
        summary["filters"] = {"workspace_id": workspace_id, "bank_account_id": bank_account_id}
        # What each filter narrows (the web shows it next to the cards it does not apply to).
        summary["scope"] = {"cash_by_category": False, "charges_by_account": False,
                            "payment_income_basis": "credited", "cash_includes_inactive": True}
        summary["currency"] = next((b.get("currency") for b in all_banks if b.get("currency")), "COP")
        summary["generated_at"] = self.clock().isoformat()
        return to_plain(summary)

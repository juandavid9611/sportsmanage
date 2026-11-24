"""Read-only unified Budget: maps today's BudgetItem/BudgetQuantity and FinanceTournament rows (no data moves)."""
from typing import Any

from core.budget_model import monthly_budget, subject_budget
from services.budget_service import validate_month


class BudgetReadNotFound(Exception):
    pass


class BudgetReadService:
    def __init__(self, items, quantities, tournaments):
        self._items = items
        self._quantities = quantities
        self._tournaments = tournaments

    def monthly(self, account_id: str, month: str) -> dict[str, Any]:
        validate_month(month)
        return monthly_budget(month, self._items.list_by_account(account_id),
                              self._quantities.list_for_month(account_id, None, month))

    def for_subject(self, account_id: str, subject_type: str, subject_id: str) -> dict[str, Any]:
        """Only `finance_tournament` subjects have a budget today; another club's tournament is not found."""
        tournament = self._tournaments.get(subject_id, account_id) if subject_type == "finance_tournament" else None
        if not tournament:
            raise BudgetReadNotFound("Budget subject not found")
        return subject_budget(tournament)

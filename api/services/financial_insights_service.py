"""Financial pillar (`GET /insights/financial`). Read-only; independent of Participation.

Club accounts only (checked here on the stored account, whatever the router's soft guard mode). Scope comes ONLY from
the caller's memberships (DynamoDB): `finance:manage` -> the club's money; anyone else -> their own charges (read by
user, never the account's). Every read is tenant-scoped and every row is re-checked."""
import logging
import time
from datetime import datetime, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

from core import financial_insights as fi
from core.finance_month import month_bounds

logger = logging.getLogger(__name__)
CLUB_TZ = ZoneInfo("America/Bogota")


def _currency(account: dict[str, Any]) -> str:
    """`bank_account_service.account_currency` on the account already read (one get per request)."""
    return ((account.get("settings") or {}).get("currency")) or "COP"


def _stats(card_id: str, stats: dict[str, Any]) -> dict[str, Any]:
    return {"id": card_id, "kind": "stats", "stats": stats}


class FinancialInsightsService:
    def __init__(self, membership_svc, account_svc, payment_repo, expense_repo, budget_item_repo,
                 budget_quantity_repo, bank_account_svc,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._memberships = membership_svc
        self._accounts = account_svc
        self._payments = payment_repo
        self._expenses = expense_repo
        self._budget_items = budget_item_repo
        self._budget_quantities = budget_quantity_repo
        self._banks = bank_account_svc
        self._clock = clock

    def get(self, *, user_id: str, account_id: str, workspace_id: str | None = None,
            period: str | None = None) -> dict[str, Any]:
        """The financial envelope. ValueError for a bad `period` (YYYY-MM); ScopeError when out of scope."""
        started = time.perf_counter()
        now = self._clock()
        local = now.astimezone(CLUB_TZ)
        period = period or local.strftime("%Y-%m")
        month_bounds(period)  # ValueError unless YYYY-MM
        account = self._accounts.get(account_id)
        product = fi.require_club(account)
        scope = fi.resolve_financial_scope(
            self._memberships.get_user_account_memberships(user_id, account_id), account_id, workspace_id,
            product=product)
        if scope.kind == "self":
            rows = [r for r in self._payments.list_by_user(account_id, user_id)
                    if r.get("account_id") == account_id and r.get("user_id") == user_id]
            if workspace_id:
                rows = fi.filter_by_workspace(rows, scope.workspace_ids, "user_group")
            cards = [_stats("my_payments", fi.my_payments(rows, local.date()))]
        else:
            rows, cards = self._account_cards(account_id, workspace_id, scope, period)
        response = fi.to_plain({
            "pillar": "financial",
            "scope": {"kind": scope.kind,
                      "workspaceIds": sorted(scope.workspace_ids) if scope.workspace_ids else None,
                      "clubWideOmitted": scope.club_wide_omitted},
            "period": period,
            "currency": _currency(account),
            "generatedAt": now.isoformat(),
            "cards": cards,
        })
        logger.info("financial insights scope=%s rows=%d ms=%d", scope.kind, len(rows),
                    round((time.perf_counter() - started) * 1000))
        return response

    def _account_cards(self, account_id, workspace_id, scope: fi.FinancialScope, period: str):
        rows = fi.filter_by_workspace(
            [r for r in self._payments.list_all(account_id) if r.get("account_id") == account_id],
            scope.workspace_ids, "user_group")
        expenses = fi.filter_by_workspace(
            [e for e in self._expenses.list_filtered(account_id, workspace_id) if e.get("account_id") == account_id],
            scope.workspace_ids, "workspace_id")
        collection = fi.collection(rows, period)
        cards = [
            _stats("collection", collection),
            _stats("receivables", fi.receivables(rows)),
            {"id": "top_debtors", "kind": "ranking", "rows": fi.top_debtors(rows)},
        ]
        if not scope.club_wide_omitted:
            budget = fi.budget(self._budget_items.list_by_account(account_id),
                               self._budget_quantities.list_for_month(account_id, None, period), expenses, period)
            cash = fi.cash(self._banks.list_accounts(None, account_id, active_only=True))
            cards += [
                _stats("budget", budget),
                _stats("month_balance", fi.month_balance(collection, budget)),
                {"id": "cash", "kind": "list", "stats": {"total": cash["total"]}, "rows": cash["rows"]},
            ]
        cards.append(_stats("expenses_pending", fi.expenses_pending(expenses)))
        return rows, cards

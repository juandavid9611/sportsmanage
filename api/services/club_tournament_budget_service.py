"""Budget of a club tournament: what the club expects to collect and spend, and what really happened.

Example (Daniel): the registration costs 5,000,000, 30 players pay 200,000 each, plus other costs (coach, referees,
transport, kits...). The budget answers "how much profit do we expect" and, later, "how much did we really make".

Storage: the budget is the `budget` map of the ClubTournament item (no new table or index):
    {price_per_player: Decimal, currency, revision: int, updated_at, updated_by,
     lines: [{id: "tbl_<hex>", name, category (EXPENSE_CATEGORIES), amount: Decimal, per_player: bool, notes?}]}
It is written with an update expression on `budget` only (never a rewrite of the tournament item), guarded by the
tenant and by the revision that was read (optimistic lock), so a tournament edit or another admin's save is never
silently lost. Tournaments without `budget` behave exactly as before.

Access: finance belongs to the club (docs/plans/finance-backend.md section 1): `ClubFinanceAdminChecker` on every
route; `workspace_id` never decides access. Only the tenant is checked (another club's tournament => 404).
"""
from decimal import Decimal
from typing import Any

from api.schemas.finance_constants import EXPENSE_CATEGORIES
from core.finance_money import new_id, plain_number
from repositories.bank_account_repo_ddb import ConditionFailed
from services.bank_account_service import FinanceError, account_currency, money, now_iso

LINE_ID_PREFIX = "tbl"


# ── Pure rules (no I/O) ────────────────────────────────────────────────────────

def normalize_budget(body, current: dict[str, Any] | None, currency: str) -> dict[str, Any]:
    """Validate a PUT body against the stored budget and return the new `budget` map (without revision/audit).

    Line ids are stable: an existing line sends its id back and keeps it; a new line has no id and gets
    `tbl_<hex>`. An id that is not in the stored budget (or repeated) is rejected, so clients cannot invent ids
    that expenses would point at."""
    known_ids = {line["id"] for line in (current or {}).get("lines", [])}
    seen: set[str] = set()
    lines = []
    for index, line in enumerate(body.lines):
        where = f"lines[{index}]"
        line_id = (line.id or "").strip() or None
        if line_id is not None:
            if line_id not in known_ids:
                raise FinanceError(422, f"{where}.id {line_id!r} is not a line of this budget (omit it for a new line)")
            if line_id in seen:
                raise FinanceError(422, f"{where}.id {line_id!r} is repeated")
        else:
            line_id = new_id(LINE_ID_PREFIX)
        seen.add(line_id)
        name = line.name.strip()
        if not name:
            raise FinanceError(422, f"{where}.name cannot be blank")
        if line.category not in EXPENSE_CATEGORIES:
            raise FinanceError(422, f"{where}.category must be one of {', '.join(EXPENSE_CATEGORIES)}")
        stored = {
            "id": line_id,
            "name": name,
            "category": line.category,
            "amount": money(line.amount, field=f"{where}.amount"),
            "per_player": bool(line.per_player),
        }
        notes = (line.notes or "").strip()
        if notes:
            stored["notes"] = notes
        lines.append(stored)
    return {
        "price_per_player": money(body.price_per_player, field="price_per_player", allow_zero=True),
        "currency": currency,
        "lines": lines,
    }


def budget_line_ids(tournament: dict[str, Any] | None) -> set[str]:
    return {line["id"] for line in ((tournament or {}).get("budget") or {}).get("lines", [])}


def _wire_budget(tournament: dict[str, Any], currency: str) -> dict[str, Any]:
    budget = tournament.get("budget")
    out = {
        "tournament_id": tournament["id"],
        "tournament_name": tournament.get("name"),
        "workspace_id": tournament.get("workspace_id"),
        "configured": budget is not None,
        "price_per_player": None,
        "currency": currency,
        "lines": [],
        "revision": 0,
        "updated_at": None,
        "updated_by": None,
    }
    if budget is not None:
        out.update({
            "price_per_player": plain_number(budget.get("price_per_player")),
            "currency": budget.get("currency") or currency,
            "lines": [
                {
                    "id": line["id"],
                    "name": line.get("name"),
                    "category": line.get("category"),
                    "amount": plain_number(line.get("amount")),
                    "per_player": bool(line.get("per_player")),
                    "notes": line.get("notes"),
                }
                for line in budget.get("lines", [])
            ],
            "revision": int(budget.get("revision") or 0),
            "updated_at": budget.get("updated_at"),
            "updated_by": budget.get("updated_by"),
        })
    return out


def _dec(value) -> Decimal:
    if value is None:
        return Decimal("0")
    return value if isinstance(value, Decimal) else Decimal(str(value))


# ── Service ────────────────────────────────────────────────────────────────────

class TournamentBudgetService:
    def __init__(self, tournaments, rosters, account_svc):
        self.tournaments = tournaments  # ClubTournamentRepo: get(id, account_id) (tenant checked), set_budget
        self.rosters = rosters  # ClubRosterRepo: list_by_tournament(id, account_id)
        self.account_svc = account_svc

    def _tournament_or_404(self, tournament_id: str, account_id: str) -> dict[str, Any]:
        item = self.tournaments.get(tournament_id, account_id)  # another club => None
        if not item:
            raise FinanceError(404, "Tournament not found")
        return item

    def get_budget(self, tournament_id: str, account_id: str) -> dict[str, Any]:
        tournament = self._tournament_or_404(tournament_id, account_id)
        return _wire_budget(tournament, account_currency(self.account_svc, account_id))

    def put_budget(self, tournament_id: str, body, account_id: str, user_id: str) -> dict[str, Any]:
        tournament = self._tournament_or_404(tournament_id, account_id)
        current = tournament.get("budget")
        current_revision = int((current or {}).get("revision") or 0)
        if body.revision is not None and body.revision != current_revision:
            raise FinanceError(409, "The budget was changed by someone else meanwhile; reload it and try again")
        currency = account_currency(self.account_svc, account_id)
        budget = normalize_budget(body, current, currency)
        budget.update({"revision": current_revision + 1, "updated_at": now_iso(), "updated_by": user_id})
        try:
            self.tournaments.set_budget(tournament_id, account_id, budget, expected_revision=current_revision)
        except ConditionFailed:
            raise FinanceError(409, "The budget was changed by someone else meanwhile; reload it and try again") from None
        return _wire_budget({**tournament, "budget": budget}, currency)

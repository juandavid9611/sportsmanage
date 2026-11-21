"""Budget of a club tournament (finance module: snake_case on the wire, like /expenses and /budget-items).

The budget lives inside the ClubTournament item (attribute `budget`), so there is no new table or index.
Money fields are validated by `core.finance_money.parse_money` in the service (Decimal, 2 decimals, > 0).
"""
from pydantic import BaseModel, Field, StrictBool, StrictFloat, StrictInt, StrictStr

from api.schemas.finance_constants import MAX_NAME, MAX_TEXT

Money = StrictInt | StrictFloat | StrictStr  # strict: JSON `true` must not become 1

MAX_BUDGET_LINES = 50


class BudgetLineIn(BaseModel):
    # Omitted for a new line (the server assigns `tbl_<hex>`); an existing line sends its id back so it stays
    # stable (expenses point at it through `tournament_line_id`).
    id: str | None = Field(default=None, max_length=MAX_NAME)
    name: str = Field(max_length=MAX_NAME)
    category: str  # one of finance_constants.EXPENSE_CATEGORIES
    amount: Money  # > 0, at most 2 decimals; per player when `per_player`
    per_player: StrictBool = False
    notes: str | None = Field(default=None, max_length=MAX_TEXT)


class TournamentBudgetIn(BaseModel):
    """Full replacement of the budget (price + lines). Other fields of the tournament are never touched."""

    price_per_player: Money  # what each rostered player is charged; 0 = the club pays everything
    lines: list[BudgetLineIn] = Field(default_factory=list, max_length=MAX_BUDGET_LINES)
    # Optimistic lock: send the `revision` the GET returned; a different stored revision => 409 (another admin
    # saved meanwhile). Omitted = last writer wins (old clients / scripts).
    revision: StrictInt | None = None


class TournamentChargesIn(BaseModel):
    """POST /club-tournaments/{id}/budget/charges: one payment request per rostered player."""

    due_date: str  # YYYY-MM-DD; stored as the end of that day
    allow_installments: StrictBool = False
    max_installments: StrictInt | None = None

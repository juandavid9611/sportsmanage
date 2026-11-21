"""Tournaments budgeted in Finanzas (finance module: snake_case on the wire, like /expenses and /budget-items).

A finance tournament is the club's own record to budget a tournament (registration, coach, other costs, expected
players and price per player) and compare it with the real charges and expenses. It does NOT depend on
"Torneos del Club" (the sports module: roster, matches). Money is validated in the service with
`core.finance_money.parse_money` (Decimal, 2 decimals).
"""
from pydantic import AliasChoices, BaseModel, Field, StrictBool, StrictFloat, StrictInt, StrictStr, field_validator

from api.schemas.finance_constants import MAX_NAME, MAX_TEXT

Money = StrictInt | StrictFloat | StrictStr  # strict: JSON `true` must not become 1

MAX_TOURNAMENT_LINES = 50
MAX_EXPECTED_PLAYERS = 10_000
MAX_CHARGE_USERS = 500


def _blank_to_none(value):
    return None if isinstance(value, str) and not value.strip() else value


class TournamentLineIn(BaseModel):
    # Omitted for a new line (the server assigns `ftl_<hex>`); an existing line sends its id back so it stays
    # stable (expenses point at it through `tournament_line_id`).
    id: str | None = Field(default=None, max_length=MAX_NAME)
    name: str = Field(max_length=MAX_NAME)
    category: str  # one of finance_constants.EXPENSE_CATEGORIES
    amount: Money  # > 0, at most 2 decimals; per player when `per_player`
    per_player: StrictBool = False
    notes: str | None = Field(default=None, max_length=MAX_TEXT)


class CreateFinanceTournament(BaseModel):
    name: str = Field(max_length=MAX_NAME)
    # Optional category (workspace of this club) the tournament is filed under: a label, never an access check.
    workspace_id: str | None = Field(default=None, max_length=MAX_NAME)
    start_date: str | None = None  # YYYY-MM-DD
    end_date: str | None = None  # YYYY-MM-DD, not before start_date
    status: str = "planeado"  # planeado | en_curso | cerrado
    expected_players: StrictInt = 0
    price_per_player: Money = 0  # what each player is charged; 0 = the club pays everything
    lines: list[TournamentLineIn] = Field(default_factory=list, max_length=MAX_TOURNAMENT_LINES)
    notes: str | None = Field(default=None, max_length=MAX_TEXT)

    _blank = field_validator("workspace_id", "start_date", "end_date", mode="before")(_blank_to_none)


class UpdateFinanceTournament(BaseModel):
    """Absent fields keep their stored value; `lines` (when sent) replaces every line. `revision` is the one the
    GET returned: a different stored revision => 409 (another admin saved meanwhile)."""

    revision: StrictInt
    name: str | None = Field(default=None, max_length=MAX_NAME)
    workspace_id: str | None = Field(default=None, max_length=MAX_NAME)  # null / blank = no category
    start_date: str | None = None  # null / blank = clear
    end_date: str | None = None
    status: str | None = None
    expected_players: StrictInt | None = None
    price_per_player: Money | None = None
    lines: list[TournamentLineIn] | None = Field(default=None, max_length=MAX_TOURNAMENT_LINES)
    notes: str | None = Field(default=None, max_length=MAX_TEXT)

    _blank = field_validator("workspace_id", "start_date", "end_date", mode="before")(_blank_to_none)


class FinanceTournamentChargesIn(BaseModel):
    """POST /finance-tournaments/{id}/charges: one payment request per chosen user (price per player)."""

    user_ids: list[str] = Field(min_length=1, max_length=MAX_CHARGE_USERS)
    due_date: str  # YYYY-MM-DD; stored as the end of that day
    # Category (workspace of this club) the payment requests are filed under; default = the tournament's.
    workspace_id: str | None = Field(default=None, max_length=MAX_NAME)
    # snake_case like the rest of finance; the payment requests' camelCase spelling is accepted too
    allow_installments: StrictBool = Field(
        default=False, validation_alias=AliasChoices("allow_installments", "allowInstallments"))
    max_installments: StrictInt | None = Field(
        default=None, validation_alias=AliasChoices("max_installments", "maxInstallments"))

    _blank = field_validator("workspace_id", mode="before")(_blank_to_none)

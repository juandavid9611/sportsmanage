"""Incomes (ingresos) of the club: money that enters a bank account outside of the payment requests (sponsorships,
donations, raffles, events, interest...). Wire casing is snake_case like the rest of the finance module.

Money fields are accepted as int/float/str and validated with `core.finance_money.parse_money` in the service.
"""
from pydantic import BaseModel, Field, StrictFloat, StrictInt, StrictStr, field_validator

from api.schemas.finance_constants import MAX_NAME, MAX_TEXT

Money = StrictInt | StrictFloat | StrictStr  # strict: JSON `true` must not become 1


def _blank_to_none(value):
    return None if isinstance(value, str) and not value.strip() else value


class CreateIncome(BaseModel):
    date: str  # YYYY-MM-DD
    amount: Money  # > 0, at most 2 decimals
    bank_account_id: str = Field(min_length=1, max_length=MAX_NAME)  # the account the money entered
    category: str  # one of finance_constants.INCOME_CATEGORIES
    detail: str = Field(min_length=1, max_length=MAX_TEXT)
    # Optional category (workspace) of the club the income belongs to: a label, never an access check.
    workspace_id: str | None = Field(default=None, max_length=MAX_NAME)

    _blank = field_validator("workspace_id", mode="before")(_blank_to_none)


class UpdateIncome(BaseModel):
    """Absent fields keep their value; `workspace_id` null/blank = no club category."""

    date: str | None = None
    amount: Money | None = None
    bank_account_id: str | None = Field(default=None, max_length=MAX_NAME)
    category: str | None = None
    detail: str | None = Field(default=None, max_length=MAX_TEXT)
    workspace_id: str | None = Field(default=None, max_length=MAX_NAME)

    _blank = field_validator("workspace_id", mode="before")(_blank_to_none)


class VoidIncome(BaseModel):
    reason: str = Field(default="", max_length=MAX_TEXT)

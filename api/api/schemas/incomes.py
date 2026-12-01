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
    # Club category (workspace) the income belongs to, never an access check; absent = the bank account's.
    workspace_id: str | None = Field(default=None, max_length=MAX_NAME)
    # One key per form the client opens (8-64 of [A-Za-z0-9_-]): a retried POST (double click, timeout) returns the
    # income already stored instead of counting the money twice.
    idempotency_key: str | None = None

    _blank = field_validator("workspace_id", mode="before")(_blank_to_none)


class UpdateIncome(BaseModel):
    """Absent fields keep their value (an explicit null on amount/date/category/detail/account is a 422);
    `workspace_id` null/blank = the category of its bank account.

    `expected_version` (the `version` the client read) makes the edit fail with 409 when someone else changed the
    income since. Without it the edit still cannot overwrite a change made between this request's read and write.
    """

    date: str | None = None
    amount: Money | None = None
    bank_account_id: str | None = Field(default=None, max_length=MAX_NAME)
    category: str | None = None
    detail: str | None = Field(default=None, max_length=MAX_TEXT)
    workspace_id: str | None = Field(default=None, max_length=MAX_NAME)
    expected_version: str | None = Field(default=None, max_length=64)

    _blank = field_validator("workspace_id", mode="before")(_blank_to_none)


class VoidIncome(BaseModel):
    reason: str = Field(default="", max_length=MAX_TEXT)

"""Expenses. Wire casing is snake_case (jmanage-web#175 / #191).

`status`, `paid_amount`, `requested_by` and `approved_*` are NOT writable: unknown body fields are ignored.

`account_id` (create / update) is OPTIONAL and means the BANK account the money is planned to leave from.
It is validated like in `mark-paid` and stored while the expense has no payments; a blank value counts as
"not sent" (old clients). `mark-paid` may still use another account and then stores the last payment's one.
"""
from pydantic import BaseModel, Field, StrictFloat, StrictInt, StrictStr, field_validator

from api.schemas.finance_constants import MAX_FILE_NAME, MAX_NAME, MAX_TEXT

Money = StrictInt | StrictFloat | StrictStr  # strict: JSON `true` must not become 1


def _blank_to_none(value):
    """Old clients may send `account_id: ""` for "no account": that is the same as not sending it."""
    return None if isinstance(value, str) and not value.strip() else value


class CreateExpense(BaseModel):
    team: str
    category: str
    subcategory: str = Field(default="", max_length=MAX_NAME)
    detail: str = Field(min_length=1, max_length=500)
    beneficiary_name: str = Field(default="", max_length=MAX_NAME)
    expense_date: str  # YYYY-MM-DD
    total_amount: Money
    budget_item_id: str | None = None
    budget_quantity: StrictInt | None = None
    # Planned bank account of payment (optional). Validated like `MarkPaid.account_id`.
    account_id: str | None = Field(default=None, max_length=MAX_NAME)
    # Attachments of the expense itself (quote, invoice): bare file names from /generate-presigned-urls.
    proof_images: list[str] = Field(default_factory=list, max_length=10)
    # Optional finance tournament (Finanzas > Torneos) of this club the expense belongs to, and one of its cost
    # lines (requires the tournament). 422 when the tournament is not of this club or the line is not one of its lines.
    tournament_id: str | None = Field(default=None, max_length=MAX_NAME)
    tournament_line_id: str | None = Field(default=None, max_length=MAX_NAME)

    _account_blank = field_validator("account_id", mode="before")(_blank_to_none)
    _tournament_blank = field_validator("tournament_id", "tournament_line_id", mode="before")(_blank_to_none)


class UpdateExpense(BaseModel):
    """Partial update: only the fields present in the body change."""

    team: str | None = None
    category: str | None = None
    subcategory: str | None = Field(default=None, max_length=MAX_NAME)
    detail: str | None = Field(default=None, min_length=1, max_length=500)
    beneficiary_name: str | None = Field(default=None, max_length=MAX_NAME)
    expense_date: str | None = None
    total_amount: Money | None = None
    budget_item_id: str | None = None
    budget_quantity: StrictInt | None = None
    # Planned bank account of payment; sending null / blank clears it (only while there are no payments).
    account_id: str | None = Field(default=None, max_length=MAX_NAME)
    # The edit form sends back what the detail returned (our own URLs) plus new file names.
    proof_images: list[str] | None = Field(default=None, max_length=10)
    # Category (workspace of this club) to move the expense to; null / blank / absent = keep it where it is.
    workspace_id: str | None = Field(default=None, max_length=MAX_NAME)
    # Finance tournament / cost line: absent = keep; null or blank = unlink. Changing the tournament without
    # sending the line clears the line. A label: it never sends an approved expense back to "pendiente".
    tournament_id: str | None = Field(default=None, max_length=MAX_NAME)
    tournament_line_id: str | None = Field(default=None, max_length=MAX_NAME)

    _account_blank = field_validator("account_id", mode="before")(_blank_to_none)
    _tournament_blank = field_validator("tournament_id", "tournament_line_id", mode="before")(_blank_to_none)
    _workspace_blank = field_validator("workspace_id", mode="before")(_blank_to_none)


class RejectExpense(BaseModel):
    reason: str = Field(min_length=1, max_length=MAX_TEXT)


class MarkPaid(BaseModel):
    amount: Money | None = None
    account_id: str  # the BANK account the money leaves from
    paid_at: str  # YYYY-MM-DD
    file_names: list[str] = Field(default_factory=list, max_length=10)
    idempotency_key: str | None = None


class ExpenseFileSpec(BaseModel):
    file_name: str = Field(max_length=MAX_FILE_NAME)
    content_type: str

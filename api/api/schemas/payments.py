from decimal import Decimal
from enum import Enum
from pydantic import AliasChoices, BaseModel, Field


class PaymentRequestStatus(str, Enum):
    PAID = "paid"
    PENDING = "pending"
    OVERDUE = "overdue"
    CANCELED = "canceled"
    APPROVAL_PENDING = "approval_pending"
    PARTIAL = "partial"

class BulkPutPaymentRequest(BaseModel):
    id: str | None = None
    status: PaymentRequestStatus | None = None
    createDate: str
    dueDate: str
    concept: str
    description: str
    category: str
    group: str
    paymentRequestTo: list[dict]
    isVerified: bool | None = None
    userPrice: Decimal
    overduePrice: Decimal | None = None
    orderId: str | None = None
    reference: str | None = None
    allowInstallments: bool | None = None
    maxInstallments: int | None = None
    # Bank account the money of this edit goes to when the admin marks the request paid (the invoice form
    # sends it as `account_id`; the contract name is camelCase). Ignored unless the status becomes paid.
    accountId: str | None = Field(default=None, validation_alias=AliasChoices("accountId", "account_id"))
    # Optional link to a finance tournament (Finanzas > Torneos) of the same account (counts as its income). It is
    # validated (422 when the tournament does not exist in the account). On PUT: absent/null = keep, "" = unlink.
    tournamentId: str | None = Field(
        default=None, max_length=120, validation_alias=AliasChoices("tournamentId", "tournament_id"))


class SubmitPaymentRequest(BaseModel):
    """Body of POST /payment_requests/{id}/submit_payment (camelCase like the rest of the payment fields)."""
    amount: Decimal | None = None  # deprecated and ignored: the player does not set amounts, the admin does on review
    fileNames: list[str]
    accountId: str | None = None


class ReviewPaymentRequest(BaseModel):
    """Body of POST /payment_requests/{id}/review_payment."""
    submissionId: str
    approve: bool
    accountId: str | None = None
    # What the player really paid, confirmed by the admin. Used when approving (ignored when rejecting).
    # Omitted: the amount of an old submission, or the remaining balance for a request without installments.
    amount: Decimal | None = None

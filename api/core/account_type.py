"""Account type helpers. Kept for existing callers; the logic lives in core.product."""

from typing import Any

from core.product import CLUB, DEFAULT_PRODUCT, account_product

DEFAULT_ACCOUNT_TYPE = DEFAULT_PRODUCT


def is_club(account: dict[str, Any] | None) -> bool:
    """True when the account is a club. A missing setting counts as club, like the web default."""
    return account_product(account) == CLUB

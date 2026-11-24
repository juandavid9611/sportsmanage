"""Account product helpers. Pure, so they can be unit-tested without importing auth."""

from typing import Any

CLUB = "club"
TOURNAMENT = "tournament"
PRODUCTS = (CLUB, TOURNAMENT)
DEFAULT_PRODUCT = CLUB


def account_product(account: dict[str, Any] | None) -> str:
    """The product of an account.

    The stored top-level `product` wins. Accounts created before it existed fall back to
    `settings.account_type`, and a missing value counts as club (the web default). An unknown value is
    returned as is, so a caller can reject it instead of silently treating it as a club.
    """
    account = account or {}
    product = account.get("product")
    if product:
        return product
    settings = account.get("settings") or {}
    return settings.get("account_type") or DEFAULT_PRODUCT


def product_backfill_updates(
    accounts: list[dict[str, Any]],
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """`(updates, skipped)` for the backfill of the top-level `product`.

    `updates` are `(account_id, product)` for accounts that have no `product` yet. Accounts whose legacy
    value is not a known product are returned in `skipped` so a human decides, never guessed.
    """
    updates: list[tuple[str, str]] = []
    skipped: list[tuple[str, str]] = []
    for account in accounts:
        if account.get("product"):
            continue
        product = account_product(account)
        if product in PRODUCTS:
            updates.append((account["id"], product))
        else:
            skipped.append((account["id"], product))
    return updates, skipped


def product_backfill_plan(
    accounts: list[dict[str, Any]],
) -> tuple[list[tuple[str, str]], list[tuple[str, str]], list[tuple[str, str]]]:
    """`(explicit, defaulted, skipped)` for the backfill of the top-level `product`.

    Only accounts without a `product` appear. `explicit` have a known `settings.account_type`. `defaulted`
    have none and would be guessed as club, so a human should review them. `skipped` have an unknown value.
    All entries are `(account_id, product)`, in input order.
    """
    explicit: list[tuple[str, str]] = []
    defaulted: list[tuple[str, str]] = []
    skipped: list[tuple[str, str]] = []
    for account in accounts:
        if account.get("product"):
            continue
        legacy = (account.get("settings") or {}).get("account_type")
        product = account_product(account)
        if not legacy:
            defaulted.append((account["id"], product))
        elif product in PRODUCTS:
            explicit.append((account["id"], product))
        else:
            skipped.append((account["id"], product))
    return explicit, defaulted, skipped

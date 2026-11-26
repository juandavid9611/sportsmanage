"""The shop switch: the shop is closed to non-admins unless SHOP_OPEN=true.

Closed is the default on purpose: a missing or wiped env var keeps the shop closed instead of reopening it. Admins
always pass so they can review products and combos. Read on every check: an env change on the Lambda applies to the
next request."""
import os

from fastapi import Depends, HTTPException

from auth import get_account_role

CLOSED_DETAIL = "La tienda está cerrada por ahora."


def shop_open() -> bool:
    return os.environ.get("SHOP_OPEN", "").strip().lower() == "true"


def require_shop_open(role: str = Depends(get_account_role)) -> None:
    """403 for non-admins while the shop is closed; use as a route dependency."""
    if role != "admin" and not shop_open():
        raise HTTPException(status_code=403, detail=CLOSED_DETAIL)

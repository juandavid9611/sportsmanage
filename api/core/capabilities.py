"""Capabilities: what a user may do on an account, derived from the account's product and the user's memberships.

Pure, so it can be tested without FastAPI. Roles are never checked directly by new code; they are mapped here.
Memberships are the only source (never JWT claims), and "role" here is the per-workspace membership role.
"""

from typing import Any, Iterable

from core.product import CLUB

FINANCE_MANAGE = "finance:manage"


def is_active_workspace_admin(membership: dict[str, Any], account_id: str) -> bool:
    return (
        membership.get("role") == "admin"
        and membership.get("status", "active") == "active"
        and bool(membership.get("workspace_id"))
        # the membership queries are already scoped by account; old rows may lack the ACCOUNT_ID attribute
        and membership.get("account_id") in (None, account_id)
    )


def capabilities_for(product: str, memberships: Iterable[dict[str, Any]], account_id: str) -> frozenset[str]:
    """Finance is club-wide (Daniel, 2026-11-18): an active admin of at least one workspace of a club account
    manages every bank account, expense and budget item of that account."""
    capabilities: set[str] = set()
    if product == CLUB and any(is_active_workspace_admin(m, account_id) for m in memberships):
        capabilities.add(FINANCE_MANAGE)
    return frozenset(capabilities)

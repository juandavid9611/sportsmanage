"""Authorisation helpers shared by the finance flows.

Finances belong to the CLUB, not to one category (Daniel, 2026-11-18): any user who is an ACTIVE admin of at least
one workspace (category) of a club account sees and manages every bank account, expense and budget item of that
account, whatever category they are standing in. Memberships are read from DynamoDB (never from JWT claims).

Each finance row still stores the `workspace_id` where it was created; it is only a label / optional filter now.
"""
from typing import Any

from fastapi import HTTPException
from starlette.status import HTTP_403_FORBIDDEN


def _active_admin(m: dict[str, Any], account_id: str) -> bool:
    return (
        m.get("role") == "admin"
        and m.get("status", "active") == "active"
        and bool(m.get("workspace_id"))
        # the membership queries are already scoped by account; old rows may lack the ACCOUNT_ID attribute
        and m.get("account_id") in (None, account_id)
    )


def is_club_finance_admin(membership_service, user_id: str, account_id: str) -> bool:
    """True when the user is an active admin of at least one workspace of the account."""
    if not user_id:
        return False
    return any(
        _active_admin(m, account_id) for m in membership_service.get_user_account_memberships(user_id, account_id)
    )


def require_club_finance_admin(membership_service, user_id: str, account_id: str) -> None:
    if not is_club_finance_admin(membership_service, user_id, account_id):
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail="Finance is only available to admins of at least one category of the club.",
        )


def club_admin_ids(membership_service, account_id: str) -> set[str]:
    """Union of the active admins of every workspace of the account (used by "another admin must approve")."""
    return {
        m["user_id"]
        for m in membership_service.list_account_memberships(account_id)
        if m.get("user_id") and _active_admin(m, account_id)
    }


def is_club_workspace(workspaces, workspace_id: str | None, account_id: str) -> bool:
    """The workspace exists and belongs to the account (tenant check through `WorkspaceRepo.get`)."""
    return bool(workspace_id) and workspaces.get(workspace_id, account_id) is not None


def require_account_workspace_access(
    membership_service, *, user_id: str, account_id: str, request_workspace_id: str | None, bank_account: dict
) -> None:
    """Using a bank account of the club (any category) only needs club finance admin.

    Before 2026-11-18 a bank account of ANOTHER workspace also required being admin of that workspace (the
    "cross-workspace rule"). Finance is club-wide now: the bank account only has to belong to the same tenant (the
    callers load it with `get(id, account_id)`), and the caller must be admin of some category of the club. Payment
    requests keep their per-category checkers, so a category admin can credit an abono to any club account.
    `request_workspace_id` is kept for the callers' signature; it no longer changes the decision.
    """
    require_club_finance_admin(membership_service, user_id, account_id)

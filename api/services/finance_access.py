"""Authorisation helpers shared by the finance flows.

Finances belong to the CLUB, not to one category (Daniel, 2026-11-18): any user who is an ACTIVE admin of at least
one workspace (category) of a club account sees and manages every bank account, expense and budget item of that
account, whatever category they are standing in. Memberships are read from DynamoDB (never from JWT claims).

Each finance row still stores the `workspace_id` where it was created; it is only a label / optional filter now.
"""
from fastapi import HTTPException
from starlette.status import HTTP_403_FORBIDDEN

from core.capabilities import FINANCE_MANAGE, capabilities_for
from core.product import CLUB


def is_club_finance_admin(membership_service, user_id: str, account_id: str) -> bool:
    """True when the user is an active admin of at least one workspace of the account."""
    if not user_id:
        return False
    memberships = membership_service.get_user_account_memberships(user_id, account_id)
    return FINANCE_MANAGE in capabilities_for(CLUB, memberships, account_id)


def require_club_finance_admin(membership_service, user_id: str, account_id: str) -> None:
    if not is_club_finance_admin(membership_service, user_id, account_id):
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail="Finance is only available to admins of at least one category of the club.",
        )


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

"""Read side of the shop jersey numbers: which of 0..99 a buyer can choose in a workspace (rules in
core/jersey_numbers.py; the claims are written by the order flow, see OrderRepo)."""
from typing import List

from core.jersey_numbers import JerseyNumberError, board
from repositories.jersey_claims_ddb import JerseyClaimRepo
from services.membership_service import MembershipService
from services.order_rules import ShopError


class JerseyNumberService:
    def __init__(self, repo: JerseyClaimRepo, membership_svc: MembershipService):
        self.repo = repo
        self.membership_svc = membership_svc

    def numbers(self, account_id: str, workspace_id: str, user_id: str) -> List[dict]:
        """`[{number, status}]` for 0..99 (free, taken, reserved, mine) for an ACTIVE member of the workspace.
        Never says whose a taken or reserved number is. One BatchGetItem of the 100 known keys."""
        if not workspace_id or not self.membership_svc.is_active_member(user_id, account_id, workspace_id):
            raise ShopError("forbidden", "No tienes acceso a este workspace")
        try:
            claims = self.repo.list_workspace(account_id, workspace_id)
        except JerseyNumberError as exc:  # an id with '#' cannot be a key part
            raise ShopError("invalid", str(exc)) from None
        return board(claims, account_id, workspace_id, user_id)

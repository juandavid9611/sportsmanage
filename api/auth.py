import logging
import os

import requests
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Header, Query, Request
from starlette.status import HTTP_403_FORBIDDEN, HTTP_401_UNAUTHORIZED
from typing import Optional

from JWTBearer import JWKS, JWTBearer, JWTAuthorizationCredentials

load_dotenv()

jwks = JWKS.parse_obj(
    requests.get(
        f"https://cognito-idp.us-west-2.amazonaws.com/{os.environ.get('USER_POOL_ID')}/.well-known/jwks.json",
        headers={"x-api-key": os.environ.get("USER_POOL_API_CLIENT_ID")},
    ).json()
)

auth = JWTBearer(jwks)

async def get_current_user(
    credentials: JWTAuthorizationCredentials = Depends(auth)
) -> dict:
    try:
        return credentials.claims
    except KeyError:
        raise HTTPException(status_code=HTTP_403_FORBIDDEN, detail="Username missing")

from di import get_account_service, get_membership_service
from core.capabilities import FINANCE_MANAGE, capabilities_for
from core.product import CLUB, PRODUCTS, account_product
from services.account_service import AccountService
from services.membership_service import MembershipService
from utils.slack_alerts import alert_with_stack

logger = logging.getLogger(__name__)

async def get_user_accounts(
    credentials: JWTAuthorizationCredentials = Depends(auth),
    membership_service: MembershipService = Depends(get_membership_service)
) -> dict:
    """Extract account membership from DynamoDB (Real-time lookup)
    
    Instead of relying on potentially stale JWT claims, we query the 
    Memberships table directly using the user's 'sub' from the token.
    
    Returns:
        dict with keys:
            - account_ids: list of account IDs user belongs to
            - accounts_roles: dict mapping account_id to role
            - user_id: user's ID from token
    """
    user_id = credentials.claims.get('sub')
    if not user_id:
        raise HTTPException(status_code=HTTP_403_FORBIDDEN, detail="No user ID in token")
    
    memberships = membership_service.get_user_memberships(user_id)
    
    if not memberships:
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN, 
            detail="No account memberships found"
        )
    
    # Transform list of memberships to expected format
    account_ids = [m["account_id"] for m in memberships]
    accounts_roles = {m["account_id"]: m["role"] for m in memberships}
    
    return {
        'account_ids': account_ids,
        'accounts_roles': accounts_roles,
        'user_id': user_id
    }

async def get_account_id(
    x_account_id: Optional[str] = Header(None, alias="X-Account-Id"),
    account_id: Optional[str] = Query(None),
    user_accounts: dict = Depends(get_user_accounts)
) -> str:
    """Extract and validate account_id from header or query param
    
    Priority:
        1. X-Account-Id header
        2. account_id query parameter
        3. First account in user's account_ids list
    
    Args:
        x_account_id: Account ID from X-Account-Id header
        account_id: Account ID from query parameter
        user_accounts: User's account membership info
        
    Returns:
        Validated account_id
        
    Raises:
        HTTPException: If user doesn't have access to requested account
    """
    # Prefer header, fallback to query param, then to first account
    requested_account = x_account_id or account_id or user_accounts['account_ids'][0]
    
    # Validate user has access to this account
    if requested_account not in user_accounts['account_ids']:
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail=f"User does not have access to account {requested_account}"
        )
    
    return requested_account

def get_account_role(
    account_id: str = Depends(get_account_id),
    user_accounts: dict = Depends(get_user_accounts)
) -> str:
    """Get user's role for the current account
    
    Args:
        account_id: Current account ID
        user_accounts: User's account membership info
        
    Returns:
        User's role for the account (defaults to 'user' if not found)
    """
    return user_accounts['accounts_roles'].get(account_id, 'user')

async def get_workspace_id(
    workspace_id: Optional[str] = Query(None)
) -> Optional[str]:
    """Extract workspace_id from query parameter
    
    Args:
        workspace_id: Workspace ID from query parameter
        
    Returns:
        Workspace ID if provided, None otherwise
    """
    return workspace_id

async def get_workspace_role(
    workspace_id: Optional[str] = Depends(get_workspace_id),
    user: dict = Depends(get_current_user),
    account_id: str = Depends(get_account_id),
    membership_service: MembershipService = Depends(get_membership_service)
) -> Optional[str]:
    """Get user's role in the specified workspace
    
    Args:
        workspace_id: Workspace ID from query parameter
        user: Current authenticated user
        account_id: Current account ID
        membership_service: Membership service for role lookup
        
    Returns:
        User's role in the workspace, or None if workspace_id not provided
        
    Raises:
        HTTPException: If workspace_id provided but user has no access
    """
    if not workspace_id:
        return None
    
    role = membership_service.get_user_role_in_workspace(
        user["sub"], 
        account_id, 
        workspace_id
    )
    
    if not role:
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail=f"User does not have access to workspace {workspace_id}"
        )
    
    return role

ROLE_HIERARCHY = {'admin': 3, 'coach': 2, 'user': 1}


def _meets_required_tier(actual_role: Optional[str], required_permissions: list[str]) -> bool:
    """Whether `actual_role` satisfies `required_permissions`.

    Two-stage check:
      1. Direct allowlist — if `actual_role` is named in `required_permissions`, allow.
         This is what lets non-hierarchical roles (e.g. `team_owner`) gate specific
         endpoints without granting access to anything else.
      2. Hierarchy fallback — for roles in ROLE_HIERARCHY, the minimum-ranked role in
         `required_permissions` defines the threshold; higher-ranked roles pass too.
    """
    if actual_role and actual_role in required_permissions:
        return True
    actual_tier = ROLE_HIERARCHY.get(actual_role or '', 0)
    required_tiers = [ROLE_HIERARCHY[r] for r in required_permissions if r in ROLE_HIERARCHY]
    if not required_tiers:
        return False
    return actual_tier >= min(required_tiers)


class PermissionChecker:
    """Check if user has required permissions for the current account"""

    def __init__(self, required_permissions: list[str]) -> None:
        self.required_permissions = required_permissions

    def __call__(
        self,
        account_role: str = Depends(get_account_role)
    ) -> bool:
        if not _meets_required_tier(account_role, self.required_permissions):
            raise HTTPException(
                status_code=HTTP_401_UNAUTHORIZED,
                detail='User does not have the required permissions for this account.'
            )
        return True

class RolesOrSelf(PermissionChecker):
    """`required_permissions` as PermissionChecker, plus `self_roles` that pass only when the path's `user_id` is
    the caller. Lets a partner user ("aliado") read its own user row at login without reading anybody else's."""

    def __init__(self, required_permissions: list[str], self_roles: list[str]) -> None:
        super().__init__(required_permissions)
        self.self_roles = list(self_roles)

    def __call__(
        self,
        user_id: str,
        account_role: str = Depends(get_account_role),
        user_accounts: dict = Depends(get_user_accounts),
    ) -> bool:
        if account_role in self.self_roles and user_id == user_accounts.get("user_id"):
            return True
        return super().__call__(account_role)


class RequireAnyAccountAdmin:
    def __call__(self, user_accounts: dict = Depends(get_user_accounts)) -> bool:
        if not any(role == 'admin' for role in user_accounts['accounts_roles'].values()):
            raise HTTPException(
                status_code=HTTP_401_UNAUTHORIZED,
                detail='Admin role required on at least one account.',
            )
        return True

class WorkspacePermissionChecker:
    """Check if user has required permissions for a specific workspace"""
    
    def __init__(self, required_permissions: list[str]) -> None:
        """
        Initialize workspace permission checker
        
        Args:
            required_permissions: List of roles allowed (e.g., ['admin'] or ['admin', 'user'])
        """
        self.required_permissions = required_permissions

    def __call__(
        self,
        workspace_role: Optional[str] = Depends(get_workspace_role),
        account_role: str = Depends(get_account_role)
    ) -> bool:
        """Validate user has required role for the workspace
        
        Account admins automatically bypass workspace-level checks.
        
        Args:
            workspace_role: User's role in the workspace (None if no workspace_id provided)
            account_role: User's role for the account
            
        Returns:
            True if user has required permissions
            
        Raises:
            HTTPException: If user doesn't have required permissions
        """
        # Account admins bypass workspace checks
        # if account_role == 'admin':
        #     return True

        if not workspace_role:
            raise HTTPException(
                status_code=HTTP_403_FORBIDDEN,
                detail='User does not have access to this workspace.'
            )

        if not _meets_required_tier(workspace_role, self.required_permissions):
            raise HTTPException(
                status_code=HTTP_403_FORBIDDEN,
                detail=f'Workspace {self.required_permissions[0]} permission required.'
            )

        return True


_PRODUCT_ALERT_SUPPRESS_SEC = 3600


def _safe_alert(title: str, detail_fields: dict, suppress_sec: int = _PRODUCT_ALERT_SUPPRESS_SEC) -> None:
    """Best-effort Slack notice. Never raises, so it can never change the outcome of a request."""
    try:
        alert_with_stack(
            title=title, detail_fields=detail_fields, stack="", level="warning", suppress_sec=suppress_sec
        )
    except Exception:
        logger.warning("product guard Slack alert failed", exc_info=True)


def product_enforcement() -> str:
    """'enforce' (the default) answers 403 to a request that reaches the other product's route; 'warn' logs it
    and lets it through. Only the router-level guards (soft) honour this switch; ClubAccountChecker always enforces.
    Unset or empty means 'enforce'; 'warn' (any case) is the explicit way back. Any other non-empty value fails
    closed to 'enforce' and is reported loudly (log + Slack)."""
    raw = os.environ.get("PRODUCT_ENFORCEMENT", "").strip().lower()
    if raw == "warn":
        return "warn"
    if raw and raw != "enforce":
        logger.warning("PRODUCT_ENFORCEMENT has an unknown value %r; running in enforce mode", raw)
        _safe_alert("PRODUCT_ENFORCEMENT has an unknown value", {"value": raw, "effective_mode": "enforce"})
    return "enforce"


def _alert_product(outcome: str, account_id: str, actual: str, expected: str, mode: str, request) -> None:
    """Slack notice about a product mismatch. Uses the route template (e.g. /events/{event_id}) when known so
    ids do not defeat the suppression window. Never raises."""
    try:
        if request is not None:
            route_obj = request.scope.get("route")
            route = getattr(route_obj, "path", None) or request.url.path
            method = request.method
        else:
            route, method = "-", "-"
    except Exception:
        route, method = "-", "-"
    _safe_alert(
        f"Product guard: {outcome}",
        {
            "account_id": account_id,
            "account_product": actual,
            "route_needs": expected,
            "method": method,
            "route": route,
            "mode": mode,
        },
    )


class RequireProduct:
    """Allow the request only when the current account runs `product` (club or tournament).

    `soft=True` is for the router-level guards added in app.py: a mismatch is answered 403 unless
    PRODUCT_ENFORCEMENT=warn, which logs it and lets it through. A missing account is always 403."""

    def __init__(self, product: str, *, soft: bool = False) -> None:
        self.product = product
        self.soft = soft

    def __call__(
        self,
        account_id: str = Depends(get_account_id),
        account_svc: AccountService = Depends(get_account_service),
        request: Request = None,
    ) -> bool:
        account = account_svc.get(account_id)
        if account is None:
            _alert_product("blocked (account not found)", account_id, "missing", self.product, product_enforcement(), request)
        else:
            actual = account_product(account)
            if actual == self.product:
                return True
            mode = product_enforcement()
            if self.soft and actual in PRODUCTS and mode == "warn":
                route = f"{request.method} {request.url.path}" if request is not None else "-"
                logger.warning(
                    "product mismatch: account %s is %r, the route needs %r (%s)", account_id, actual, self.product, route
                )
                _alert_product("allowed (warn mode)", account_id, actual, self.product, mode, request)
                return True
            _alert_product("blocked", account_id, actual, self.product, mode, request)
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail=f'This feature is only available for {self.product} accounts.',
        )


class ClubAccountChecker(RequireProduct):
    """Allow the request only when the current account is a club (not a tournament account)."""

    def __init__(self) -> None:
        super().__init__(CLUB)


class RequireCapability:
    """403 unless the account runs `product` and the caller holds `capability` on it (memberships read from
    DynamoDB, never from the JWT). There is no account-admin bypass."""

    def __init__(self, capability: str, product: str, missing_detail: str) -> None:
        self.capability = capability
        self.product = product
        self.missing_detail = missing_detail

    def __call__(
        self,
        account_id: str = Depends(get_account_id),
        user: dict = Depends(get_current_user),
        account_svc: AccountService = Depends(get_account_service),
        membership_service: MembershipService = Depends(get_membership_service),
    ) -> bool:
        account = account_svc.get(account_id)
        if account is None or account_product(account) != self.product:
            raise HTTPException(
                status_code=HTTP_403_FORBIDDEN,
                detail=f'This feature is only available for {self.product} accounts.',
            )
        user_id = user.get("sub")
        memberships = membership_service.get_user_account_memberships(user_id, account_id) if user_id else []
        if self.capability not in capabilities_for(self.product, memberships, account_id):
            raise HTTPException(status_code=HTTP_403_FORBIDDEN, detail=self.missing_detail)
        return True


class ClubFinanceAdminChecker(RequireCapability):
    """Finance is club-wide (Daniel, 2026-11-18): the account must be a club AND the caller an active admin of at
    least one workspace (category) of it. The `workspace_id` query parameter is not used for access."""

    def __init__(self) -> None:
        super().__init__(
            FINANCE_MANAGE,
            CLUB,
            "Finance is only available to admins of at least one category of the club.",
        )

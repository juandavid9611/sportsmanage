"""Pillar insights: role-scoped cards (competitive, training). Read-only."""
from fastapi import APIRouter, Depends, HTTPException, Query

from auth import PermissionChecker, get_account_id, get_current_user
from core.insights import ScopeError
from di import get_insights_service
from services.insights_service import InsightsService, UnknownPillar

router = APIRouter(prefix="/insights", tags=["insights"])
# Admin, coach and user pass the gate (team_owner gets 401); the real scope is decided by memberships inside the service.
ALL_ROLES = PermissionChecker(required_permissions=["admin", "coach", "user"])


@router.get("/{pillar}", dependencies=[Depends(ALL_ROLES)])
async def get_insights(
    pillar: str,
    workspace_id: str | None = Query(None),
    days: int = Query(90, ge=7, le=365),
    user: dict = Depends(get_current_user),
    account_id: str = Depends(get_account_id),
    svc: InsightsService | None = Depends(get_insights_service),
):
    if svc is None:
        raise HTTPException(status_code=503, detail="Insights are not available: Participation is not configured.")
    try:
        return svc.get(pillar, user_id=user["sub"], account_id=account_id, workspace_id=workspace_id, days=days)
    except UnknownPillar:
        raise HTTPException(status_code=404, detail="Unknown pillar.")
    except ScopeError:
        raise HTTPException(status_code=403, detail="You do not have access to that scope.")

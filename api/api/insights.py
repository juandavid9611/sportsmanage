"""Pillar insights: role-scoped cards (competitive, training, financial). Read-only."""
import logging
import traceback

from fastapi import APIRouter, Depends, HTTPException, Query

from auth import PermissionChecker, get_account_id, get_current_user
from core.finance_month import MONTH_PATTERN
from core.insights import ScopeError
from di import get_financial_insights_service, get_insights_service
from services.financial_insights_service import FinancialInsightsService
from services.insights_service import InsightsService, UnknownPillar

router = APIRouter(prefix="/insights", tags=["insights"])
# Admin, coach and user pass the gate (team_owner gets 401); the real scope is decided by memberships inside the service.
ALL_ROLES = PermissionChecker(required_permissions=["admin", "coach", "user"])
SCOPE_DENIED = "You do not have access to that scope."
logger = logging.getLogger(__name__)


@router.get("/{pillar}", dependencies=[Depends(ALL_ROLES)])
async def get_insights(
    pillar: str,
    workspace_id: str | None = Query(None),
    days: int = Query(90, ge=7, le=365),
    period: str | None = Query(None, pattern=MONTH_PATTERN, description="financial only: YYYY-MM (default: this month)"),
    user: dict = Depends(get_current_user),
    account_id: str = Depends(get_account_id),
    svc: InsightsService | None = Depends(get_insights_service),
    fin: FinancialInsightsService | None = Depends(get_financial_insights_service),
):
    if pillar == "financial":
        # Its own service: does not depend on Participation. `period` is validated above (422 by the pattern);
        # `days` is still validated but ignored.
        if fin is None:
            raise HTTPException(status_code=503, detail="Financial insights are not available.")
        try:
            return fin.get(user_id=user["sub"], account_id=account_id, workspace_id=workspace_id, period=period)
        except ScopeError:
            raise HTTPException(status_code=403, detail=SCOPE_DENIED)
        except Exception as exc:  # noqa: BLE001 - a 500 whose log carries the frames, never the message (may hold data)
            logger.error("financial insights failed: %s\n%s", type(exc).__name__,
                         "".join(traceback.format_tb(exc.__traceback__)))
            raise HTTPException(status_code=500, detail="Financial insights failed.") from None
    if svc is None:
        raise HTTPException(status_code=503, detail="Insights are not available: Participation is not configured.")
    try:
        return svc.get(pillar, user_id=user["sub"], account_id=account_id, workspace_id=workspace_id, days=days)
    except UnknownPillar:
        raise HTTPException(status_code=404, detail="Unknown pillar.")
    except ScopeError:
        raise HTTPException(status_code=403, detail=SCOPE_DENIED)

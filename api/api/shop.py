"""Shop reads that are not a product or an order: the jersey numbers of a workspace."""
from fastapi import APIRouter, Depends, HTTPException, Query

from api.schemas.shop import JerseyNumbersOut
from auth import PermissionChecker, get_account_id, get_current_user
from di import get_jersey_number_service
from services.jersey_number_service import JerseyNumberService
from services.order_rules import ShopError

router = APIRouter(prefix="/shop", tags=["shop"])

_STATUS_BY_KIND = {"invalid": 400, "forbidden": 403}


@router.get(
    "/jersey-numbers",
    response_model=JerseyNumbersOut,
    dependencies=[Depends(PermissionChecker(required_permissions=["admin", "user"]))],
)
async def list_jersey_numbers(
    workspace_id: str = Query(..., min_length=1),
    user: dict = Depends(get_current_user),
    account_id: str = Depends(get_account_id),
    svc: JerseyNumberService = Depends(get_jersey_number_service),
):
    """0..99 with `free`, `taken`, `reserved` or `mine` for the caller, an active member of the workspace."""
    try:
        numbers = svc.numbers(account_id, workspace_id, user["sub"])
    except ShopError as e:
        raise HTTPException(status_code=_STATUS_BY_KIND.get(e.kind, 400), detail=e.message)
    return {"workspace_id": workspace_id, "numbers": numbers}

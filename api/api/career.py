"""/career: a person's sporting career in the club (tournaments, matches, minutes, goals; and as a coach, the
matches they directed and their record). Read-only, club accounts only.

`GET /career/me` is the caller's own; `GET /career/{user_id}` is open to an admin of the account and to a coach of a
workspace the person belongs (or belonged) to (403 otherwise)."""
from fastapi import APIRouter, Depends, HTTPException

from auth import PermissionChecker, get_account_id, get_current_user
from di import get_career_service
from services.career_service import CareerAccessDenied, CareerService

router = APIRouter(prefix="/career", tags=["career"])
# Every club role passes the gate; who sees whom is decided by memberships inside the service.
ALL_ROLES = PermissionChecker(required_permissions=["admin", "coach", "user"])


@router.get("/{user_id}", dependencies=[Depends(ALL_ROLES)])
async def get_career(
    user_id: str,
    user: dict = Depends(get_current_user),
    account_id: str = Depends(get_account_id),
    svc: CareerService | None = Depends(get_career_service),
):
    if svc is None:
        raise HTTPException(status_code=503, detail="Career is not available: Participation is not configured.")
    viewer_id = user.get("sub", "")
    target_id = viewer_id if user_id == "me" else user_id
    try:
        return svc.get(target_id, viewer_id=viewer_id, account_id=account_id)
    except CareerAccessDenied:
        raise HTTPException(status_code=403, detail="You do not have access to this career.")

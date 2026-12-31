"""The partner's own portal ("Portal de aliados"). Only partner roles pass; each route then resolves the caller's
partner from PartnerUser and refuses one whose link with the current club is not active."""

from fastapi import APIRouter, Depends

from api.partners import _service, run
from api.schemas.partners import PartnerPortalMe
from auth import ClubAccountChecker, PermissionChecker, get_account_id, get_current_user
from core.partners import PARTNER_ROLES
from services.partner_service import PartnerService

PARTNER = PermissionChecker(required_permissions=sorted(PARTNER_ROLES))

router = APIRouter(
    prefix="/partner-portal",
    tags=["partner-portal"],
    dependencies=[Depends(ClubAccountChecker()), Depends(PARTNER)],
)


@router.get("/me", response_model=PartnerPortalMe)
def me(
    account_id: str = Depends(get_account_id),
    claims: dict = Depends(get_current_user),
    svc: PartnerService = Depends(_service),
):
    return run(lambda: svc.portal_me(claims.get("sub", ""), account_id))


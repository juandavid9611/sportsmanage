"""Partners ("aliados") as the club admin manages them: create, edit, activate/deactivate in the club, invite users.

Club accounts only (hard guard) and account admins only. Every service call is scoped to the current account: a
partner the club is not linked to answers 404.
"""

from fastapi import APIRouter, Depends, HTTPException

from api.schemas.partners import (
    PartnerCreate,
    PartnerInvite,
    PartnerLinkUpdate,
    PartnerOut,
    PartnerUpdate,
    PartnerUserStatus,
)
from auth import ClubAccountChecker, PermissionChecker, get_account_id, get_current_user
from core.partners import PartnerError
from di import get_partner_service
from repositories.partner_repo_ddb import PartnerConflict
from services.partner_service import PartnerService

ADMIN = PermissionChecker(required_permissions=["admin"])

router = APIRouter(
    prefix="/partners",
    tags=["partners"],
    dependencies=[Depends(ClubAccountChecker()), Depends(ADMIN)],
)

STATUS_BY_KIND = {"not_found": 404, "forbidden": 403, "conflict": 409, "invalid": 400}


def _service(svc: PartnerService | None = Depends(get_partner_service)) -> PartnerService:
    if svc is None:
        raise HTTPException(status_code=503, detail="Aliados no disponibles en este entorno")
    return svc


def run(fn):
    try:
        return fn()
    except PartnerError as exc:
        raise HTTPException(status_code=STATUS_BY_KIND.get(exc.kind, 400), detail=exc.message)
    except PartnerConflict:
        raise HTTPException(status_code=409, detail="El registro cambió mientras se guardaba; intenta de nuevo")


@router.get("", response_model=list[PartnerOut])
def list_partners(account_id: str = Depends(get_account_id), svc: PartnerService = Depends(_service)):
    return run(lambda: svc.list_for_account(account_id))


@router.post("", response_model=PartnerOut, status_code=201)
def create_partner(
    body: PartnerCreate,
    account_id: str = Depends(get_account_id),
    claims: dict = Depends(get_current_user),
    svc: PartnerService = Depends(_service),
):
    return run(lambda: svc.create(account_id, body.model_dump(), claims.get("sub", "")))


@router.get("/{partner_id}", response_model=PartnerOut)
def get_partner(partner_id: str, account_id: str = Depends(get_account_id), svc: PartnerService = Depends(_service)):
    return run(lambda: svc.get_for_account(account_id, partner_id))


@router.put("/{partner_id}", response_model=PartnerOut)
def update_partner(
    partner_id: str,
    body: PartnerUpdate,
    account_id: str = Depends(get_account_id),
    svc: PartnerService = Depends(_service),
):
    return run(lambda: svc.update(account_id, partner_id, body.model_dump(exclude_unset=True)))


@router.put("/{partner_id}/link", response_model=PartnerOut)
def set_link_status(
    partner_id: str,
    body: PartnerLinkUpdate,
    account_id: str = Depends(get_account_id),
    svc: PartnerService = Depends(_service),
):
    return run(lambda: svc.set_link_status(account_id, partner_id, body.status))


@router.post("/{partner_id}/invitations", response_model=PartnerOut)
def invite_user(
    partner_id: str,
    body: PartnerInvite,
    account_id: str = Depends(get_account_id),
    svc: PartnerService = Depends(_service),
):
    return run(lambda: svc.invite(account_id, partner_id, body.email))


@router.post("/{partner_id}/invitations/{invitation_id}/resend", response_model=PartnerOut)
def resend_invitation(
    partner_id: str,
    invitation_id: str,
    account_id: str = Depends(get_account_id),
    svc: PartnerService = Depends(_service),
):
    return run(lambda: svc.resend(account_id, partner_id, invitation_id))


@router.delete("/{partner_id}/invitations/{invitation_id}", response_model=PartnerOut)
def revoke_invitation(
    partner_id: str,
    invitation_id: str,
    account_id: str = Depends(get_account_id),
    svc: PartnerService = Depends(_service),
):
    return run(lambda: svc.revoke(account_id, partner_id, invitation_id))


@router.put("/{partner_id}/users/{user_id}/status", response_model=PartnerOut)
def set_user_status(
    partner_id: str,
    user_id: str,
    body: PartnerUserStatus,
    account_id: str = Depends(get_account_id),
    svc: PartnerService = Depends(_service),
):
    return run(lambda: svc.set_user_status(account_id, partner_id, user_id, body.active))

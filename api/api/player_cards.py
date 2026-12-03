"""Digital player card (carnet).

- GET  /player-cards/me          the signed-in member's card for the current account.
- POST /player-cards/me/rotate   new QR token; every previous QR stops verifying.
- GET  /public/player-cards/{account_id}/{user_id}/{token}
      unauthenticated check a sponsor runs after scanning the QR. Every reason not to
      answer is the same 404, and the body is an allowlist (see PlayerCardService). Both carry
      `Cache-Control: no-store` and `Referrer-Policy: no-referrer`; the token is redacted from the
      request logs (core.request_context.redact_path).
"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from auth import PermissionChecker, get_account_id, get_current_user
from di import get_player_card_service
from services.player_card_service import PlayerCardNotFound, PlayerCardService

router = APIRouter(prefix="/player-cards", tags=["player-cards"])
public_router = APIRouter(prefix="/public/player-cards", tags=["public"])

MEMBER = Depends(PermissionChecker(required_permissions=["admin", "user"]))

# A check is a point-in-time "active" claim: never cached, never leaking the URL (the token) as a Referer.
PUBLIC_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
# The member's own card carries the live token, RH and EPS: a shared phone or a proxy must not keep it.
PRIVATE_HEADERS = {"Cache-Control": "no-store"}
NOT_FOUND = {"detail": "Not found"}


@router.get("/me", dependencies=[MEMBER])
async def get_my_player_card(
    user: dict = Depends(get_current_user),
    account_id: str = Depends(get_account_id),
    svc: PlayerCardService = Depends(get_player_card_service),
):
    try:
        return JSONResponse(content=svc.get_my_card(user["sub"], account_id), headers=PRIVATE_HEADERS)
    except PlayerCardNotFound:
        raise HTTPException(status_code=404, detail="No tienes carnet en este club")


@router.post("/me/rotate", dependencies=[MEMBER])
async def rotate_my_player_card(
    user: dict = Depends(get_current_user),
    account_id: str = Depends(get_account_id),
    svc: PlayerCardService = Depends(get_player_card_service),
):
    try:
        return JSONResponse(content=svc.rotate_token(user["sub"], account_id), headers=PRIVATE_HEADERS)
    except PlayerCardNotFound:
        raise HTTPException(status_code=404, detail="No tienes carnet en este club")


@public_router.get("/{account_id}/{user_id}/{token}")
async def verify_player_card(
    account_id: str,
    user_id: str,
    token: str,
    svc: PlayerCardService = Depends(get_player_card_service),
):
    card = svc.verify(account_id, user_id, token)
    if card is None:
        return JSONResponse(status_code=404, content=NOT_FOUND, headers=PUBLIC_HEADERS)
    return JSONResponse(content=card, headers=PUBLIC_HEADERS)

"""Shared dependency of the partners' shop routers (portal side and club side)."""

from fastapi import Depends, HTTPException

from di import get_partner_shop_service
from services.partner_shop_service import PartnerShopService


def require_partner_shop(svc: PartnerShopService | None = Depends(get_partner_shop_service)) -> PartnerShopService:
    """503 until the partner shop tables exist in this environment."""
    if svc is None:
        raise HTTPException(status_code=503, detail="Tienda de aliados no disponible en este entorno")
    return svc

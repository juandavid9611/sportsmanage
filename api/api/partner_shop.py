"""The partners' shop as the club sees it ("Beneficios"): the catalog of every active commercial partner, order
requests, the member's own orders, and the admin's institutional view of all orders. Club accounts only."""

from typing import Optional

from fastapi import APIRouter, Depends, Query

from api.partner_shop_deps import require_partner_shop
from api.partners import run
from api.schemas.partners import CamelModel, CatalogPartnerOut, PartnerOrderIn, PartnerOrderOut
from api.schemas.products import ProductOut
from auth import ClubAccountChecker, PermissionChecker, get_account_id, get_current_user
from services.partner_shop_service import PartnerShopService

MEMBER = PermissionChecker(required_permissions=["user"])  # user, coach and admin (hierarchy); never a partner
ADMIN = PermissionChecker(required_permissions=["admin"])

router = APIRouter(prefix="/partner-shop", tags=["partner-shop"], dependencies=[Depends(ClubAccountChecker())])


class CatalogItemOut(CamelModel):
    partner_id: str
    partner_name: str
    product: ProductOut


@router.get("/partners", response_model=list[CatalogPartnerOut], dependencies=[Depends(MEMBER)])
def partners(account_id: str = Depends(get_account_id), shop: PartnerShopService = Depends(require_partner_shop)):
    return run(lambda: shop.catalog_partners(account_id))


@router.get("/products", response_model=list[CatalogItemOut], dependencies=[Depends(MEMBER)])
def products(partner_id: Optional[str] = Query(None, alias="partnerId"), account_id: str = Depends(get_account_id),
             shop: PartnerShopService = Depends(require_partner_shop)):
    return run(lambda: shop.catalog(account_id, partner_id))


@router.post("/orders", response_model=PartnerOrderOut, status_code=201, dependencies=[Depends(MEMBER)])
def create_order(body: PartnerOrderIn, account_id: str = Depends(get_account_id),
                 claims: dict = Depends(get_current_user), shop: PartnerShopService = Depends(require_partner_shop)):
    return run(lambda: shop.create_order(claims.get("sub", ""), account_id, body.model_dump()))


@router.get("/orders/mine", response_model=list[PartnerOrderOut], dependencies=[Depends(MEMBER)])
def my_orders(account_id: str = Depends(get_account_id), claims: dict = Depends(get_current_user),
              shop: PartnerShopService = Depends(require_partner_shop)):
    return run(lambda: shop.my_orders(claims.get("sub", ""), account_id))


@router.get("/admin/orders", response_model=list[PartnerOrderOut], dependencies=[Depends(ADMIN)])
def all_orders(partner_id: Optional[str] = Query(None, alias="partnerId"), account_id: str = Depends(get_account_id),
               shop: PartnerShopService = Depends(require_partner_shop)):
    return run(lambda: shop.all_orders(account_id, partner_id))

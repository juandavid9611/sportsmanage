"""The commercial partner's shop in its portal: its products (with photos), its orders and their status, and a
simple summary. Same /partner-portal prefix as the portal, gated to `aliado_comercial` only: a health partner never
reaches it (and a commercial partner never reaches health data)."""

from fastapi import APIRouter, Body, Depends

from api.partner_shop_deps import require_partner_shop
from api.partners import run
from api.schemas.files import ImageFileSpec
from api.schemas.partners import (
    PartnerOrderOut,
    PartnerOrderStatusIn,
    PartnerProductIn,
    PartnerProductPatch,
    PartnerSummaryOut,
)
from api.schemas.products import ProductOut
from auth import ClubAccountChecker, PermissionChecker, get_account_id, get_current_user
from core.partners import ROLE_COMMERCIAL
from services.partner_shop_service import PartnerShopService

router = APIRouter(
    prefix="/partner-portal",
    tags=["partner-portal"],
    dependencies=[Depends(ClubAccountChecker()), Depends(PermissionChecker(required_permissions=[ROLE_COMMERCIAL]))],
)

@router.get("/products", response_model=list[ProductOut])
def my_products(account_id: str = Depends(get_account_id), claims: dict = Depends(get_current_user),
                shop: PartnerShopService = Depends(require_partner_shop)):
    return run(lambda: shop.list_my_products(claims.get("sub", ""), account_id))


@router.post("/products", response_model=ProductOut, status_code=201)
def create_product(body: PartnerProductIn, account_id: str = Depends(get_account_id),
                   claims: dict = Depends(get_current_user), shop: PartnerShopService = Depends(require_partner_shop)):
    return run(lambda: shop.create_product(claims.get("sub", ""), account_id, body.model_dump()))


@router.put("/products/{product_id}", response_model=ProductOut)
def update_product(product_id: str, body: PartnerProductPatch, account_id: str = Depends(get_account_id),
                   claims: dict = Depends(get_current_user), shop: PartnerShopService = Depends(require_partner_shop)):
    return run(lambda: shop.update_product(claims.get("sub", ""), account_id, product_id,
                                           body.model_dump(exclude_unset=True)))


@router.delete("/products/{product_id}", status_code=204)
def delete_product(product_id: str, account_id: str = Depends(get_account_id),
                   claims: dict = Depends(get_current_user), shop: PartnerShopService = Depends(require_partner_shop)):
    run(lambda: shop.delete_product(claims.get("sub", ""), account_id, product_id))


@router.post("/products/{product_id}/images/presign")
def presign_images(product_id: str, files: list[ImageFileSpec] = Body(..., embed=False),
                   account_id: str = Depends(get_account_id), claims: dict = Depends(get_current_user),
                   shop: PartnerShopService = Depends(require_partner_shop)):
    return {"urls": run(lambda: shop.presign_images(claims.get("sub", ""), account_id, product_id, files))}


@router.post("/products/{product_id}/images")
def add_images(product_id: str, file_names: list[str] = Body(..., embed=False),
               account_id: str = Depends(get_account_id), claims: dict = Depends(get_current_user),
               shop: PartnerShopService = Depends(require_partner_shop)):
    return {"added_images": run(lambda: shop.add_images(claims.get("sub", ""), account_id, product_id, file_names))}


@router.get("/orders", response_model=list[PartnerOrderOut])
def my_orders(account_id: str = Depends(get_account_id), claims: dict = Depends(get_current_user),
              shop: PartnerShopService = Depends(require_partner_shop)):
    return run(lambda: shop.list_my_orders(claims.get("sub", ""), account_id))


@router.get("/orders/{order_id}", response_model=PartnerOrderOut)
def my_order(order_id: str, account_id: str = Depends(get_account_id), claims: dict = Depends(get_current_user),
             shop: PartnerShopService = Depends(require_partner_shop)):
    return run(lambda: shop.get_my_order(claims.get("sub", ""), account_id, order_id))


@router.put("/orders/{order_id}/status", response_model=PartnerOrderOut)
def set_order_status(order_id: str, body: PartnerOrderStatusIn, account_id: str = Depends(get_account_id),
                     claims: dict = Depends(get_current_user), shop: PartnerShopService = Depends(require_partner_shop)):
    return run(lambda: shop.set_status(claims.get("sub", ""), account_id, order_id, body.status))


@router.get("/summary", response_model=PartnerSummaryOut)
def my_summary(account_id: str = Depends(get_account_id), claims: dict = Depends(get_current_user),
               shop: PartnerShopService = Depends(require_partner_shop)):
    return run(lambda: shop.my_summary(claims.get("sub", ""), account_id))

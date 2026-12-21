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


# ---- shop of a commercial partner ("Mis productos", "Pedidos", resumen) -----------------------------------------

from fastapi import Body, HTTPException  # noqa: E402

from api.schemas.files import ImageFileSpec  # noqa: E402
from api.schemas.partners import (  # noqa: E402
    PartnerOrderOut,
    PartnerOrderStatusIn,
    PartnerProductIn,
    PartnerProductPatch,
    PartnerSummaryOut,
)
from api.schemas.products import ProductOut  # noqa: E402
from core.partners import ROLE_COMMERCIAL  # noqa: E402
from di import get_partner_shop_service  # noqa: E402
from services.partner_shop_service import PartnerShopService  # noqa: E402

# A health partner never reaches the shop (and a commercial one never reaches health data).
COMMERCIAL_ONLY = [Depends(PermissionChecker(required_permissions=[ROLE_COMMERCIAL]))]


def _shop(svc: PartnerShopService | None = Depends(get_partner_shop_service)) -> PartnerShopService:
    if svc is None:
        raise HTTPException(status_code=503, detail="Tienda de aliados no disponible en este entorno")
    return svc


@router.get("/products", response_model=list[ProductOut], dependencies=COMMERCIAL_ONLY)
def my_products(account_id: str = Depends(get_account_id), claims: dict = Depends(get_current_user),
                shop: PartnerShopService = Depends(_shop)):
    return run(lambda: shop.list_my_products(claims.get("sub", ""), account_id))


@router.post("/products", response_model=ProductOut, status_code=201, dependencies=COMMERCIAL_ONLY)
def create_product(body: PartnerProductIn, account_id: str = Depends(get_account_id),
                   claims: dict = Depends(get_current_user), shop: PartnerShopService = Depends(_shop)):
    return run(lambda: shop.create_product(claims.get("sub", ""), account_id, body.model_dump()))


@router.put("/products/{product_id}", response_model=ProductOut, dependencies=COMMERCIAL_ONLY)
def update_product(product_id: str, body: PartnerProductPatch, account_id: str = Depends(get_account_id),
                   claims: dict = Depends(get_current_user), shop: PartnerShopService = Depends(_shop)):
    return run(lambda: shop.update_product(claims.get("sub", ""), account_id, product_id,
                                           body.model_dump(exclude_unset=True)))


@router.delete("/products/{product_id}", status_code=204, dependencies=COMMERCIAL_ONLY)
def delete_product(product_id: str, account_id: str = Depends(get_account_id),
                   claims: dict = Depends(get_current_user), shop: PartnerShopService = Depends(_shop)):
    run(lambda: shop.delete_product(claims.get("sub", ""), account_id, product_id))


@router.post("/products/{product_id}/images/presign", dependencies=COMMERCIAL_ONLY)
def presign_images(product_id: str, files: list[ImageFileSpec] = Body(..., embed=False),
                   account_id: str = Depends(get_account_id), claims: dict = Depends(get_current_user),
                   shop: PartnerShopService = Depends(_shop)):
    return {"urls": run(lambda: shop.presign_images(claims.get("sub", ""), account_id, product_id, files))}


@router.post("/products/{product_id}/images", dependencies=COMMERCIAL_ONLY)
def add_images(product_id: str, file_names: list[str] = Body(..., embed=False),
               account_id: str = Depends(get_account_id), claims: dict = Depends(get_current_user),
               shop: PartnerShopService = Depends(_shop)):
    return {"added_images": run(lambda: shop.add_images(claims.get("sub", ""), account_id, product_id, file_names))}


@router.get("/orders", response_model=list[PartnerOrderOut], dependencies=COMMERCIAL_ONLY)
def my_orders(account_id: str = Depends(get_account_id), claims: dict = Depends(get_current_user),
              shop: PartnerShopService = Depends(_shop)):
    return run(lambda: shop.list_my_orders(claims.get("sub", ""), account_id))


@router.get("/orders/{order_id}", response_model=PartnerOrderOut, dependencies=COMMERCIAL_ONLY)
def my_order(order_id: str, account_id: str = Depends(get_account_id), claims: dict = Depends(get_current_user),
             shop: PartnerShopService = Depends(_shop)):
    return run(lambda: shop.get_my_order(claims.get("sub", ""), account_id, order_id))


@router.put("/orders/{order_id}/status", response_model=PartnerOrderOut, dependencies=COMMERCIAL_ONLY)
def set_order_status(order_id: str, body: PartnerOrderStatusIn, account_id: str = Depends(get_account_id),
                     claims: dict = Depends(get_current_user), shop: PartnerShopService = Depends(_shop)):
    return run(lambda: shop.set_status(claims.get("sub", ""), account_id, order_id, body.status))


@router.get("/summary", response_model=PartnerSummaryOut, dependencies=COMMERCIAL_ONLY)
def my_summary(account_id: str = Depends(get_account_id), claims: dict = Depends(get_current_user),
               shop: PartnerShopService = Depends(_shop)):
    return run(lambda: shop.my_summary(claims.get("sub", ""), account_id))

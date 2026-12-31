"""Request bodies of the partner ("aliados") routes. Answers are plain dicts built by PartnerService (snake_case is
turned into camelCase by core.casing on the way out)."""

import re
from typing import Literal, Optional

from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from typing_extensions import Annotated

from api.schemas.products import ProductOut
from core.casing import camel_alias

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_URL = re.compile(r"^https?://[^\s/$.?#][^\s]*\.[^\s]+$", re.IGNORECASE)
# Without http(s):// the host cannot contain ":" (that would be another scheme, e.g. javascript:...).
_SITE = re.compile(r"^(@[A-Za-z0-9._]{1,30}|https?://[^\s/@]+\.[^\s]+|[^\s/@:]+\.[^\s]+)$", re.IGNORECASE)


def _matching(pattern: re.Pattern, message: str):
    """An optional text that, when not empty, must match `pattern`. "" stays "" (it clears the field)."""
    def check(value: str) -> str:
        if value and not pattern.match(value):
            raise ValueError(message)
        return value
    return AfterValidator(check)


Email = Annotated[Short, _matching(_EMAIL, "Correo no válido")]
HttpUrl = Annotated[Short, _matching(_URL, "Debe ser un enlace http(s)://")]
Website = Annotated[Short, _matching(_SITE, "Escribe un sitio web (ej. miempresa.co) o un usuario de Instagram (ej. @miempresa)")]


class CamelModel(BaseModel):
    model_config = {"alias_generator": camel_alias, "populate_by_name": True}


class PartnerCreate(CamelModel):
    name: Name
    type: Literal["comercial", "salud"]
    description: Optional[Text] = None
    contact_name: Optional[Short] = None
    contact_email: Optional[Email] = None
    contact_phone: Optional[Short] = None
    logo_url: Optional[HttpUrl] = None
    website: Optional[Website] = None


class PartnerUpdate(CamelModel):
    name: Optional[Name] = None
    description: Optional[Text] = None
    contact_name: Optional[Short] = None
    contact_email: Optional[Email] = None
    contact_phone: Optional[Short] = None
    logo_url: Optional[HttpUrl] = None
    website: Optional[Website] = None


class PartnerLinkUpdate(CamelModel):
    status: Literal["active", "disabled"]


class PartnerInvite(CamelModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=254)]


class PartnerUserStatus(CamelModel):
    active: bool = Field(...)


class PartnerUserOut(CamelModel):
    user_id: str
    email: str
    name: str
    status: str
    returns_on_reactivation: bool = False


class PartnerInvitationOut(CamelModel):
    id: str
    email: str
    status: str
    expires_at: Optional[str] = None
    invite_url: Optional[str] = None  # the club admin can share it by hand (WhatsApp) while there is no email


class PartnerOut(CamelModel):
    id: str
    name: str
    type: str
    description: Optional[str] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    logo_url: Optional[str] = None
    website: Optional[str] = None
    created_at: Optional[str] = None
    owned_by_this_club: bool
    link_status: str
    users: list[PartnerUserOut] = []
    invitations: list[PartnerInvitationOut] = []


class PartnerPublicOut(CamelModel):
    """What a partner user sees of its own company."""
    id: str
    name: str
    type: str
    description: Optional[str] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    logo_url: Optional[str] = None
    website: Optional[str] = None


class PartnerClubOut(CamelModel):
    account_id: str
    name: str


class PartnerPortalMe(CamelModel):
    partner: PartnerPublicOut
    role: str
    clubs: list[PartnerClubOut]


# ---- the partners' shop ------------------------------------------------------------------------------------------

Money = Annotated[float, Field(ge=0, le=100_000_000)]


class PartnerProductIn(CamelModel):
    """The partner's product form. `stock` None = no stock control; `paused` hides it from the club."""
    name: Name
    description: Optional[Text] = None
    category: Optional[Short] = None
    price: Money
    price_sale: Optional[Money] = None  # the club price: what the partner keeps per unit
    stock: Optional[int] = Field(default=None, ge=0, le=100_000)
    paused: bool = False


class PartnerProductPatch(CamelModel):
    name: Optional[Name] = None
    description: Optional[Text] = None
    category: Optional[Short] = None
    price: Optional[Money] = None
    price_sale: Optional[Money] = None
    stock: Optional[int] = Field(default=None, ge=0, le=100_000)
    paused: Optional[bool] = None
    images: Optional[list[str]] = None  # remove or reorder only
    # The `available` the edit form loaded: the new `stock` is written only if it has not changed since.
    stock_base: Optional[int] = Field(default=None, ge=0)


class PartnerProductOut(ProductOut):
    """A partner's product as the partner and the club admin see it: `price_sale` is the club price and
    `player_price` what the club's players pay (None while the club has not approved it)."""
    club_price: float
    player_price: Optional[float] = None


class AdminPartnerProductOut(CamelModel):
    partner_id: str
    partner_name: str
    product: PartnerProductOut


class PlayerPriceIn(CamelModel):
    player_price: Money
    club_price: Money  # the club price the admin saw: a change since then is refused instead of approved blindly


class OrderLineIn(CamelModel):
    product_id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    quantity: int = Field(ge=1, le=50)
    unit_price: Optional[Money] = None  # the price the buyer saw: a change since then is refused (409)


class PartnerOrderIn(CamelModel):
    partner_id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    workspace_id: Optional[Annotated[str, StringConstraints(max_length=64)]] = None
    lines: list[OrderLineIn] = Field(min_length=1, max_length=20)
    notes: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]] = None
    contact_consent: bool = False


class PartnerOrderStatusIn(CamelModel):
    status: Literal["received", "preparing", "ready", "delivered", "cancelled"]


class OrderItemOut(CamelModel):
    product_id: str
    name: str
    quantity: int
    unit_price: float
    regular_price: float
    line_total: float
    club_price: Optional[float] = None  # partner and admin only


class OrderBuyerOut(CamelModel):
    name: str
    email: str = ""  # empty in the club admin's view (the contact is authorized for the partner)
    phone: str = ""
    team: Optional[str] = None


class OrderHistoryOut(CamelModel):
    status: str
    label: str
    by: Optional[str] = None
    at: str


class OrderPaymentOut(CamelModel):
    mode: str
    status: str


class PartnerOrderOut(CamelModel):
    id: str
    number: str
    partner_id: str
    partner_name: str
    status: str
    status_label: str
    items: list[OrderItemOut]
    total: float
    club_earnings: Optional[float] = None  # partner and admin only; never in the buyer's view
    notes: Optional[str] = None
    buyer: OrderBuyerOut
    payment: OrderPaymentOut
    history: list[OrderHistoryOut]
    created_at: str
    updated_at: Optional[str] = None


class TopProductOut(CamelModel):
    product_id: str
    name: str
    quantity: int


class SettlementOut(CamelModel):
    month: str
    partner_id: str
    partner_name: str
    orders: int
    units: int
    sold: float
    club_earnings: float


class PartnerSummaryOut(CamelModel):
    month: str
    orders_this_month: int
    sold_this_month: float
    sold_total: float
    open_orders: int
    by_status: dict[str, int]
    top_products: list[TopProductOut]
    settlements: list[SettlementOut] = []


class CatalogPartnerOut(CamelModel):
    id: str
    name: str
    description: Optional[str] = None
    logo_url: Optional[str] = None
    contact_phone: Optional[str] = None
    website: Optional[str] = None

"""Request bodies of the partner ("aliados") routes. Answers are plain dicts built by PartnerService (snake_case is
turned into camelCase by core.casing on the way out)."""

from typing import Literal, Optional

from pydantic import BaseModel, Field, StringConstraints
from typing_extensions import Annotated

from core.casing import camel_alias

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class CamelModel(BaseModel):
    model_config = {"alias_generator": camel_alias, "populate_by_name": True}


class PartnerCreate(CamelModel):
    name: Name
    type: Literal["comercial", "salud"]
    description: Optional[Text] = None
    contact_name: Optional[Short] = None
    contact_email: Optional[Short] = None
    contact_phone: Optional[Short] = None
    logo_url: Optional[Short] = None
    website: Optional[Short] = None


class PartnerUpdate(CamelModel):
    name: Optional[Name] = None
    description: Optional[Text] = None
    contact_name: Optional[Short] = None
    contact_email: Optional[Short] = None
    contact_phone: Optional[Short] = None
    logo_url: Optional[Short] = None
    website: Optional[Short] = None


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
    price_sale: Optional[Money] = None  # the agreement price ("precio con descuento del convenio")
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


class OrderLineIn(CamelModel):
    product_id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    quantity: int = Field(ge=1, le=50)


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


class OrderBuyerOut(CamelModel):
    name: str
    email: str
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


class PartnerSummaryOut(CamelModel):
    month: str
    orders_this_month: int
    sold_this_month: float
    sold_total: float
    open_orders: int
    by_status: dict[str, int]
    top_products: list[TopProductOut]


class CatalogPartnerOut(CamelModel):
    id: str
    name: str
    description: Optional[str] = None
    logo_url: Optional[str] = None
    contact_phone: Optional[str] = None
    website: Optional[str] = None

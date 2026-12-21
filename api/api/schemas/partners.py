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

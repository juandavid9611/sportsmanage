from typing import Literal

from pydantic import BaseModel


class AccountSettings(BaseModel):
    default_workspace: str | None = "main"
    timezone: str | None = "America/Bogota"
    language: str | None = "es"
    currency: str | None = "COP"
    # The product of the account ("club" full feature set, "tournament" organizer). Mirrors Account.product.
    account_type: Literal["club", "tournament"] | None = "club"
    # Opt-in for the unauthenticated GET /public/clubs/{id}/overview (3D club world). Off unless true.
    public_world_enabled: bool | None = None
    # Training planning (club accounts). Players read approved sessions unless this is false; a reviewer may review a
    # session they authored only if this is true (recorded on the session as `self_reviewed`).
    training_visible_to_players: bool | None = None
    training_self_review_enabled: bool | None = None
    # When a training week must be submitted, in the club timezone: weekday (Monday is 0) and "HH:MM".
    training_deadline_weekday: int | None = None
    training_deadline_time: str | None = None


class AccountSubscription(BaseModel):
    plan: str | None = "free"
    status: str | None = "active"
    trial_end: str | None = None


class AccountBranding(BaseModel):
    logo_url: str | None = None
    primary_color: str | None = None
    secondary_color: str | None = None


class CreateAccount(BaseModel):
    id: str
    name: str
    settings: AccountSettings | None = None
    subscription: AccountSubscription | None = None
    branding: AccountBranding | None = None


class UpdateAccount(BaseModel):
    name: str | None = None
    settings: AccountSettings | None = None
    subscription: AccountSubscription | None = None
    branding: AccountBranding | None = None

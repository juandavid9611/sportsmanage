"""Partners ("aliados"): companies with an agreement with a club (shops, a physiotherapy lab).

Pure rules, no HTTP and no DB. A partner is a platform-level company: it is linked to one or more club accounts
(PartnerLink), and its people are Cognito users with a membership in each linked club whose role is the partner
role of its type. Those roles are outside the admin > coach > user hierarchy (tier 0, like `team_owner`): they pass
only the routes that name them, so a partner never reaches club data by default.
"""

from typing import Optional

COMMERCIAL = "comercial"
HEALTH = "salud"
PARTNER_TYPES = (COMMERCIAL, HEALTH)

ROLE_COMMERCIAL = "aliado_comercial"
ROLE_HEALTH = "aliado_salud"
ROLE_BY_TYPE = {COMMERCIAL: ROLE_COMMERCIAL, HEALTH: ROLE_HEALTH}
PARTNER_ROLES = frozenset(ROLE_BY_TYPE.values())

LINK_ACTIVE = "active"
LINK_DISABLED = "disabled"
LINK_STATUSES = (LINK_ACTIVE, LINK_DISABLED)


class PartnerError(Exception):
    """Domain error; `kind` (not_found, forbidden, conflict, invalid) is mapped to an HTTP status by the router."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


def is_partner_role(role: Optional[str]) -> bool:
    return role in PARTNER_ROLES


def role_for_type(partner_type: str) -> str:
    try:
        return ROLE_BY_TYPE[partner_type]
    except KeyError:
        raise PartnerError("invalid", f"Tipo de aliado no válido: {partner_type}")


def link_id(partner_id: str, account_id: str) -> str:
    """One link per (partner, club): the id makes the write idempotent."""
    return f"{partner_id}#{account_id}"


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def club_roles_of(memberships: list[dict]) -> set[str]:
    """The non-partner roles a user holds, in any membership (a disabled one can be enabled again). A partner account
    must be a separate user: an email that plays, coaches or administers in a club cannot become a partner's user."""
    return {m.get("role") for m in memberships if m.get("role") and not is_partner_role(m.get("role"))}

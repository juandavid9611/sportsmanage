"""Partners ("aliados"): what a club admin does with them, and who a partner user is. Rules in core/partners.py."""

import os
import uuid
from datetime import datetime, timezone
from typing import Callable, Optional

from core.partners import (
    LINK_ACTIVE,
    LINK_DISABLED,
    PARTNER_ROLES,
    PartnerError,
    club_roles_of,
    link_id,
    normalize_email,
    role_for_type,
)

EDITABLE_FIELDS = ("name", "description", "contact_name", "contact_email", "contact_phone", "logo_url", "website")


def _invite_url(token: str) -> str:
    base = os.environ.get("BASE_ACTION_URL", "https://jmanage.app").rstrip("/")
    return f"{base}/invite/{token}"


class PartnerService:
    def __init__(self, partner_repo, link_repo, partner_user_repo, membership_svc, account_repo, user_repo,
                 invitation_svc, invitation_repo, clock: Callable[[], datetime] | None = None):
        self._partners = partner_repo
        self._links = link_repo
        self._partner_users = partner_user_repo
        self._memberships = membership_svc
        self._accounts = account_repo
        self._users = user_repo
        self._invitations = invitation_svc
        self._invitation_rows = invitation_repo
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def _now(self) -> str:
        return self._clock().isoformat()

    # ---- reads -------------------------------------------------------------------------------------------------

    def _linked_partner(self, account_id: str, partner_id: str) -> tuple[dict, dict]:
        """The partner and its link with this club; a partner the club is not linked to does not exist for it."""
        link = self._links.get(link_id(partner_id, account_id))
        partner = self._partners.get(partner_id) if link else None
        if not link or not partner:
            raise PartnerError("not_found", "Aliado no encontrado")
        return partner, link

    def list_for_account(self, account_id: str) -> list[dict]:
        links = self._links.list_by_account(account_id)
        invitations = [r for r in self._invitation_rows.list_by_account(account_id) if r.get("partner_id")]
        memberships = {
            m["user_id"]: m for m in self._account_partner_memberships(account_id)
        }
        out = []
        for link in links:
            partner = self._partners.get(link["partner_id"])
            if not partner:
                continue
            out.append(self._view(account_id, partner, link, invitations, memberships))
        out.sort(key=lambda p: p["name"].lower())
        return out

    def get_for_account(self, account_id: str, partner_id: str) -> dict:
        partner, link = self._linked_partner(account_id, partner_id)
        invitations = [r for r in self._invitation_rows.list_by_account(account_id) if r.get("partner_id") == partner_id]
        memberships = {m["user_id"]: m for m in self._account_partner_memberships(account_id)}
        return self._view(account_id, partner, link, invitations, memberships)

    def _account_partner_memberships(self, account_id: str) -> list[dict]:
        return [
            m for m in self._memberships.list_account_memberships(account_id, include_partners=True)
            if m.get("role") in PARTNER_ROLES and m.get("user_id")
        ]

    def _view(self, account_id: str, partner: dict, link: dict, invitations: list[dict], memberships: dict) -> dict:
        users = []
        off = link.get("status") != LINK_ACTIVE
        suspended = set(link.get("suspended_user_ids") or [])
        for row in self._partner_users.list_by_partner(partner["id"]):
            membership = memberships.get(row["id"])
            if not membership:
                continue  # a user of this partner who never joined this club
            profile = self._users.get(row["id"], account_id) or {}
            users.append({
                "user_id": row["id"],
                "email": row.get("email") or profile.get("email", ""),
                "name": profile.get("name") or row.get("email", ""),
                "status": membership.get("status") or "active",
                # While the partner is off: whether this person gets access back when it is reactivated.
                "returns_on_reactivation": off and row["id"] in suspended,
            })
        pending = [
            {
                "id": inv["id"],
                "email": inv["email"],
                "status": inv["status"],
                "expires_at": inv.get("expires_at"),
                "invite_url": _invite_url(inv["token"]) if inv["status"] == "pending" else None,
            }
            for inv in invitations
            if inv.get("partner_id") == partner["id"] and inv.get("status") in ("pending", "expired")
        ]
        return {
            **{k: partner.get(k) for k in ("id", "name", "type", *EDITABLE_FIELDS[1:])},
            "created_at": partner.get("created_at"),
            "owned_by_this_club": partner.get("account_id") == account_id,
            "link_status": link.get("status"),
            "users": sorted(users, key=lambda u: u["name"].lower()),
            "invitations": sorted(pending, key=lambda i: i["email"]),
        }

    # ---- partner and link writes ---------------------------------------------------------------------------------

    def create(self, account_id: str, data: dict, actor_id: str) -> dict:
        role_for_type(data["type"])  # validates the type
        now = self._now()
        partner = {
            "id": uuid.uuid4().hex,
            "account_id": account_id,  # the club that created it; it alone edits the company's data
            "type": data["type"],
            "created_by": actor_id,
            "created_at": now,
            "updated_at": now,
            **{k: data[k] for k in EDITABLE_FIELDS if data.get(k) not in (None, "")},
        }
        self._partners.create(partner)
        self._links.create({
            "id": link_id(partner["id"], account_id),
            "partner_id": partner["id"],
            "account_id": account_id,
            "status": LINK_ACTIVE,
            "created_at": now,
            "updated_at": now,
        })
        return self.get_for_account(account_id, partner["id"])

    def update(self, account_id: str, partner_id: str, data: dict) -> dict:
        partner, _ = self._linked_partner(account_id, partner_id)
        if partner.get("account_id") != account_id:
            raise PartnerError("forbidden", "Solo el club que creó el aliado puede editar sus datos")
        # The router sends only the fields present in the body (exclude_unset): null or "" clears an optional field;
        # the name cannot be cleared.
        fields = {k: (data[k].strip() if isinstance(data[k], str) else data[k]) or None
                  for k in EDITABLE_FIELDS if k in data}
        if "name" in fields and not fields["name"]:
            raise PartnerError("invalid", "El nombre es obligatorio")
        if fields:
            self._partners.update(partner_id, {**fields, "updated_at": self._now()})
        return self.get_for_account(account_id, partner_id)

    def set_link_status(self, account_id: str, partner_id: str, status: str) -> dict:
        """Activate or deactivate the partner in this club.

        Deactivating disables the memberships its users have in the club that were still active, and records WHO it
        disabled on the link (`suspended_user_ids`); activating enables only those again, so a user the admin had
        disabled one by one stays disabled. Order of writes: on deactivate the link closes first (the portal checks
        the link on every request, so access ends at once even if the membership loop is cut short); on activate the
        link opens last. Repeating the same call finishes a loop that was cut short."""
        if status not in (LINK_ACTIVE, LINK_DISABLED):
            raise PartnerError("invalid", "Estado no válido")
        _, link = self._linked_partner(account_id, partner_id)
        memberships = self._partner_memberships(account_id, partner_id)
        if status == LINK_DISABLED:
            if link.get("status") != LINK_DISABLED:
                suspended = sorted({m["user_id"] for m in memberships if (m.get("status") or "active") == "active"})
                self._links.update(link["id"], {"status": LINK_DISABLED, "suspended_user_ids": suspended,
                                                "updated_at": self._now()})
            else:
                suspended = list(link.get("suspended_user_ids") or [])
            for m in memberships:
                if m["user_id"] in suspended:
                    self._memberships.disable_membership(m["user_id"], account_id, m["workspace_id"])
        elif link.get("status") != LINK_ACTIVE:
            suspended = set(link.get("suspended_user_ids") or [])
            for m in memberships:
                if m["user_id"] in suspended:
                    self._memberships.enable_membership(m["user_id"], account_id, m["workspace_id"])
            self._links.update(link["id"], {"status": LINK_ACTIVE, "suspended_user_ids": [],
                                            "updated_at": self._now()})
        return self.get_for_account(account_id, partner_id)

    def _partner_memberships(self, account_id: str, partner_id: str, user_id: Optional[str] = None) -> list[dict]:
        user_ids = {r["id"] for r in self._partner_users.list_by_partner(partner_id)}
        return [
            m for m in self._account_partner_memberships(account_id)
            if m["user_id"] in user_ids and (user_id is None or m["user_id"] == user_id)
        ]

    def set_user_status(self, account_id: str, partner_id: str, user_id: str, active: bool) -> dict:
        _, link = self._linked_partner(account_id, partner_id)
        memberships = self._partner_memberships(account_id, partner_id, user_id)
        if not memberships:
            raise PartnerError("not_found", "Usuario del aliado no encontrado")
        suspended = list(link.get("suspended_user_ids") or [])
        if link.get("status") != LINK_ACTIVE:
            # The partner is off: nobody enters now. The admin only decides who gets access back on reactivation
            # (someone who left the company meanwhile can be taken off before reactivating).
            wanted = sorted(set(suspended) | {user_id}) if active else [u for u in suspended if u != user_id]
            if wanted != sorted(suspended):
                self._links.update(link["id"], {"suspended_user_ids": wanted, "updated_at": self._now()})
            if not active:
                # A deactivation cut short may have left this membership active; nothing else would disable it now.
                for m in memberships:
                    self._memberships.disable_membership(user_id, account_id, m["workspace_id"])
            return self.get_for_account(account_id, partner_id)
        for m in memberships:
            if active:
                self._memberships.enable_membership(user_id, account_id, m["workspace_id"])
            else:
                self._memberships.disable_membership(user_id, account_id, m["workspace_id"])
        return self.get_for_account(account_id, partner_id)

    # ---- invitations -----------------------------------------------------------------------------------------------

    def invite(self, account_id: str, partner_id: str, email: str) -> dict:
        partner, link = self._linked_partner(account_id, partner_id)
        if link.get("status") != LINK_ACTIVE:
            raise PartnerError("conflict", "El aliado está desactivado en el club")
        wanted = normalize_email(email)
        if not wanted or "@" not in wanted:
            raise PartnerError("invalid", "Correo no válido")
        existing_user = self._users.get_by_email(wanted)
        if existing_user:
            if club_roles_of(self._memberships.get_all_user_memberships(existing_user["id"])):
                raise PartnerError(
                    "conflict", "Este correo ya pertenece a un usuario del club. El aliado debe usar un correo distinto."
                )
            row = self._partner_users.get(existing_user["id"])
            if row and row.get("partner_id") != partner_id:
                raise PartnerError("conflict", "Este correo ya pertenece a otro aliado")
        existing = [
            r for r in self._invitation_rows.list_by_account(account_id)
            if r.get("partner_id") == partner_id and normalize_email(r.get("email", "")) == wanted
        ]
        self._invitations.issue(
            role_for_type(partner["type"]),
            account_id=account_id,
            email=wanted,
            target={"partner_id": partner_id},
            existing=existing,
        )
        return self.get_for_account(account_id, partner_id)

    def _own_invitation(self, account_id: str, partner_id: str, invitation_id: str) -> dict:
        self._linked_partner(account_id, partner_id)
        inv = self._invitation_rows.get_by_id(invitation_id)
        if not inv or inv.get("account_id") != account_id or inv.get("partner_id") != partner_id:
            raise PartnerError("not_found", "Invitación no encontrada")
        return inv

    def resend(self, account_id: str, partner_id: str, invitation_id: str) -> dict:
        inv = self._own_invitation(account_id, partner_id, invitation_id)
        if inv["status"] not in ("pending", "expired"):
            raise PartnerError("conflict", "La invitación ya no se puede reenviar")
        self._invitations.rotate(invitation_id)
        return self.get_for_account(account_id, partner_id)

    def revoke(self, account_id: str, partner_id: str, invitation_id: str) -> dict:
        inv = self._own_invitation(account_id, partner_id, invitation_id)
        if inv["status"] in ("pending", "expired"):
            self._invitations.revoke(invitation_id)
        return self.get_for_account(account_id, partner_id)

    # ---- for other modules (shop, health) ------------------------------------------------------------------------

    def get_partner(self, partner_id: str) -> Optional[dict]:
        return self._partners.get(partner_id)

    def active_partners(self, account_id: str, partner_type: Optional[str] = None) -> list[dict]:
        """Partners with an ACTIVE link to this club (raw rows), optionally of one type."""
        out = []
        for link in self._links.list_by_account(account_id):
            if link.get("status") != LINK_ACTIVE:
                continue
            partner = self._partners.get(link["partner_id"])
            if partner and (partner_type is None or partner.get("type") == partner_type):
                out.append(partner)
        return sorted(out, key=lambda p: p.get("name", "").lower())

    def active_partner(self, account_id: str, partner_id: str, partner_type: Optional[str] = None) -> Optional[dict]:
        link = self._links.get(link_id(partner_id, account_id))
        if not link or link.get("status") != LINK_ACTIVE:
            return None
        partner = self._partners.get(partner_id)
        if not partner or (partner_type is not None and partner.get("type") != partner_type):
            return None
        return partner

    def club_prices(self, account_id: str, partner_id: str) -> dict[str, dict]:
        """The player prices this club approved for the partner's products, by product id."""
        return (self._links.get(link_id(partner_id, account_id)) or {}).get("club_prices") or {}

    def set_club_price(self, account_id: str, partner_id: str, product_id: str, value: dict) -> None:
        self._links.set_club_price(link_id(partner_id, account_id), product_id, value)

    def active_user_emails(self, account_id: str, partner_id: str) -> list[str]:
        """Emails of the partner's users who can enter this club (to notify them)."""
        emails = {r["id"]: r.get("email") for r in self._partner_users.list_by_partner(partner_id)}
        return sorted({
            emails[m["user_id"]] for m in self._partner_memberships(account_id, partner_id)
            if (m.get("status") or "active") == "active" and emails.get(m["user_id"])
        })

    # ---- the partner's own view -------------------------------------------------------------------------------------

    def resolve_partner_user(self, user_id: str, account_id: str) -> tuple[dict, dict]:
        """The partner of a partner user, for the current club. Refuses a user of no partner, and a partner whose
        link with this club is not active (its memberships are disabled too; this is the second lock)."""
        row = self._partner_users.get(user_id)
        if not row:
            raise PartnerError("forbidden", "Tu usuario no pertenece a ningún aliado")
        partner = self._partners.get(row["partner_id"])
        link = self._links.get(link_id(row["partner_id"], account_id))
        if not partner or not link or link.get("status") != LINK_ACTIVE:
            raise PartnerError("forbidden", "El aliado no está activo en este club")
        return partner, row

    def portal_me(self, user_id: str, account_id: str) -> dict:
        partner, _ = self.resolve_partner_user(user_id, account_id)
        member_of = {m["account_id"] for m in self._memberships.get_user_memberships(user_id)}
        clubs = []
        for link in self._links.list_by_partner(partner["id"]):
            if link.get("status") != LINK_ACTIVE or link["account_id"] not in member_of:
                continue
            account = self._accounts.get(link["account_id"]) or {}
            clubs.append({"account_id": link["account_id"], "name": account.get("name", "")})
        return {
            "partner": {k: partner.get(k) for k in ("id", "name", "type", *EDITABLE_FIELDS[1:])},
            "role": role_for_type(partner["type"]),
            "clubs": sorted(clubs, key=lambda c: c["name"].lower()),
        }

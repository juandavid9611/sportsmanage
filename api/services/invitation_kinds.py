"""What differs between invitation kinds. The platform InvitationService knows only this interface."""

import os
from typing import Protocol


class InvitationKind(Protocol):
    name: str
    membership_role: str
    cognito_role: str
    # An explicit invite always grants the role, even to a user who already has some other membership.
    promotes_existing: bool

    def summary(self, inv: dict) -> dict: ...

    def on_accepted(self, inv: dict, user_id: str) -> None: ...

    def send_email(self, inv: dict) -> None: ...


def _invite_url(inv: dict) -> str:
    base = os.environ.get("BASE_ACTION_URL", "https://jmanage.app").rstrip("/")
    return f"{base}/invite/{inv['token']}"


class AdminKind:
    """Join the account as an admin. Not tied to a tournament or a team."""

    name = "admin"
    membership_role = "admin"
    cognito_role = "admin"
    promotes_existing = True

    def __init__(self, account_repo, notifications):
        self._accounts = account_repo
        self._notifications = notifications

    def summary(self, inv: dict) -> dict:
        return {"tournament_id": None, "tournament_name": None, "tournament_team_id": None, "team_name": None}

    def on_accepted(self, inv: dict, user_id: str) -> None:
        return None

    def send_email(self, inv: dict) -> None:
        account = self._accounts.get(inv["account_id"]) or {}
        self._notifications.admin_invited(
            email=inv["email"],
            organization_name=account.get("name", "tu organización"),
            redirect_url=_invite_url(inv),
        )


class TeamOwnerKind:
    """Join a tournament as the owner of a team (tournament product)."""

    name = "team_owner"
    membership_role = "team_owner"
    # Team-owner invitees keep custom:role="user" in Cognito (unchanged prior behavior).
    cognito_role = "user"
    promotes_existing = False

    def __init__(self, tournament_repo, tournament_team_repo, notifications):
        self._tournaments = tournament_repo
        self._teams = tournament_team_repo
        self._notifications = notifications

    def summary(self, inv: dict) -> dict:
        tournament = self._tournaments.get(inv["tournament_id"]) or {}
        team = self._teams.get(inv["tournament_team_id"]) or {}
        return {
            "tournament_id": inv["tournament_id"],
            "tournament_name": tournament.get("name", ""),
            "tournament_team_id": inv["tournament_team_id"],
            "team_name": team.get("name", ""),
        }

    def on_accepted(self, inv: dict, user_id: str) -> None:
        self._teams.update(inv["tournament_team_id"], {"owner_user_id": user_id})

    def send_email(self, inv: dict) -> None:
        team = self._teams.get(inv["tournament_team_id"])
        self._notifications.team_owner_invited(
            email=inv["email"],
            club_name=(team or {}).get("name", "Equipo"),
            redirect_url=_invite_url(inv),
        )


class PartnerKind:
    """Join a club as a user of a partner company ("aliado"): one kind per partner role. The invitation row carries
    `partner_id`. The invitee must be a separate user from the club's players, coaches and admins."""

    promotes_existing = False

    def __init__(self, role: str, partner_repo, link_repo, partner_user_repo, membership_svc, account_repo,
                 notifications):
        self.name = role
        self.membership_role = role
        # custom:role is not authoritative (memberships are); the partner role keeps the web fallback least-privileged.
        self.cognito_role = role
        self._partners = partner_repo
        self._links = link_repo
        self._partner_users = partner_user_repo
        self._memberships = membership_svc
        self._accounts = account_repo
        self._notifications = notifications

    def summary(self, inv: dict) -> dict:
        partner = self._partners.get(inv["partner_id"]) or {}
        return {"tournament_id": None, "tournament_name": None, "tournament_team_id": None, "team_name": None,
                "partner_name": partner.get("name", ""), "partner_type": partner.get("type")}

    def check_open(self, inv: dict) -> None:
        """Refuse before any user is created when the partner's link with the club is not active."""
        from core.partners import LINK_ACTIVE, link_id

        link = self._links.get(link_id(inv["partner_id"], inv["account_id"]))
        if not link or link.get("status") != LINK_ACTIVE:
            raise ValueError("El aliado no está activo en este club")

    def before_accept(self, inv: dict, user_id: str) -> None:
        """Refuse before any membership is written: a club user, or a user of another partner."""
        from core.partners import club_roles_of

        if club_roles_of(self._memberships.get_all_user_memberships(user_id)):
            raise ValueError(
                "Este correo ya pertenece a un usuario del club. El aliado debe usar un correo distinto."
            )
        row = self._partner_users.get(user_id)
        if row and row.get("partner_id") != inv["partner_id"]:
            raise ValueError("Este correo ya pertenece a otro aliado")

    def on_accepted(self, inv: dict, user_id: str) -> None:
        from datetime import datetime, timezone

        from repositories.partner_repo_ddb import PartnerConflict

        try:
            self._partner_users.create({
                "id": user_id,
                "partner_id": inv["partner_id"],
                # the club that brought the user in (also keys the table's account_id_index)
                "account_id": inv["account_id"],
                "email": inv["email"],
                "created_at": datetime.now(timezone.utc).isoformat(),
            })
        except PartnerConflict:
            pass  # already a user of this partner (checked in before_accept): accepting again is a no-op

    def send_email(self, inv: dict) -> None:
        partner = self._partners.get(inv["partner_id"]) or {}
        account = self._accounts.get(inv["account_id"]) or {}
        self._notifications.partner_invited(
            email=inv["email"],
            partner_name=partner.get("name", "tu empresa"),
            club_name=account.get("name", "el club"),
            redirect_url=_invite_url(inv),
        )

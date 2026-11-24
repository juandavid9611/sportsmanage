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

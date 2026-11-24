"""Tournament-side invitation operations (team owners). Everything generic is delegated to InvitationService."""

from services.invitation_service import InvitationService


class TeamInvitations:
    def __init__(self, invitations: InvitationService, invitation_repo, tournament_repo, tournament_team_repo):
        self._invitations = invitations
        self._repo = invitation_repo
        self._tournaments = tournament_repo
        self._teams = tournament_team_repo

    def create_for_team(self, *, account_id: str, tournament_id: str, tournament_team_id: str, email: str) -> dict:
        """Idempotent: a pending or accepted invitation for this (team, email) is returned without resending."""
        existing = self._repo.list_by_team_email(tournament_team_id, email)
        return self._invitations.issue(
            "team_owner",
            account_id=account_id,
            email=email,
            target={"tournament_id": tournament_id, "tournament_team_id": tournament_team_id},
            existing=existing,
        )

    def _assert_team_belongs_to_account(self, team: dict | None, account_id: str) -> None:
        """Team items don't store account_id directly; the tournament row does."""
        if not team:
            raise ValueError("Team not found")
        tournament = self._tournaments.get(team.get("tournament_id", ""))
        if not tournament or tournament.get("account_id") != account_id:
            raise ValueError("Team not found in account")

    def resend(self, *, account_id: str, tournament_team_id: str) -> dict:
        """Rotate the token and re-send; covers a team that was first added without an email."""
        team = self._teams.get(tournament_team_id)
        self._assert_team_belongs_to_account(team, account_id)
        email = team.get("contact_email")
        if not email:
            raise ValueError("Team has no contact_email; set it before resending")

        pending = self._repo.list_pending_for_team_email(tournament_team_id, email)
        if pending:
            return self._invitations.rotate(pending[0]["id"])
        return self.create_for_team(
            account_id=account_id,
            tournament_id=team["tournament_id"],
            tournament_team_id=tournament_team_id,
            email=email,
        )

    def revoke(self, *, account_id: str, tournament_team_id: str) -> None:
        """Mark the pending invitation revoked."""
        team = self._teams.get(tournament_team_id)
        self._assert_team_belongs_to_account(team, account_id)
        email = team.get("contact_email")
        if not email:
            return
        for inv in self._repo.list_pending_for_team_email(tournament_team_id, email):
            self._invitations.revoke(inv["id"])

    def list_for_tournament(self, *, account_id: str, tournament_id: str) -> list[dict]:
        invitations = self._repo.list_by_tournament(tournament_id)
        return [i for i in invitations if i.get("account_id") == account_id]

"""Account-wide reads of competitions (stored in ClubTournament) for other modules, finance first.

`/club-tournaments` keeps serving the sports screens (workspace-scoped). This service answers "does this competition
exist in this account, and what is it?" without a workspace, because finance is club-wide."""
from typing import Any

from core.competition import SUBJECT_COMPETITION, parse_subject_key, to_competition


class CompetitionService:
    def __init__(self, tournament_repo) -> None:
        self._repo = tournament_repo  # ClubTournamentRepo: get(id, account_id) is tenant-checked

    def get(self, competition_id: str, account_id: str) -> dict[str, Any] | None:
        item = self._repo.get(competition_id, account_id) if competition_id else None
        return to_competition(item) if item else None

    def list(self, account_id: str, workspace_id: str | None = None) -> list[dict[str, Any]]:
        items = self._repo.list_by_account(account_id)
        if workspace_id:
            items = [i for i in items if i.get("workspace_id") == workspace_id]
        items.sort(key=lambda i: i.get("created_at", ""), reverse=True)
        return [to_competition(i) for i in items]

    def resolve_subject(self, key: str, account_id: str) -> dict[str, Any] | None:
        """The competition a subject key points at in this account, or None (unknown kind, other account, gone)."""
        parsed = parse_subject_key(key)
        if not parsed or parsed[0] != SUBJECT_COMPETITION:
            return None
        return self.get(parsed[1], account_id)

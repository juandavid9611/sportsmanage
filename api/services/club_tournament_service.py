"""Club competitions ("Torneos del Club", stored in ClubTournament) and their roster (ClubRosterEntry).

The matches of a competition are club Events (type match, `competition_id`): they live in services/event_service.py.
This service only reaches them to keep them consistent when a competition or a roster entry changes."""
import logging
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from api.schemas.club_tournaments import RosterBulkIn, RosterEntryIn, RosterEntryUpdate, TournamentIn
from repositories.club_roster_repo_ddb import ClubRosterRepo
from repositories.club_tournament_repo_ddb import ClubTournamentRepo

logger = logging.getLogger(__name__)


def normalize_roster_identity(user_id: str | None, guest_name: str | None) -> tuple[str | None, str | None]:
    """A roster entry is a real user XOR a named guest. Returns the cleaned (user_id, guest_name)."""
    user_id = (user_id or "").strip() or None
    guest_name = (guest_name or "").strip() or None
    if user_id and guest_name:
        raise ValueError("A roster entry has either a user or a guest name, not both")
    if not user_id and not guest_name:
        raise ValueError("A roster entry needs a user or a guest name")
    return user_id, guest_name


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ClubTournamentService:
    def __init__(self, tournament_repo: ClubTournamentRepo, roster_repo: ClubRosterRepo, events=None):
        self.tournament_repo = tournament_repo
        self.roster_repo = roster_repo
        self.events = events  # EventService: the competition's matches

    # ── Tournaments ──────────────────────────────────────────────────

    def list_tournaments(self, workspace_id: str, account_id: str) -> list[dict[str, Any]]:
        items = self.tournament_repo.list_by_workspace(workspace_id, account_id)
        items.sort(key=lambda i: i.get("created_at", ""), reverse=True)
        return [self._map_tournament(i) for i in items]

    def get_tournament(self, tournament_id: str, workspace_id: str, account_id: str) -> dict[str, Any] | None:
        item = self._tournament(tournament_id, workspace_id, account_id)
        return self._map_tournament(item) if item else None

    def create_tournament(self, workspace_id: str, body: TournamentIn, account_id: str) -> dict[str, Any]:
        now = _now()
        item = {
            "id": uuid4().hex,
            "account_id": account_id,
            "workspace_id": workspace_id,
            "name": body.name.strip(),
            "category": body.category.strip(),
            "created_at": now,
            "updated_at": now,
        }
        self.tournament_repo.put(item)
        return self._map_tournament(item)

    def update_tournament(
        self, tournament_id: str, workspace_id: str, account_id: str, body: TournamentIn
    ) -> dict[str, Any] | None:
        if not self._tournament(tournament_id, workspace_id, account_id):
            return None
        self.tournament_repo.update(
            tournament_id,
            account_id,
            {"name": body.name.strip(), "category": body.category.strip(), "updated_at": _now()},
        )
        return self.get_tournament(tournament_id, workspace_id, account_id)

    def delete_tournament(self, tournament_id: str, workspace_id: str, account_id: str) -> bool:
        """Cascade: the matches leave the competition (a match on the calendar or with details stays as an event,
        the others are deleted) and the roster goes first, the tournament last so a retry still works."""
        if not self._tournament(tournament_id, workspace_id, account_id):
            return False
        if self.events is not None:
            self.events.writes.check()  # frozen: nothing is deleted
            for event in self.events.repo.list_by_competition(tournament_id, account_id):
                self.events.remove_from_competition(event["id"], account_id)
        for entry in self.roster_repo.list_by_tournament(tournament_id, account_id):
            self.roster_repo.delete(entry["id"], account_id)
        self.tournament_repo.delete(tournament_id, account_id)
        return True

    def my_tournaments(self, user_id: str, workspace_id: str, account_id: str) -> list[dict[str, Any]]:
        """Tournaments where the caller is rostered, with their roster entry id."""
        out = []
        for entry in self.roster_repo.list_by_user(user_id, account_id):
            if entry.get("workspace_id") != workspace_id:
                continue
            tournament = self._tournament(entry["tournament_id"], workspace_id, account_id)
            if tournament:
                out.append({"rosterEntryId": entry["id"], "tournament": self._map_tournament(tournament)})
        return out

    # ── Roster ───────────────────────────────────────────────────────

    def list_roster(self, tournament_id: str, workspace_id: str, account_id: str) -> list[dict[str, Any]] | None:
        if not self._tournament(tournament_id, workspace_id, account_id):
            return None
        items = self.roster_repo.list_by_tournament(tournament_id, account_id)
        items.sort(key=lambda i: i.get("created_at", ""))
        return [self._map_roster(i) for i in items]

    def add_roster_entry(
        self, tournament_id: str, workspace_id: str, account_id: str, body: RosterEntryIn
    ) -> dict[str, Any] | None:
        if not self._tournament(tournament_id, workspace_id, account_id):
            return None
        taken = self._rostered_user_ids(tournament_id, account_id)
        return self._add_roster_entry(tournament_id, workspace_id, account_id, body, taken)

    def bulk_add_roster(
        self, tournament_id: str, workspace_id: str, account_id: str, body: RosterBulkIn
    ) -> dict[str, Any] | None:
        """Add each row independently; one bad row does not block the rest."""
        if not self._tournament(tournament_id, workspace_id, account_id):
            return None
        taken = self._rostered_user_ids(tournament_id, account_id)
        results = []
        for index, row in enumerate(body.entries):
            try:
                entry = self._add_roster_entry(tournament_id, workspace_id, account_id, row, taken)
                results.append({"index": index, "ok": True, "entry": entry})
            except ValueError as e:
                results.append({"index": index, "ok": False, "error": str(e)})
        added = sum(1 for r in results if r["ok"])
        return {"results": results, "added": added, "failed": len(results) - added}

    def update_roster_entry(
        self, tournament_id: str, entry_id: str, workspace_id: str, account_id: str, body: RosterEntryUpdate
    ) -> dict[str, Any] | None:
        entry = self._roster_entry(tournament_id, entry_id, workspace_id, account_id)
        if not entry:
            return None
        updates: dict[str, Any] = {}
        fields = body.model_fields_set
        if "number" in fields:
            updates["number"] = body.number
        if "position" in fields and body.position is not None:
            updates["position"] = body.position
        if "guest_name" in fields and body.guest_name is not None:
            if entry.get("user_id"):
                raise ValueError("A rostered user has no guest name")
            name = body.guest_name.strip()
            if not name:
                raise ValueError("Guest name cannot be empty")
            updates["guest_name"] = name
        if updates:
            updates["updated_at"] = _now()
            self.roster_repo.update(entry_id, account_id, updates)
            if "guest_name" in updates and self.events is not None:
                self.events.resync_lineups_of_entry(tournament_id, entry_id, account_id)
        return self._map_roster(self.roster_repo.get(entry_id, account_id))

    def remove_roster_entry(self, tournament_id: str, entry_id: str, workspace_id: str, account_id: str) -> bool:
        if not self._roster_entry(tournament_id, entry_id, workspace_id, account_id):
            return False
        # Drop the player from saved lineups so stats don't count a ghost (each match event is written and mirrored).
        if self.events is not None:
            self.events.strip_roster_entry(tournament_id, entry_id, account_id)
        self.roster_repo.delete(entry_id, account_id)
        return True

    # ── Internals ────────────────────────────────────────────────────

    def _tournament(self, tournament_id: str, workspace_id: str, account_id: str) -> dict[str, Any] | None:
        item = self.tournament_repo.get(tournament_id, account_id)
        if not item or item.get("workspace_id") != workspace_id:
            return None
        return item

    def _roster_entry(
        self, tournament_id: str, entry_id: str, workspace_id: str, account_id: str
    ) -> dict[str, Any] | None:
        entry = self.roster_repo.get(entry_id, account_id)
        if not entry or entry.get("tournament_id") != tournament_id or entry.get("workspace_id") != workspace_id:
            return None
        return entry

    def _rostered_user_ids(self, tournament_id: str, account_id: str) -> set[str]:
        return {
            r["user_id"] for r in self.roster_repo.list_by_tournament(tournament_id, account_id) if r.get("user_id")
        }

    def _add_roster_entry(
        self, tournament_id: str, workspace_id: str, account_id: str, body: RosterEntryIn, taken_user_ids: set[str]
    ) -> dict[str, Any]:
        user_id, guest_name = normalize_roster_identity(body.user_id, body.guest_name)
        if user_id and user_id in taken_user_ids:
            raise ValueError("This user is already in the roster of this tournament")
        now = _now()
        item: dict[str, Any] = {
            "id": uuid4().hex,
            "account_id": account_id,
            "workspace_id": workspace_id,
            "tournament_id": tournament_id,
            "number": body.number,
            "position": body.position.strip(),
            "created_at": now,
            "updated_at": now,
        }
        # user_id keys a sparse GSI, so guests must not carry the attribute at all.
        if user_id:
            item["user_id"] = user_id
        else:
            item["guest_name"] = guest_name
        self.roster_repo.put(item)
        if user_id:
            taken_user_ids.add(user_id)
        return self._map_roster(item)

    @staticmethod
    def _map_tournament(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": item["id"],
            "workspaceId": item.get("workspace_id"),
            "name": item.get("name"),
            "category": item.get("category", ""),
            "createdAt": item.get("created_at"),
        }

    @staticmethod
    def _map_roster(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": item["id"],
            "tournamentId": item.get("tournament_id"),
            "userId": item.get("user_id"),
            "guestName": item.get("guest_name"),
            "number": item.get("number"),
            "position": item.get("position", ""),
        }

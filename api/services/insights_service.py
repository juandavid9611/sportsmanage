"""Role-scoped pillar insights. Scope comes ONLY from the caller's memberships (read from DynamoDB).

Notes: `clock` must return an aware datetime; team rankings include ex-members who still have rows in the matches."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable

from core.participation import is_booker_row
from core.insights import (
    ScopeError, Scope, player_competitive, player_training, resolve_scope, team_competitive, team_training, window_tours,
)

PILLARS = ("competitive", "training")
KIND = {"competitive": "match", "training": "training"}


class UnknownPillar(Exception):
    pass


def _plain(value: Any) -> Any:
    """Make a card JSON-serializable: DynamoDB Decimals become int (whole) or float."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


class InsightsService:
    def __init__(self, tour_svc, participation_repo, user_svc, membership_svc,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc), *,
                 event_reads=None, event_repo=None) -> None:
        self._tours = tour_svc
        self._event_reads = event_reads
        self._event_repo = event_repo
        self._participations = participation_repo
        self._users = user_svc
        self._memberships = membership_svc
        self._clock = clock

    def get(self, pillar: str, *, user_id: str, account_id: str, workspace_id: str | None = None,
            days: int = 90) -> dict[str, Any]:
        if pillar not in PILLARS:
            raise UnknownPillar(pillar)
        scope = resolve_scope(self._memberships.get_user_account_memberships(user_id, account_id), account_id, workspace_id)
        now = self._clock()
        tours = self._window_tours(pillar, account_id, now, days, scope)
        if scope.kind == "self":
            rows = [r for r in self._participations.list_by_user(user_id, account_id) if is_booker_row(r)]
            cards = self._self_cards(pillar, user_id, tours, rows)
        else:
            rows = [r for r in self._participations.list_by_account(account_id) if is_booker_row(r)]
            cards = self._team_cards(pillar, tours, rows, account_id, scope)
        return _plain({
            "pillar": pillar,
            "scope": {"kind": scope.kind, "workspaceIds": sorted(scope.workspace_ids) if scope.workspace_ids else None},
            "windowDays": days,
            "generatedAt": now.isoformat(),
            "cards": cards,
        })

    def _window_tours(self, pillar: str, account_id: str, now: datetime, days: int, scope: Scope):
        """The pillar's events in the window, from Tour or (EVENT_READS) from the Event mirror."""
        def window(tours):
            return window_tours(tours, now=now, days=days, kind=KIND[pillar], workspace_ids=scope.workspace_ids)

        if self._event_reads is None or self._event_repo is None:
            return window(self._tours.list_tours(account_id))
        since = (now - timedelta(days=days)).astimezone(timezone.utc).replace(microsecond=0).isoformat()
        until = (now + timedelta(seconds=1)).astimezone(timezone.utc).replace(microsecond=0).isoformat()
        return self._event_reads.read(
            f"insights_{pillar}", account_id,
            load_tours=lambda: self._tours.list_tours(account_id),
            load_events=lambda: self._event_repo.list_by_account_window(account_id, since, until),
            compute=window,
        )

    @staticmethod
    def _self_cards(pillar, user_id, tours, rows):
        if pillar == "competitive":
            return [{"id": "player", "kind": "stats", "stats": player_competitive(user_id, tours, rows)}]
        return [{"id": "attendance", "kind": "stats", "stats": player_training(user_id, tours, rows)}]

    def _team_cards(self, pillar, tours, rows, account_id, scope: Scope):
        if pillar == "competitive":
            return team_competitive(tours, rows)
        roster, member_workspaces = self._roster(account_id, scope)
        return team_training(tours, rows, roster, member_workspaces=member_workspaces)

    def _roster(self, account_id: str, scope: Scope) -> tuple[dict[str, str], dict[str, frozenset[str]]]:
        """Active members in scope and the workspaces (within scope) each belongs to.

        One `list_users` call for the whole account; a user counts only through their ACTIVE `memberships` whose
        workspace is in scope (account-wide: any active membership), and is dropped when none is."""
        roster: dict[str, str] = {}
        member_workspaces: dict[str, frozenset[str]] = {}
        for user in self._users.list_users(account_id, group=None, include_disabled=False):
            active = {m.get("workspace_id") for m in user.get("memberships") or [] if m.get("workspace_id")}
            if scope.workspace_ids is not None:
                active &= scope.workspace_ids
            if not active:
                continue
            roster[user["id"]] = user.get("name") or ""
            member_workspaces[user["id"]] = frozenset(active)
        return roster, member_workspaces

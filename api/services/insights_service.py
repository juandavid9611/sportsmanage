"""Role-scoped pillar insights. Scope comes ONLY from the caller's memberships (read from DynamoDB)."""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable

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
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._tours = tour_svc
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
        tours = window_tours(self._tours.list_tours(account_id), now=now, days=days, kind=KIND[pillar],
                             workspace_ids=scope.workspace_ids)
        if scope.kind == "self":
            rows = self._participations.list_by_user(user_id, account_id)
            cards = self._self_cards(pillar, user_id, tours, rows)
        else:
            rows = self._participations.list_by_account(account_id)
            cards = self._team_cards(pillar, tours, rows, account_id, scope)
        return _plain({
            "pillar": pillar,
            "scope": {"kind": scope.kind, "workspaceIds": sorted(scope.workspace_ids) if scope.workspace_ids else None},
            "windowDays": days,
            "generatedAt": now.isoformat(),
            "cards": cards,
        })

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

        `list_users(group=ws)` also returns users whose membership in `ws` is disabled, so a user counts for `ws`
        only if their ACTIVE `memberships` include it; account-wide, any active membership will do."""
        groups = [None] if scope.workspace_ids is None else sorted(scope.workspace_ids)
        roster: dict[str, str] = {}
        member_workspaces: dict[str, frozenset[str]] = {}
        for group in groups:
            for user in self._users.list_users(account_id, group=group, include_disabled=False):
                active = {m.get("workspace_id") for m in user.get("memberships") or [] if m.get("workspace_id")}
                if scope.workspace_ids is not None:
                    active &= scope.workspace_ids
                if group is not None and group not in active:
                    continue
                if not active:
                    continue
                roster[user["id"]] = user.get("name") or ""
                member_workspaces[user["id"]] = frozenset(active)
        return roster, member_workspaces

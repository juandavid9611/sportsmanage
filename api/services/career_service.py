"""Sporting career ("trayectoria") of one person in the club, as a player and as a coach. Read-only.

The numbers are computed on read from what the club already records (Events, Participation rows, competitions and
their rosters); the rules are in core/career.py. Access is decided from memberships read from DynamoDB.

Access: the person and an active admin see the whole history (every category). A coach sees only the categories
where they are an ACTIVE coach today (role and status of each membership), and only people who are or were there.
An admin passes for any user id; for one outside the account the career is empty (every repo filters by account).

Known limits (same as the insights): it reads every event of the account (only the fields the career uses) and
filters in memory, so the cost grows with the club's history."""
from datetime import datetime, timezone
from typing import Any, Callable

from core.career import SCOPE_ALL, build_career, coach_may_view, viewer_scope


class CareerAccessDenied(Exception):
    """The caller may not read this person's career."""


class CareerService:
    def __init__(self, event_repo, participation_repo, roster_repo, competition_repo, workspace_repo,
                 membership_svc, clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._events = event_repo
        self._participations = participation_repo
        self._roster = roster_repo
        self._competitions = competition_repo
        self._workspaces = workspace_repo
        self._memberships = membership_svc
        self._clock = clock

    def get(self, target_id: str, *, viewer_id: str, account_id: str) -> dict[str, Any]:
        target_memberships = self._memberships.get_user_account_memberships(target_id, account_id)
        scope = SCOPE_ALL
        if target_id != viewer_id:
            viewer_memberships = self._memberships.get_user_account_memberships(viewer_id, account_id)
            scope = viewer_scope(viewer_id, target_id, viewer_memberships, account_id)
            if scope is False:
                raise CareerAccessDenied()
        career = build_career(
            target_id,
            events=self._events.list_career_events(account_id),
            rows=self._participations.list_by_user(target_id, account_id),
            roster_entries=self._roster.list_by_user(target_id, account_id),
            competitions=self._competitions.list_by_account(account_id),
            workspaces=self._workspaces.list_all(account_id),
            memberships=target_memberships,
            now=self._clock(),
            workspace_ids=scope,
        )
        if scope is not SCOPE_ALL and not coach_may_view(scope, target_memberships, career):
            raise CareerAccessDenied()
        return career

"""The board of whoever reviews: what each coach submitted, planned and trained in some weeks. It gives the facts, one
row per coach and category; the sums (loads, contents) are made by the web, with the same rules as the week."""
from datetime import date, datetime, timedelta, timezone
from typing import Any

from core.microcycle import submission_deadline
from repositories.microcycle_repo_ddb import MicrocycleRepo
from repositories.season_plan_repo_ddb import SeasonPlanRepo
from repositories.training_session_repo_ddb import TrainingSessionRepo
from services.club_dates import event_start_to_local_date
from services.plan_history import PlanHistory, active_coaches, reviewed_categories
from services.training_session_service import TrainingSessionService
from services.week_review_service import WeekReviewService

MAX_WEEKS = 16
FIRST_DAY = "2000-01-01"
WEEK = timedelta(days=7)
# Moment of the game -> where the season keeps what it says about it.
MOMENTS = {"attack": ["attack"], "to_defense": ["to_defense"], "defense": ["defense"], "to_attack": ["to_attack"],
           "set_piece": ["set_piece_for", "set_piece_against"]}
CONTENTS = ("tactical", "technical", "physical", "psychological", "set_pieces")


def _monday(day: str) -> date:
    value = date.fromisoformat(day)
    return value - timedelta(days=value.weekday())


class TrainingOverviewService:
    def __init__(self, weeks: MicrocycleRepo, sessions: TrainingSessionRepo, seasons: SeasonPlanRepo,
                 history: PlanHistory, memberships, workspaces):
        self.weeks = weeks
        self.sessions = sessions
        self.seasons = seasons
        self.log = history
        self.memberships = memberships
        self.workspaces = workspaces

    def overview(self, account_id: str, user_id: str, since: str, until: str, tz: str,
                 settings: dict[str, Any]) -> list[dict[str, Any]]:
        first, last = _monday(since), _monday(until)
        if not first <= last < first + MAX_WEEKS * WEEK:
            raise ValueError(f"Choose between 1 and {MAX_WEEKS} weeks")
        mondays = [first + n * WEEK for n in range((last - first).days // 7 + 1)]
        categories = reviewed_categories(self.memberships, self.workspaces, user_id, account_id)
        sessions = self._sessions(account_id, mondays, tz) if categories else {}

        out = []
        for workspace_id, name in categories.items():
            weeks = self.weeks.list_overlapping(workspace_id, account_id, FIRST_DAY,
                                                (last + timedelta(days=6)).isoformat())
            seasons = self.seasons.list_by_workspace(workspace_id, account_id)
            authors = {author for category, author in sessions if category == workspace_id}
            planning = {w["created_by"] for w in weeks if _monday(w["start_date"]) >= first}
            for coach in sorted(active_coaches(self.memberships, workspace_id, account_id) | planning | authors):
                own_seasons = [s for s in seasons if s["created_by"] == coach]
                own_weeks = [w for w in weeks if w["created_by"] == coach]
                out.append({
                    "workspaceId": workspace_id, "workspaceName": name, "coachId": coach,
                    "started": bool(own_seasons or own_weeks),
                    "weeks": self._compliance(mondays, own_weeks, own_seasons, tz, settings),
                    "sessions": sessions.get((workspace_id, coach), []),
                    "seasons": [self._season(s) for s in own_seasons
                                if s["start_date"] <= (last + timedelta(days=6)).isoformat()
                                and s["end_date"] >= first.isoformat()],
                })
        people = self.log.names({row["coachId"] for row in out})
        return [{**row, "coachName": people.get(row["coachId"], "")} for row in out]

    @staticmethod
    def _compliance(mondays: list[date], weeks: list[dict[str, Any]], seasons: list[dict[str, Any]], tz: str,
                    settings: dict[str, Any]) -> list[dict[str, Any]]:
        """One entry per week the coach had to submit. Nobody owes the weeks out of their season or, without a
        season, the ones before the first they planned."""
        by_monday: dict[date, dict[str, Any]] = {}
        for week in weeks:
            by_monday.setdefault(_monday(week["start_date"]), week)
        starts = min(by_monday, default=None)
        now, out = datetime.now(timezone.utc), []
        for monday in mondays:
            week = by_monday.get(monday)
            sunday = (monday + timedelta(days=6)).isoformat()
            if seasons:
                expected = any(s["start_date"] <= sunday and s["end_date"] >= monday.isoformat() for s in seasons)
            else:
                expected = starts is not None and monday >= starts
            if not week and not expected:
                continue
            deadline = submission_deadline(date.fromisoformat(week["start_date"]) if week else monday,
                                           settings["deadlineWeekday"], settings["deadlineTime"], tz)
            out.append({"monday": monday.isoformat(), "weekId": week["id"] if week else None,
                        **WeekReviewService.inbox_state(week, deadline, now)})
        return out

    def _sessions(self, account_id: str, mondays: list[date], tz: str) -> dict[tuple[str, str], list[dict[str, Any]]]:
        first, end = mondays[0].isoformat(), (mondays[-1] + timedelta(days=6)).isoformat()
        out: dict[tuple[str, str], list[dict[str, Any]]] = {}
        # A day earlier: the stored instant and the day of the club can differ.
        for item in self.sessions.list_since(account_id, (mondays[0] - timedelta(days=1)).isoformat()):
            day = event_start_to_local_date(item["date"], tz)
            if not first <= day <= end or not item.get("created_by"):
                continue
            view = TrainingSessionService._map(item, summary=True)
            row = {k: view[k] for k in ("id", "title", "date", "status", "expectedRpe", "result")}
            row["exercises"] = [{k: e[k] for k in ("durationMinutes", "content", "moment")} for e in view["exercises"]]
            out.setdefault((item["workspace_id"], item["created_by"]), []).append({**row, "day": day})
        for rows in out.values():
            rows.sort(key=lambda row: row["date"])
        return out

    @staticmethod
    def _season(item: dict[str, Any]) -> dict[str, Any]:
        principles = item.get("principles") or {}
        return {
            "id": item["id"], "startDate": item["start_date"], "endDate": item["end_date"], "stage": item.get("stage"),
            # The moments of the game the season says something about.
            "moments": [moment for moment, keys in MOMENTS.items()
                        if any((principles.get(k) or "").strip() for k in keys)],
            "mesocycles": [{"startDate": m["start_date"], "endDate": m["end_date"],
                            "content": {key: int((m.get("content") or {}).get(key) or 0) for key in CONTENTS}}
                           for m in item.get("mesocycles", [])],
        }

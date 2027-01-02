"""Training weeks: a coach plans the days of one category between two dates and hangs sessions on them.

The week belongs to its author, like a session. Matches and calendar trainings are read from the club events, so a week
always shows the calendar as it is today.
"""
import hashlib
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from api.schemas.microcycles import WeekCreateIn, WeekFields, WeekUpdateIn
from api.schemas.training_sessions import SessionIn
from core.microcycle import DAYS_AFTER_MATCH, LOOK_AHEAD_DAYS, days_between, describe_day, parse_week
from repositories.microcycle_repo_ddb import EDITABLE_STATUSES, MicrocycleRepo
from repositories.training_diagram_repo_ddb import TrainingDiagramRepo
from repositories.training_session_repo_ddb import StatusConflict, TrainingSessionRepo
from services.club_dates import DEFAULT_TIMEZONE, event_start_to_local_date
from services.training_session_service import (
    InvalidTransition,
    NotAllowed,
    TrainingSessionService,
    build_session,
    ensure_author,
    stored_hashes,
)

MAX_TRANSACTION_OPS = 100
MAX_TRANSACTION_DIAGRAM_BYTES = 3_500_000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def account_timezone(account: dict[str, Any] | None) -> str:
    name = ((account or {}).get("settings") or {}).get("timezone") or DEFAULT_TIMEZONE
    try:
        ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        return DEFAULT_TIMEZONE
    return name


def move_date(value: str, days: int, tz: str) -> str:
    """The same local time, `days` later."""
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        return (moment + timedelta(days=days)).isoformat()
    local = moment.astimezone(ZoneInfo(tz)) + timedelta(days=days)
    return local.astimezone(timezone.utc).isoformat()


class MicrocycleService:
    def __init__(self, repo: MicrocycleRepo, sessions: TrainingSessionRepo, diagrams: TrainingDiagramRepo, events):
        self.repo = repo
        self.sessions = sessions
        self.diagrams = diagrams
        self.events = events

    # ── reads ──

    def calendar(self, workspace_id: str, account_id: str, tz: str, since: str, until: str) -> list[dict[str, Any]]:
        """Each day with its match-day label, its matches and the trainings of the calendar."""
        first, last = parse_week(since, until)
        zone = ZoneInfo(tz)
        lower = datetime.combine(first - timedelta(days=DAYS_AFTER_MATCH), time.min, zone).astimezone(timezone.utc)
        upper = datetime.combine(last + timedelta(days=LOOK_AHEAD_DAYS + 1), time.min, zone).astimezone(timezone.utc)
        matches: dict[date, list[dict]] = {}
        trainings: dict[date, list[dict]] = {}
        for event in self._events(workspace_id, account_id, lower.isoformat(), upper.isoformat()):
            target = {"match": matches, "training": trainings}.get(event.get("type"))
            if target is None or not event.get("start_at"):
                continue
            day = date.fromisoformat(event_start_to_local_date(event["start_at"], tz))
            target.setdefault(day, []).append({
                "id": event["id"], "title": event.get("title", ""), "start": event["start_at"],
                "location": event.get("location") or "", "allDay": bool(event.get("all_day")),
            })
        return [{**describe_day(day, matches), "matches": matches.get(day, []), "trainings": trainings.get(day, [])}
                for day in days_between(first, last)]

    def matches(self, workspace_id: str, account_id: str, tz: str, first: date, last: date) -> list[dict[str, Any]]:
        zone = ZoneInfo(tz)
        lower = datetime.combine(first, time.min, zone).astimezone(timezone.utc)
        upper = datetime.combine(last + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
        found = [{"id": e["id"], "title": e.get("title", ""), "start": e["start_at"],
                  "date": event_start_to_local_date(e["start_at"], tz), "competitionId": e.get("competition_id")}
                 for e in self._events(workspace_id, account_id, lower.isoformat(), upper.isoformat())
                 if e.get("type") == "match" and e.get("start_at")]
        return sorted((m for m in found if first.isoformat() <= m["date"] <= last.isoformat()),
                      key=lambda m: m["start"])

    def _events(self, workspace_id: str, account_id: str, since: str, until: str) -> list[dict[str, Any]]:
        out, key = [], None
        while True:
            page, key = self.events.list_by_workspace(workspace_id, account_id, since, until, limit=200, start_key=key)
            out.extend(page)
            if not key:
                return out

    def list_weeks(self, workspace_id: str, account_id: str, since: str, until: str) -> list[dict[str, Any]]:
        for value in (since, until):
            try:
                date.fromisoformat(value)
            except ValueError as e:
                raise ValueError("Dates must be YYYY-MM-DD") from e
        return [self._map(i) for i in self.repo.list_overlapping(workspace_id, account_id, since, until)]

    def get_week(self, week_id: str, workspace_id: str, account_id: str, tz: str) -> dict[str, Any] | None:
        item = self.repo.get_in(week_id, workspace_id, account_id)
        if not item:
            return None
        planned = {d["date"]: d for d in item.get("days", [])}
        days = []
        for day in self.calendar(workspace_id, account_id, tz, item["start_date"], item["end_date"]):
            plan = planned.get(day["date"], {})
            days.append({**day, "orientation": plan.get("orientation"), "load": plan.get("load"),
                         "note": plan.get("note", "")})
        sessions = []
        for raw in self.sessions.get_many(sorted(item.get("session_ids") or []), account_id):
            session = TrainingSessionService._map(raw, summary=True)
            sessions.append({**session, "day": event_start_to_local_date(raw["date"], tz),
                             "eventStart": self._event_start(raw.get("event_id"), workspace_id, account_id)})
        sessions.sort(key=lambda s: (s["day"], s["date"], s["id"]))
        matches = {m["id"] + "@" + day["date"] for day in days for m in day["matches"]}
        moved = item["status"] in ("sent", "approved") and matches != set(item.get("submitted_matches") or [])
        return {**self._map(item), "days": days, "sessions": sessions, "matchesChanged": moved}

    def _event_start(self, event_id: str | None, workspace_id: str, account_id: str) -> str | None:
        event = self.events.get(event_id, account_id) if event_id else None
        return event.get("start_at") if event and event.get("workspace_id") == workspace_id else None

    # ── writes ──

    def create_week(self, workspace_id: str, account_id: str, body: WeekCreateIn, user_id: str, tz: str) -> dict:
        first, last = parse_week(body.start_date, body.end_date)
        now = _now()
        # Same author, category and first day -> same id, so a double click cannot store the week twice.
        week_id = hashlib.sha256(f"{workspace_id}|{user_id}|{body.start_date}".encode()).hexdigest()[:32]
        fields = self._fields(body)
        planned: list[SessionIn] = [
            SessionIn(title=s.title, date=s.date, location=s.location, objective=s.objective, event_id=s.event_id)
            for s in body.sessions]
        if body.copy_from:
            source = self.repo.get_in(body.copy_from, workspace_id, account_id)
            if not source:
                return None
            copied_fields, planned = self._copy(source, first, last, account_id, tz)
            fields = {**fields, **copied_fields}
        for session in planned:
            self._check_session(session, first, last, workspace_id, account_id, tz)
        built = [build_session(s, workspace_id, account_id, user_id, microcycle_id=week_id) for s in planned]
        item = {
            "id": week_id, "account_id": account_id, "workspace_id": workspace_id, **fields, "status": "draft",
            "version": 1, "created_by": user_id, "created_at": now, "updated_at": now,
            **({"session_ids": {s["id"] for s, _ in built}} if built else {}),
        }
        ops = [self.repo.create_op(item)]
        for session, rows in built:
            ops += self.sessions.create_ops(session, rows)
        stored = sum(len(row["body"]) for _, rows in built for row in rows)
        if len(ops) > MAX_TRANSACTION_OPS or stored > MAX_TRANSACTION_DIAGRAM_BYTES:
            raise ValueError("The week is too large to copy at once; copy its sessions one by one")
        try:
            self.sessions.write(ops)
        except StatusConflict as e:
            raise StatusConflict("You already have a week that starts that day") from e
        return self.get_week(week_id, workspace_id, account_id, tz)

    def _copy(self, source: dict[str, Any], first: date, last: date, account_id: str, tz: str):
        """The texts, the days and the sessions of `source` moved to start on `first`. What falls after `last` stays
        out. The calendar link is not copied: the new week has its own trainings."""
        shift = (first - date.fromisoformat(source["start_date"])).days
        end = last.isoformat()

        def moved(day: str) -> str:
            return (date.fromisoformat(day) + timedelta(days=shift)).isoformat()

        fields = {k: source.get(k, "") for k in ("objective", "principles", "set_pieces")}
        fields["days"] = [{**d, "date": moved(d["date"])} for d in source.get("days", []) if moved(d["date"]) <= end]
        sessions = []
        for raw in self.sessions.get_many(sorted(source.get("session_ids") or []), account_id):
            new_date = move_date(raw["date"], shift, tz)
            if not first.isoformat() <= event_start_to_local_date(new_date, tz) <= end:
                continue
            drawings = self.diagrams.get_for_session(raw["id"], list(stored_hashes(raw)), account_id)
            exercises = [{**{k: v for k, v in e.items() if k != "diagram_hash"},
                          "diagram": drawings.get(e["id"], e.get("diagram"))} for e in raw.get("exercises", [])]
            sessions.append(SessionIn(title=raw["title"], date=new_date, location=raw.get("location", ""),
                                      team_group=raw.get("team_group", ""), objective=raw.get("objective", ""),
                                      expected_rpe=raw.get("expected_rpe"), exercises=exercises))
        return fields, sessions

    def update_week(self, week_id: str, workspace_id: str, account_id: str, body: WeekUpdateIn, user_id: str,
                    tz: str) -> dict[str, Any] | None:
        item = self._editable(week_id, workspace_id, account_id, user_id)
        if not item:
            return None
        first, last = parse_week(body.start_date, body.end_date)
        if item["updated_at"] != body.updated_at:
            raise StatusConflict("Somebody saved this week after you opened it, reload and retry")
        for raw in self.sessions.get_many(sorted(item.get("session_ids") or []), account_id):
            if not first.isoformat() <= event_start_to_local_date(raw["date"], tz) <= last.isoformat():
                raise ValueError(f"The session '{raw['title']}' would be out of the week")
        self.sessions.write([self.repo.update_op(item, {**self._fields(body), "updated_at": _now()})])
        return self.get_week(week_id, workspace_id, account_id, tz)

    def delete_week(self, week_id: str, workspace_id: str, account_id: str, user_id: str) -> bool:
        """Its sessions are kept, on their own. A week that was submitted once has a history and stays."""
        item = self._editable(week_id, workspace_id, account_id, user_id)
        if not item:
            return False
        if item.get("submitted_at"):
            raise InvalidTransition("A week that was already submitted cannot be deleted")
        ids = sorted(item.get("session_ids") or [])
        self.sessions.write([self.repo.delete_op(item), *(self.sessions.unlink_op(i, week_id, _now()) for i in ids)])
        return True

    def add_session(self, week_id: str, session_id: str, workspace_id: str, account_id: str, user_id: str,
                    tz: str) -> dict[str, Any] | None:
        """Hang an existing session on the week."""
        item = self._editable(week_id, workspace_id, account_id, user_id)
        session = self._session(session_id, workspace_id, account_id, user_id)
        if not item or not session:
            return None
        if session.get("microcycle_id") == week_id:
            return self.get_week(week_id, workspace_id, account_id, tz)
        if session.get("microcycle_id"):
            raise InvalidTransition("The session already belongs to another week")
        day = event_start_to_local_date(session["date"], tz)
        if not item["start_date"] <= day <= item["end_date"]:
            raise ValueError("The session is out of the dates of the week")
        self.sessions.write([self.repo.link_op(week_id, account_id, session_id),
                             self.sessions.link_op(session, week_id, _now())])
        return self.get_week(week_id, workspace_id, account_id, tz)

    def remove_session(self, week_id: str, session_id: str, workspace_id: str, account_id: str, user_id: str,
                       tz: str) -> dict[str, Any] | None:
        """Take a session out of the week; the session is kept."""
        item = self._editable(week_id, workspace_id, account_id, user_id)
        if not item or session_id not in (item.get("session_ids") or set()):
            return None
        self.sessions.write([self.repo.unlink_op(week_id, account_id, session_id),
                             self.sessions.unlink_op(session_id, week_id, _now())])
        return self.get_week(week_id, workspace_id, account_id, tz)

    # ── helpers ──

    def _check_session(self, session: SessionIn, first: date, last: date, workspace_id: str, account_id: str, tz: str):
        try:
            day = event_start_to_local_date(session.date, tz)
        except (ValueError, OverflowError) as e:
            raise ValueError("Invalid session date") from e
        if not first.isoformat() <= day <= last.isoformat():
            raise ValueError("A session is out of the dates of the week")
        if session.event_id:
            event = self.events.get(session.event_id, account_id)
            if not event or event.get("workspace_id") != workspace_id:
                raise ValueError("The calendar event does not exist in this category")

    @staticmethod
    def _fields(body: WeekFields) -> dict[str, Any]:
        fields = body.model_dump(include=set(WeekFields.model_fields))
        days = {d["date"]: d for d in fields["days"] if fields["start_date"] <= d["date"] <= fields["end_date"]}
        return {**fields, "days": [days[k] for k in sorted(days)]}

    def _editable(self, week_id: str, workspace_id: str, account_id: str, user_id: str) -> dict[str, Any] | None:
        item = self.repo.get_in(week_id, workspace_id, account_id)
        if not item:
            return None
        if item["created_by"] != user_id:
            raise NotAllowed("Only the author can change this week")
        if item["status"] not in EDITABLE_STATUSES:
            raise InvalidTransition(f"A week in status '{item['status']}' cannot be changed")
        return item

    def _session(self, session_id: str, workspace_id: str, account_id: str, user_id: str) -> dict[str, Any] | None:
        session = self.sessions.get(session_id, account_id)
        if not session or session.get("workspace_id") != workspace_id:
            return None
        ensure_author(session, user_id)
        if session["status"] not in EDITABLE_STATUSES:
            raise InvalidTransition(f"A session in status '{session['status']}' cannot join a week")
        return session

    @staticmethod
    def _map(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": item["id"], "workspaceId": item["workspace_id"], "startDate": item["start_date"],
            "endDate": item["end_date"], "type": item.get("type"), "objective": item.get("objective", ""),
            "matchPlan": item.get("match_plan", ""), "principles": item.get("principles", ""),
            "setPieces": item.get("set_pieces", ""), "status": item["status"], "version": int(item.get("version", 1)),
            "sessionIds": sorted(item.get("session_ids") or []), "submittedAt": item.get("submitted_at"),
            "late": item.get("late", False), "reviewComment": item.get("review_comment"),
            "reviewedBy": item.get("reviewed_by"), "reviewedAt": item.get("reviewed_at"),
            "selfReviewed": item.get("self_reviewed", False),
            "createdBy": item["created_by"], "createdAt": item["created_at"], "updatedAt": item["updated_at"],
        }

"""Submitting a training week and reviewing it. The week and its sessions change status together, all or nothing."""
from datetime import date, datetime, timezone
from typing import Any

from api.schemas.microcycles import CommentIn, NewVersionIn, SubmitIn, WeekReviewIn
from core.microcycle import submission_deadline
from repositories.microcycle_repo_ddb import EDITABLE_STATUSES, MicrocycleRepo
from repositories.plan_review_repo_ddb import PlanReviewRepo
from repositories.training_session_repo_ddb import StatusConflict, TrainingSessionRepo
from repositories.user_repo_ddb import stored_name
from services.club_dates import event_start_to_local_date
from services.microcycle_service import MicrocycleService
from services.training_session_service import APPROVED, DRAFT, REJECTED, SENT, InvalidTransition, NotAllowed

REVIEWER_ROLES = ("admin", "team_owner")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class WeekReviewService:
    def __init__(self, weeks: MicrocycleService, repo: MicrocycleRepo, sessions: TrainingSessionRepo,
                 reviews: PlanReviewRepo, memberships, workspaces, users, notices):
        self.weeks = weeks
        self.repo = repo
        self.sessions = sessions
        self.reviews = reviews
        self.memberships = memberships
        self.workspaces = workspaces
        self.users = users
        self.notices = notices

    # ── the three steps ──

    def submit(self, week_id: str, workspace_id: str, account_id: str, body: SubmitIn, user_id: str, tz: str,
               settings: dict[str, Any]) -> dict[str, Any] | None:
        item = self.repo.get_in(week_id, workspace_id, account_id)
        if not item:
            return None
        if item["created_by"] != user_id:
            raise NotAllowed("Only the author can submit this week")
        if item["status"] == SENT:  # a double click: it is already submitted
            return self.weeks.get_week(week_id, workspace_id, account_id, tz)
        if item["status"] not in EDITABLE_STATUSES:
            raise InvalidTransition(f"A week in status '{item['status']}' cannot be submitted")
        self._ensure_fresh(item, body.updated_at)
        sessions = self._sessions(item, account_id)
        self._ensure_complete(item, sessions, tz)
        now = _now()
        deadline = submission_deadline(date.fromisoformat(item["start_date"]), settings["deadlineWeekday"],
                                       settings["deadlineTime"], tz)
        late = datetime.fromisoformat(now) > deadline
        calendar = self.weeks.calendar(workspace_id, account_id, tz, item["start_date"], item["end_date"])
        pending = [s for s in sessions if s["status"] in EDITABLE_STATUSES]
        self.sessions.write([
            self.repo.update_op(item, {
                "status": SENT, "submitted_at": now, "late": late, "updated_at": now,
                "first_submitted_at": item.get("first_submitted_at") or now,
                "submitted_matches": [m["id"] + "@" + day["date"] for day in calendar for m in day["matches"]],
            }, same_sessions=True),
            *(self.sessions.status_op(s, SENT, now, comment=None, reviewer=None) for s in pending),
            self.reviews.put_op(self._row(item, "submitted", user_id, now, late=late,
                                          sessions=[{"id": s["id"], "title": s["title"]} for s in pending])),
        ])
        self.notices.submitted(item, self._names({user_id}).get(user_id, ""))
        return self.weeks.get_week(week_id, workspace_id, account_id, tz)

    def review(self, week_id: str, workspace_id: str, account_id: str, body: WeekReviewIn, user_id: str, tz: str,
               *, allow_self_review: bool) -> dict[str, Any] | None:
        """Approve everything, or ask for changes: only the sessions named in the review go back to the coach, the
        other submitted ones are approved."""
        item = self.repo.get_in(week_id, workspace_id, account_id)
        if not item:
            return None
        own = item["created_by"] == user_id
        if own and not allow_self_review:
            raise NotAllowed("You cannot review your own week")
        if item["status"] != SENT:
            raise InvalidTransition(f"Only submitted weeks can be reviewed (current status '{item['status']}')")
        self._ensure_fresh(item, body.updated_at)
        sessions = self._sessions(item, account_id)
        sent = {s["id"]: s for s in sessions if s["status"] == SENT}
        flagged = {f.id: f.comment.strip() for f in body.sessions}
        comment = body.comment.strip()
        if body.approved and flagged:
            raise ValueError("An approved week has no sessions to change")
        if not body.approved and not flagged and not comment:
            raise ValueError("Say what has to change: a comment, or the sessions")
        if any(i not in sent for i in flagged):
            raise ValueError("Only submitted sessions of this week can go back")
        if not all(flagged.values()):
            raise ValueError("Each session that goes back needs a comment")
        now = _now()
        status = APPROVED if body.approved else REJECTED
        self.sessions.write([
            self.repo.update_op(item, {
                "status": status, "review_comment": comment, "reviewed_by": user_id, "reviewed_at": now,
                "self_reviewed": own, "updated_at": now,
            }, same_sessions=True),
            *(self.sessions.status_op(s, REJECTED if i in flagged else APPROVED, now,
                                      comment=flagged.get(i, ""), reviewer=user_id, self_reviewed=own)
              for i, s in sent.items()),
            self.reviews.put_op(self._row(
                item, "approved" if body.approved else "changes_requested", user_id, now, text=comment,
                self_reviewed=own,
                sessions=[{"id": i, "title": sent[i]["title"], "comment": c} for i, c in flagged.items()])),
        ])
        self.notices.reviewed(item, approved=body.approved, changes=len(flagged), reviewer_id=user_id)
        return self.weeks.get_week(week_id, workspace_id, account_id, tz)

    def new_version(self, week_id: str, workspace_id: str, account_id: str, body: NewVersionIn, user_id: str,
                    tz: str) -> dict[str, Any] | None:
        """Open an approved week again. The approved plan stays in the history; the sessions to change go back to
        draft (players stop seeing them until they are approved again) and the others stay approved."""
        item = self.repo.get_in(week_id, workspace_id, account_id)
        if not item:
            return None
        if item["created_by"] != user_id:
            raise NotAllowed("Only the author can change this week")
        if item["status"] != APPROVED:
            raise InvalidTransition("Only an approved week can have a new version")
        self._ensure_fresh(item, body.updated_at)
        sessions = {s["id"]: s for s in self._sessions(item, account_id)}
        chosen = set(body.session_ids)
        if chosen - sessions.keys():
            raise ValueError("A session does not belong to this week")
        now = _now()
        snapshot = {
            "week": {k: item.get(k) for k in ("start_date", "end_date", "type", "objective", "match_plan",
                                              "principles", "set_pieces", "days")},
            "sessions": [{
                **{k: s.get(k) for k in ("id", "title", "date", "location", "objective")},
                "exercises": [{k: e.get(k) for k in ("name", "duration_minutes", "instructions")}
                              for e in s.get("exercises", [])],
            } for s in sessions.values()],
        }
        self.sessions.write([
            self.repo.update_op(item, {"status": DRAFT, "version": int(item.get("version", 1)) + 1,
                                       "updated_at": now}, same_sessions=True),
            *(self.sessions.status_op(sessions[i], DRAFT, now, comment=None, reviewer=None) for i in sorted(chosen)),
            self.reviews.put_op(self._row(item, "new_version", user_id, now, snapshot=snapshot,
                                          sessions=[{"id": i, "title": sessions[i]["title"]} for i in sorted(chosen)])),
        ])
        return self.weeks.get_week(week_id, workspace_id, account_id, tz)

    # ── history and comments ──

    def history(self, week_id: str, workspace_id: str, account_id: str) -> list[dict[str, Any]] | None:
        if not self.repo.get_in(week_id, workspace_id, account_id):
            return None
        rows = self.reviews.list_for_week(week_id, account_id)
        names = self._names({r["author_id"] for r in rows})
        return [self._map(r, names) for r in rows]

    def comment(self, week_id: str, workspace_id: str, account_id: str, body: CommentIn,
                user_id: str) -> dict[str, Any] | None:
        item = self.repo.get_in(week_id, workspace_id, account_id)
        if not item:
            return None
        if body.reply_to:
            parent = self.reviews.get(body.reply_to, account_id)
            if not parent or parent["week_id"] != week_id or parent["kind"] != "comment" or parent.get("reply_to"):
                raise ValueError("The comment to answer does not exist")
        elif body.session_id and body.session_id not in (item.get("session_ids") or set()):
            raise ValueError("The session does not belong to this week")
        elif body.day and not item["start_date"] <= body.day <= item["end_date"]:
            raise ValueError("The day is out of the week")
        target = {k: v for k, v in (("reply_to", body.reply_to), ("session_id", body.session_id),
                                    ("exercise_id", body.exercise_id), ("day", body.day)) if v}
        row = self._row(item, "comment", user_id, _now(), text=body.text.strip(), resolved=False, **target)
        self.reviews.put(row)
        return self._map(row, self._names({user_id}))

    def resolve(self, week_id: str, comment_id: str, workspace_id: str, account_id: str, resolved: bool,
                user_id: str) -> dict[str, Any] | None:
        row = self.reviews.get(comment_id, account_id)
        if (not self.repo.get_in(week_id, workspace_id, account_id) or not row or row["week_id"] != week_id
                or row["kind"] != "comment"):
            return None
        self.reviews.set_resolved(comment_id, resolved, user_id, _now())
        return self._map({**row, "resolved": resolved}, self._names({row["author_id"]}))

    # ── inbox ──

    def inbox(self, account_id: str, user_id: str, since: str, until: str, tz: str,
              settings: dict[str, Any]) -> list[dict[str, Any]]:
        """Every coach of the categories the user reviews, with their week in the dates or its absence."""
        first = date.fromisoformat(since)
        date.fromisoformat(until)
        reviewed = [m["workspace_id"] for m in self.memberships.get_user_account_memberships(user_id, account_id)
                    if m.get("role") in REVIEWER_ROLES and (m.get("status") or "active") == "active"
                    and m.get("workspace_id")]
        names = {w["id"]: w.get("name", "") for w in self.workspaces.list_all(account_id)}
        now = datetime.now(timezone.utc)
        out = []
        for workspace_id in sorted(w for w in reviewed if w in names):
            weeks = self.repo.list_overlapping(workspace_id, account_id, since, until)
            coaches = {m["user_id"] for m in self.memberships.list_workspace_memberships(workspace_id)
                       if m.get("account_id") == account_id and m.get("role") == "coach"
                       and (m.get("status") or "active") == "active"}
            for week in weeks:
                deadline = submission_deadline(date.fromisoformat(week["start_date"]), settings["deadlineWeekday"],
                                               settings["deadlineTime"], tz)
                out.append({"coachId": week["created_by"], "week": self.weeks._map(week),
                            **self._inbox_state(week, deadline, now),
                            "workspaceId": workspace_id, "workspaceName": names[workspace_id]})
            deadline = submission_deadline(first, settings["deadlineWeekday"], settings["deadlineTime"], tz)
            for coach in sorted(coaches - {w["created_by"] for w in weeks}):
                out.append({"coachId": coach, "week": None, **self._inbox_state(None, deadline, now),
                            "workspaceId": workspace_id, "workspaceName": names[workspace_id]})
        people = self._names({row["coachId"] for row in out})
        return [{**row, "coachName": people.get(row["coachId"], "")} for row in out]

    @staticmethod
    def _inbox_state(week: dict[str, Any] | None, deadline: datetime, now: datetime) -> dict[str, Any]:
        submitted = bool(week and week.get("first_submitted_at"))
        if submitted and week["status"] != DRAFT:
            state = week["status"]
        elif submitted:
            state = REJECTED  # a new version being written: it was reviewed and will come back
        else:
            state = "missing" if now > deadline else "not_due"
        return {"state": state, "deadline": deadline.isoformat(), "late": bool(week and week.get("late"))}

    # ── helpers ──

    @staticmethod
    def _ensure_fresh(item: dict[str, Any], updated_at: str) -> None:
        if item["updated_at"] != updated_at:
            raise StatusConflict("The week changed after you opened it, reload and retry")

    def _sessions(self, item: dict[str, Any], account_id: str) -> list[dict[str, Any]]:
        ids = sorted(item.get("session_ids") or [])
        sessions = self.sessions.get_many(ids, account_id)
        if len(sessions) != len(ids):
            raise StatusConflict("The sessions of the week changed, reload and retry")
        return sorted(sessions, key=lambda s: (s["date"], s["id"]))

    @staticmethod
    def _ensure_complete(item: dict[str, Any], sessions: list[dict[str, Any]], tz: str) -> None:
        if not sessions:
            raise ValueError("The week has no sessions")
        for s in sessions:
            if not any((e.get("name") or "").strip() for e in s.get("exercises", [])):
                raise ValueError(f"The session '{s['title']}' has no exercises")
            if not item["start_date"] <= event_start_to_local_date(s["date"], tz) <= item["end_date"]:
                raise ValueError(f"The session '{s['title']}' is out of the dates of the week")

    def _row(self, item: dict[str, Any], kind: str, user_id: str, now: str, **extra: Any) -> dict[str, Any]:
        return {"id": self.reviews.new_id(item["id"], now), "account_id": item["account_id"],
                "workspace_id": item["workspace_id"], "week_id": item["id"], "version": int(item.get("version", 1)),
                "kind": kind, "author_id": user_id, "created_at": now, **extra}

    def _names(self, user_ids: set[str]) -> dict[str, str]:
        return {u["id"]: stored_name(u) for u in self.users.batch_get(sorted(user_ids))} if user_ids else {}

    @staticmethod
    def _map(row: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
        return {
            "id": row["id"], "kind": row["kind"], "version": int(row["version"]), "authorId": row["author_id"],
            "authorName": names.get(row["author_id"], ""), "createdAt": row["created_at"], "text": row.get("text", ""),
            "sessions": row.get("sessions", []), "late": row.get("late", False),
            "selfReviewed": row.get("self_reviewed", False), "replyTo": row.get("reply_to"),
            "sessionId": row.get("session_id"), "exerciseId": row.get("exercise_id"), "day": row.get("day"),
            "resolved": row.get("resolved", False), "snapshot": row.get("snapshot"),
        }

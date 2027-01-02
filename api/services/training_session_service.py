import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import uuid4

from api.schemas.training_sessions import ResultIn, ReviewIn, SessionIn
from repositories.microcycle_repo_ddb import MicrocycleRepo
from repositories.training_diagram_repo_ddb import (
    TrainingDiagramRepo,
    diagram_hash,
    diagram_id,
    diagram_row,
    load_diagram,
)
from repositories.training_session_repo_ddb import TrainingSessionRepo
from services.club_dates import event_start_to_local_date

DRAFT, SENT, APPROVED, REJECTED = "draft", "sent", "approved", "rejected"
EDITABLE_STATUSES = (DRAFT, REJECTED)
SENDABLE_STATUSES = (DRAFT, REJECTED)

# Workspace roles that work on sessions. Anyone else (players) reads approved sessions only, unless the club hides them.
STAFF_ROLES = frozenset({"admin", "coach", "team_owner"})
# Internal to the staff: always present on the wire (existing fields are never removed) but empty for players.
STAFF_FIELDS = ("reviewComment", "reviewedBy", "reviewedAt", "expectedRpe", "result")

# Wire name -> key in the account `settings` map, and its value while the club has not chosen.
SETTINGS = {
    "visibleToPlayers": "training_visible_to_players",
    "selfReviewEnabled": "training_self_review_enabled",
    "deadlineWeekday": "training_deadline_weekday",
    "deadlineTime": "training_deadline_time",
}
SETTINGS_DEFAULTS = {"visibleToPlayers": True, "selfReviewEnabled": False, "deadlineWeekday": 6, "deadlineTime": "20:00"}

# DynamoDB items are capped at 400KB; keep headroom for the other attributes. Diagrams do not count: own table.
MAX_EXERCISES_BYTES = 300_000
# All the diagrams of a session travel in one request and one response (Lambda allows 6 MB) and are written in one
# transaction (DynamoDB allows 4 MB, and they are stored compressed).
MAX_DIAGRAMS_BYTES = 3_500_000


class InvalidTransition(Exception):
    """The requested action is not allowed from the session's current status."""


class NotAllowed(Exception):
    """The caller may use the feature, but not on this session."""


def training_settings(account: dict[str, Any] | None) -> dict[str, Any]:
    stored = (account or {}).get("settings") or {}
    chosen = {name: stored.get(key) for name, key in SETTINGS.items()}
    if isinstance(chosen["deadlineWeekday"], Decimal):  # as DynamoDB returns numbers
        chosen["deadlineWeekday"] = int(chosen["deadlineWeekday"])
    return {name: value if type(value) is type(SETTINGS_DEFAULTS[name]) else SETTINGS_DEFAULTS[name]
            for name, value in chosen.items()}


def ensure_author(item: dict[str, Any], user_id: str) -> None:
    """Only the author changes a session. A session stored without an author stays open to the staff."""
    author = item.get("created_by")
    if author and author != user_id:
        raise NotAllowed("Only the author can change this session")


def ensure_editable(status: str) -> None:
    if status not in EDITABLE_STATUSES:
        raise InvalidTransition(f"A session in status '{status}' cannot be edited")


def ensure_sendable(status: str) -> None:
    if status not in SENDABLE_STATUSES:
        raise InvalidTransition(f"A session in status '{status}' cannot be sent")


def resolve_review(status: str, approved: bool, comment: str) -> tuple[str, str]:
    """Return (new_status, clean_comment) for a review, or raise."""
    if status != SENT:
        raise InvalidTransition(f"Only sent sessions can be reviewed (current status '{status}')")
    comment = (comment or "").strip()
    if not approved and not comment:
        raise ValueError("A comment is required to reject a session")
    return (APPROVED if approved else REJECTED), comment


def _to_dynamo(value: Any) -> Any:
    """Round-trip through JSON so floats become Decimal (boto3 rejects float)."""
    return json.loads(json.dumps(value), parse_float=Decimal)


def split_diagrams(exercises: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """`(exercises, {exercise_id: diagram})`: each exercise keeps only the hash of its diagram. Every exercise gets
    its own id (a missing or repeated one is replaced), because the diagram row is keyed by it."""
    out, diagrams, seen = [], {}, set()
    for exercise in exercises:
        rest = {k: v for k, v in exercise.items() if k != "diagram"}
        if not rest.get("id") or rest["id"] in seen:
            rest["id"] = uuid4().hex
        seen.add(rest["id"])
        if exercise.get("diagram") is not None:
            diagrams[rest["id"]] = exercise["diagram"]
            rest["diagram_hash"] = diagram_hash(exercise["diagram"])
        out.append(rest)
    if len(json.dumps(diagrams).encode("utf-8")) > MAX_DIAGRAMS_BYTES:
        raise ValueError("The diagrams are too large to store; remove steps or freehand drawings")
    return out, diagrams


def stored_hashes(item: dict[str, Any]) -> dict[str, str]:
    return {e["id"]: e["diagram_hash"] for e in item.get("exercises", []) if e.get("diagram_hash")}


def normalize_exercises(exercises: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = [{**e, "id": e.get("id") or uuid4().hex} for e in exercises]
    if len(json.dumps(out).encode("utf-8")) > MAX_EXERCISES_BYTES:
        raise ValueError("Exercises are too large to store; simplify the diagrams or remove exercises")
    return _to_dynamo(out)


def _int(value: Any) -> int | None:
    return None if value is None else int(value)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_session(body: SessionIn, workspace_id: str, account_id: str, user_id: str, *,
                  microcycle_id: str | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A new draft and its diagram rows, ready to store."""
    now, session_id = _now(), uuid4().hex
    exercises, diagrams = split_diagrams([e.model_dump() for e in body.exercises])
    optional = {"microcycle_id": microcycle_id, "event_id": body.event_id}
    item = {
        "id": session_id,
        "account_id": account_id,
        "workspace_id": workspace_id,
        "title": body.title.strip(),
        "date": body.date,
        "location": body.location,
        "team_group": body.team_group,
        "objective": body.objective,
        "status": DRAFT,
        "exercises": normalize_exercises(exercises),
        "review_comment": None,
        "reviewed_by": None,
        "reviewed_at": None,
        "created_by": user_id,
        "created_at": now,
        "updated_at": now,
        **{k: v for k, v in optional.items() if v},
        **({"expected_rpe": body.expected_rpe} if body.expected_rpe is not None else {}),
    }
    return item, [diagram_row(session_id, e, account_id, d) for e, d in diagrams.items()]


def ensure_not_in_week(item: dict[str, Any]) -> None:
    if item.get("microcycle_id"):
        raise InvalidTransition("The session belongs to a training week and is submitted and reviewed with it")


class TrainingSessionService:
    def __init__(self, repo: TrainingSessionRepo, diagrams: TrainingDiagramRepo, microcycles: MicrocycleRepo):
        self.repo = repo
        self.diagrams = diagrams
        self.microcycles = microcycles

    def list_sessions(self, workspace_id: str, account_id: str, *, summary: bool = False) -> list[dict[str, Any]]:
        """Every session of the workspace. `summary` leaves out the heavy part of each exercise. Diagrams stored in
        their own table are never loaded here (`hasDiagram` tells they exist): get_session brings them."""
        items = self.repo.list_by_workspace(workspace_id, account_id)
        items.sort(key=lambda i: i.get("created_at", ""), reverse=True)
        return [self._map(i, summary=summary) for i in items]

    def list_for_player(
        self, workspace_id: str, account_id: str, *, visible: bool, summary: bool = False
    ) -> list[dict[str, Any]]:
        if not visible:
            return []
        sessions = self.list_sessions(workspace_id, account_id, summary=summary)
        return [self._player_view(s) for s in sessions if s["status"] == APPROVED]

    def get_for_player(
        self, session_id: str, workspace_id: str, account_id: str, *, visible: bool
    ) -> dict[str, Any] | None:
        """None (404) for anything a player may not read, so its existence is not revealed either."""
        session = self.get_session(session_id, workspace_id, account_id) if visible else None
        return self._player_view(session) if session and session["status"] == APPROVED else None

    def get_session(self, session_id: str, workspace_id: str, account_id: str) -> dict[str, Any] | None:
        item = self._get_raw(session_id, workspace_id, account_id)
        if not item:
            return None
        return self._map(item, self.diagrams.get_for_session(item["id"], list(stored_hashes(item)), account_id))

    def create_session(self, workspace_id: str, body: SessionIn, user_id: str, account_id: str) -> dict[str, Any]:
        ops = []
        if body.microcycle_id:
            week = self.microcycles.get(body.microcycle_id, account_id)
            if not week or week.get("workspace_id") != workspace_id:
                raise ValueError("The training week does not exist in this category")
            if week["created_by"] != user_id:
                raise NotAllowed("Only the author can change this week")
        item, rows = build_session(body, workspace_id, account_id, user_id, microcycle_id=body.microcycle_id)
        if body.microcycle_id:
            ops.append(self.microcycles.link_op(body.microcycle_id, account_id, item["id"]))
        self.repo.put(item, rows, extra_ops=ops)
        return self._map(item, {row["exercise_id"]: load_diagram(row) for row in rows})

    def update_session(
        self, session_id: str, workspace_id: str, account_id: str, body: SessionIn, user_id: str
    ) -> dict[str, Any] | None:
        item = self._get_raw(session_id, workspace_id, account_id)
        if not item:
            return None
        ensure_author(item, user_id)
        ensure_editable(item["status"])
        before = stored_hashes(item)
        exercises, diagrams = split_diagrams([e.model_dump() for e in body.exercises])
        after = stored_hashes({"exercises": exercises})
        changed = [diagram_row(session_id, e, account_id, d) for e, d in diagrams.items() if after[e] != before.get(e)]
        # `expected_updated_at`: only the changed diagrams are written, so they must be compared with the last save.
        self.repo.update(
            session_id,
            account_id,
            {
                "title": body.title.strip(),
                "date": body.date,
                "location": body.location,
                "team_group": body.team_group,
                "objective": body.objective,
                "exercises": normalize_exercises(exercises),
                **({"expected_rpe": body.expected_rpe} if "expected_rpe" in body.model_fields_set else {}),
                "updated_at": _now(),
            },
            expected_statuses=list(EDITABLE_STATUSES),
            expected_updated_at=item.get("updated_at"),
            diagrams=changed,
        )
        self.repo.delete_diagrams(diagram_id(session_id, e) for e in before.keys() - after.keys())
        return self.get_session(session_id, workspace_id, account_id)

    def record_result(
        self, session_id: str, workspace_id: str, account_id: str, body: ResultIn, user_id: str, tz: str
    ) -> dict[str, Any] | None:
        """What was really trained, whatever the status of the plan: a club may train without an approval.
        `updated_at` stays as it is, because the plan did not change."""
        item = self._get_raw(session_id, workspace_id, account_id)
        if not item:
            return None
        ensure_author(item, user_id)
        now = _now()
        if event_start_to_local_date(item["date"], tz) > event_start_to_local_date(now, tz):
            raise ValueError("The session has not been trained yet")
        trained = body.outcome != "not_done"
        if trained and not body.minutes:
            raise ValueError("Say how many minutes were trained")
        self.repo.update(session_id, account_id, {"result": {
            "outcome": body.outcome, "minutes": body.minutes if trained else 0, "rpe": body.rpe if trained else None,
            "notes": body.notes.strip(), "recorded_by": user_id, "recorded_at": now,
        }})
        return self.get_session(session_id, workspace_id, account_id)

    def clear_result(self, session_id: str, workspace_id: str, account_id: str, user_id: str) -> dict[str, Any] | None:
        item = self._get_raw(session_id, workspace_id, account_id)
        if not item:
            return None
        ensure_author(item, user_id)
        self.repo.update(session_id, account_id, {"result": None})
        return self.get_session(session_id, workspace_id, account_id)

    def delete_session(self, session_id: str, workspace_id: str, account_id: str, user_id: str) -> bool:
        item = self._get_raw(session_id, workspace_id, account_id)
        if not item:
            return False
        ensure_author(item, user_id)
        if item["status"] not in EDITABLE_STATUSES:
            raise InvalidTransition(f"A session in status '{item['status']}' cannot be deleted")
        self.repo.delete(session_id, account_id, expected_statuses=list(EDITABLE_STATUSES),
                         diagram_ids=[diagram_id(session_id, e) for e in stored_hashes(item)],
                         extra_ops=[self.microcycles.unlink_op(item["microcycle_id"], account_id, session_id)]
                         if item.get("microcycle_id") else [])
        return True

    def reassign_author(
        self, session_id: str, workspace_id: str, account_id: str, new_author_id: str, actor_id: str
    ) -> dict[str, Any] | None:
        """Hand a session over (its coach left). Not while it is under review or approved: whoever sent it for
        review must stay its author, or a reviewer could hand over their own session and approve it."""
        item = self._get_raw(session_id, workspace_id, account_id)
        if not item:
            return None
        if item["status"] not in EDITABLE_STATUSES:
            raise InvalidTransition(f"A session in status '{item['status']}' cannot change its author")
        ensure_not_in_week(item)
        now = _now()
        self.repo.update(
            session_id,
            account_id,
            {"created_by": new_author_id, "reassigned_by": actor_id, "reassigned_at": now, "updated_at": now},
            expected_statuses=list(EDITABLE_STATUSES),
        )
        return self.get_session(session_id, workspace_id, account_id)

    def send_session(
        self, session_id: str, workspace_id: str, account_id: str, user_id: str
    ) -> dict[str, Any] | None:
        item = self._get_raw(session_id, workspace_id, account_id)
        if not item:
            return None
        ensure_author(item, user_id)
        ensure_not_in_week(item)
        ensure_sendable(item["status"])
        # A resubmission starts a fresh review cycle.
        self.repo.update(
            session_id,
            account_id,
            {
                "status": SENT,
                "review_comment": None,
                "reviewed_by": None,
                "reviewed_at": None,
                "updated_at": _now(),
            },
            expected_statuses=list(SENDABLE_STATUSES),
            expected_updated_at=item.get("updated_at"),
        )
        return self.get_session(session_id, workspace_id, account_id)

    def review_session(
        self, session_id: str, workspace_id: str, account_id: str, body: ReviewIn, reviewer_id: str,
        *, allow_self_review: bool = False,
    ) -> dict[str, Any] | None:
        item = self._get_raw(session_id, workspace_id, account_id)
        if not item:
            return None
        ensure_not_in_week(item)
        self_reviewed = item.get("created_by") == reviewer_id
        if self_reviewed and not allow_self_review:
            raise NotAllowed("You cannot review your own session")
        new_status, comment = resolve_review(item["status"], body.approved, body.comment)
        now = _now()
        self.repo.update(
            session_id,
            account_id,
            {
                "status": new_status,
                "review_comment": comment,
                "reviewed_by": reviewer_id,
                "reviewed_at": now,
                "self_reviewed": self_reviewed,
                "updated_at": now,
            },
            expected_statuses=[SENT],
        )
        return self.get_session(session_id, workspace_id, account_id)

    def _get_raw(self, session_id: str, workspace_id: str, account_id: str) -> dict[str, Any] | None:
        item = self.repo.get(session_id, account_id)
        if not item or item.get("workspace_id") != workspace_id:
            return None
        return item

    @staticmethod
    def _player_view(session: dict[str, Any]) -> dict[str, Any]:
        exercises = [{**e, "content": None, "moment": None} for e in session["exercises"]]
        return {**session, **dict.fromkeys(STAFF_FIELDS), "selfReviewed": False, "exercises": exercises}

    @staticmethod
    def _result(stored: dict[str, Any] | None) -> dict[str, Any] | None:
        if not stored:
            return None
        return {"outcome": stored["outcome"], "minutes": int(stored["minutes"]), "rpe": _int(stored.get("rpe")),
                "notes": stored.get("notes", ""), "recordedBy": stored["recorded_by"],
                "recordedAt": stored["recorded_at"]}

    @staticmethod
    def _map(item: dict[str, Any], diagrams: dict[str, Any] | None = None, *, summary: bool = False) -> dict[str, Any]:
        """`diagrams`: the ones of the diagram table. Sessions saved before it keep theirs inside the exercise."""
        diagrams = diagrams or {}
        return {
            "id": item["id"],
            "workspaceId": item.get("workspace_id"),
            "title": item.get("title"),
            "date": item.get("date"),
            "location": item.get("location", ""),
            "teamGroup": item.get("team_group", ""),
            "objective": item.get("objective", ""),
            "status": item.get("status"),
            "exercises": [
                {
                    "id": e.get("id"),
                    "name": e.get("name"),
                    "durationMinutes": e.get("duration_minutes", 0),
                    "content": e.get("content"),
                    "moment": e.get("moment"),
                    "hasDiagram": bool(e.get("diagram_hash") or e.get("diagram")),
                    **({} if summary else {
                        "instructions": e.get("instructions", ""),
                        "diagram": diagrams.get(e.get("id"), e.get("diagram")),
                    }),
                }
                for e in item.get("exercises", [])
            ],
            "microcycleId": item.get("microcycle_id"),
            "eventId": item.get("event_id"),
            "expectedRpe": _int(item.get("expected_rpe")),
            "result": TrainingSessionService._result(item.get("result")),
            "reviewComment": item.get("review_comment"),
            "reviewedBy": item.get("reviewed_by"),
            "reviewedAt": item.get("reviewed_at"),
            "selfReviewed": item.get("self_reviewed", False),
            "createdBy": item.get("created_by"),
            "createdAt": item.get("created_at"),
            "updatedAt": item.get("updated_at"),
        }

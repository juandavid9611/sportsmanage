"""Season plans of a category: dates, game model, objectives, periods and mesocycles, and their review.

The season and each mesocycle are submitted and reviewed on their own. Each of these "parts" carries the same status
fields: the season on the row itself, a mesocycle on its entry of `mesocycles`. While the season is submitted or
approved its dates and texts are locked; what is worked in a mesocycle follows the status of that mesocycle.
"""
import hashlib
from typing import Any

from api.schemas.season_plans import (
    EvaluationIn,
    MesocycleDetailsIn,
    PartIn,
    PartReviewIn,
    SeasonCommentIn,
    SeasonFields,
    SeasonUpdateIn,
)
from core.events import _plain
from core.season import MAX_MESOCYCLE_DAYS, MIN_MESOCYCLE_DAYS, check_blocks, check_season
from repositories.season_plan_repo_ddb import SeasonPlanRepo
from repositories.training_session_repo_ddb import StatusConflict
from services.microcycle_service import MicrocycleService
from services.plan_history import PlanHistory, now_iso, reviewed_categories
from services.training_session_service import (
    APPROVED,
    DRAFT,
    EDITABLE_STATUSES,
    REJECTED,
    SENT,
    InvalidTransition,
    NotAllowed,
)

STRUCTURE = ("name", "type", "start_date", "end_date")
DETAILS = ("objective", "objective_ids", "principles", "content", "loads")


class SeasonPlanService:
    def __init__(self, repo: SeasonPlanRepo, weeks: MicrocycleService, history: PlanHistory, memberships, workspaces,
                 notices):
        self.repo = repo
        self.weeks = weeks
        self.log = history
        self.memberships = memberships
        self.workspaces = workspaces
        self.notices = notices

    # ── reads ──

    def list_plans(self, workspace_id: str, account_id: str) -> list[dict[str, Any]]:
        return [self._map(i) for i in self.repo.list_by_workspace(workspace_id, account_id)]

    def get(self, plan_id: str, workspace_id: str, account_id: str) -> dict[str, Any] | None:
        item = self.repo.get_in(plan_id, workspace_id, account_id)
        return self._map(item) if item else None

    def matches(self, workspace_id: str, account_id: str, tz: str, since: str, until: str) -> list[dict[str, Any]]:
        """The matches of the category between two dates, to divide the season around them."""
        first, last = check_season(since, until)
        return self.weeks.matches(workspace_id, account_id, tz, first, last)

    def inbox(self, account_id: str, user_id: str) -> list[dict[str, Any]]:
        """The seasons and mesocycles waiting for review, oldest first, in every category the user reviews."""
        out = []
        for workspace_id, name in reviewed_categories(self.memberships, self.workspaces, user_id, account_id).items():
            for item in self.repo.list_by_workspace(workspace_id, account_id):
                for part in (item, *item["mesocycles"]):
                    if part["status"] == SENT:
                        out.append({"planId": item["id"], "planName": item["name"], "coachId": item["created_by"],
                                    "mesocycleId": None if part is item else part["id"],
                                    "mesocycleName": "" if part is item else part["name"],
                                    "submittedAt": part["submitted_at"], "workspaceId": workspace_id,
                                    "workspaceName": name})
        people = self.log.names({row["coachId"] for row in out})
        return sorted(({**row, "coachName": people.get(row["coachId"], "")} for row in out),
                      key=lambda row: row["submittedAt"])

    # ── writing the plan ──

    def create(self, workspace_id: str, account_id: str, body: SeasonFields, user_id: str) -> dict[str, Any]:
        now = now_iso()
        # Same author, category and first day -> same id, so a double click cannot store the season twice.
        plan_id = "season-" + hashlib.sha256(f"{workspace_id}|{user_id}|{body.start_date}".encode()).hexdigest()[:32]
        item = {"id": plan_id, "account_id": account_id, "workspace_id": workspace_id, **self._fields(body, []),
                "status": DRAFT, "version": 1, "created_by": user_id, "created_at": now, "updated_at": now}
        self.repo.create(item)
        return self._map(item)

    def update(self, plan_id: str, workspace_id: str, account_id: str, body: SeasonUpdateIn,
               user_id: str) -> dict[str, Any] | None:
        item = self._mine(plan_id, workspace_id, account_id, user_id, body.updated_at)
        if not item:
            return None
        self._ensure_editable(item)
        return self._save(item, self._fields(body, item["mesocycles"]))

    def update_mesocycle(self, plan_id: str, mesocycle_id: str, workspace_id: str, account_id: str,
                         body: MesocycleDetailsIn, user_id: str) -> dict[str, Any] | None:
        item = self._mine(plan_id, workspace_id, account_id, user_id, body.updated_at)
        if not item:
            return None
        self._ensure_editable(self._part(item, mesocycle_id))
        details = body.model_dump(include=set(DETAILS))
        known = {o["id"] for o in item["objectives"]}
        details["objective_ids"] = [i for i in dict.fromkeys(details["objective_ids"]) if i in known]
        return self._save(item, self._change(item, mesocycle_id, details))

    def evaluate(self, plan_id: str, mesocycle_id: str, workspace_id: str, account_id: str, body: EvaluationIn,
                 user_id: str) -> dict[str, Any] | None:
        """How the mesocycle went: written at the end, so it needs no new review."""
        item = self._mine(plan_id, workspace_id, account_id, user_id, body.updated_at)
        if not item:
            return None
        self._part(item, mesocycle_id)
        return self._save(item, self._change(item, mesocycle_id, {"evaluation": body.evaluation}))

    def delete(self, plan_id: str, workspace_id: str, account_id: str, user_id: str) -> bool:
        """The weeks and sessions of those dates are kept. What was submitted once has a history and stays."""
        item = self._mine(plan_id, workspace_id, account_id, user_id)
        if not item:
            return False
        if any(part.get("submitted_at") for part in (item, *item["mesocycles"])):
            raise InvalidTransition("A season that was already submitted cannot be deleted")
        self.repo.delete(item)
        return True

    # ── submit, review, new version ──

    def submit(self, plan_id: str, workspace_id: str, account_id: str, body: PartIn,
               user_id: str) -> dict[str, Any] | None:
        item = self._mine(plan_id, workspace_id, account_id, user_id)
        if not item:
            return None
        part = self._part(item, body.mesocycle_id)
        if part["status"] == SENT:  # a double click: it is already submitted
            return self._map(item)
        self._ensure_editable(part)
        self._ensure_fresh(item, body.updated_at)
        if body.mesocycle_id:
            if not part["objective"].strip():
                raise ValueError("The mesocycle has no objective")
        elif not item["mesocycles"]:
            raise ValueError("The season has no mesocycles")
        elif not any(o["text"].strip() for o in item["objectives"]):
            raise ValueError("The season has no objectives")
        now = now_iso()
        saved = self._save(item, self._change(item, body.mesocycle_id, {"status": SENT, "submitted_at": now}),
                           self._row(item, body.mesocycle_id, "submitted", user_id, now), now=now)
        self.notices.season_submitted(item, body.mesocycle_id and part, self.log.names({user_id}).get(user_id, ""))
        return saved

    def review(self, plan_id: str, workspace_id: str, account_id: str, body: PartReviewIn, user_id: str, *,
               allow_self_review: bool) -> dict[str, Any] | None:
        item = self.repo.get_in(plan_id, workspace_id, account_id)
        if not item:
            return None
        part = self._part(item, body.mesocycle_id)
        own = item["created_by"] == user_id
        if own and not allow_self_review:
            raise NotAllowed("You cannot review your own plan")
        if part["status"] != SENT:
            raise InvalidTransition(f"Only submitted plans can be reviewed (current status '{part['status']}')")
        self._ensure_fresh(item, body.updated_at)
        comment = body.comment.strip()
        if not body.approved and not comment:
            raise ValueError("Say what has to change")
        now = now_iso()
        saved = self._save(
            item, self._change(item, body.mesocycle_id, {
                "status": APPROVED if body.approved else REJECTED, "review_comment": comment, "reviewed_by": user_id,
                "reviewed_at": now, "self_reviewed": own}),
            self._row(item, body.mesocycle_id, "approved" if body.approved else "changes_requested", user_id, now,
                      text=comment, self_reviewed=own), now=now)
        self.notices.season_reviewed(item, body.mesocycle_id and part, approved=body.approved, reviewer_id=user_id)
        return saved

    def new_version(self, plan_id: str, workspace_id: str, account_id: str, body: PartIn,
                    user_id: str) -> dict[str, Any] | None:
        """Open an approved part again; what was approved stays in the history."""
        item = self._mine(plan_id, workspace_id, account_id, user_id, body.updated_at)
        if not item:
            return None
        part = self._part(item, body.mesocycle_id)
        if part["status"] != APPROVED:
            raise InvalidTransition("Only an approved plan can have a new version")
        kept = (*STRUCTURE, *DETAILS) if body.mesocycle_id else tuple(SeasonFields.model_fields)
        now = now_iso()
        return self._save(
            item, self._change(item, body.mesocycle_id, {"status": DRAFT, "version": int(part["version"]) + 1}),
            self._row(item, body.mesocycle_id, "new_version", user_id, now, snapshot={k: part.get(k) for k in kept}),
            now=now)

    # ── history and comments ──

    def history(self, plan_id: str, workspace_id: str, account_id: str) -> list[dict[str, Any]] | None:
        return self.log.list_rows(plan_id, account_id) if self.repo.get_in(plan_id, workspace_id, account_id) else None

    def comment(self, plan_id: str, workspace_id: str, account_id: str, body: SeasonCommentIn,
                user_id: str) -> dict[str, Any] | None:
        item = self.repo.get_in(plan_id, workspace_id, account_id)
        if not item:
            return None
        if body.reply_to:
            self.log.check_reply(body.reply_to, plan_id, account_id)
        part = self._part(item, body.mesocycle_id)
        return self.log.comment({**item, "version": part["version"]}, body.text, user_id, reply_to=body.reply_to,
                                mesocycle_id=body.mesocycle_id)

    def resolve(self, plan_id: str, comment_id: str, workspace_id: str, account_id: str, resolved: bool,
                user_id: str) -> dict[str, Any] | None:
        if not self.repo.get_in(plan_id, workspace_id, account_id):
            return None
        return self.log.resolve(plan_id, comment_id, account_id, resolved, user_id)

    # ── helpers ──

    def _mine(self, plan_id: str, workspace_id: str, account_id: str, user_id: str,
              updated_at: str | None = None) -> dict[str, Any] | None:
        item = self.repo.get_in(plan_id, workspace_id, account_id)
        if item and item["created_by"] != user_id:
            raise NotAllowed("Only the author can change this season")
        if item and updated_at:
            self._ensure_fresh(item, updated_at)
        return item

    @staticmethod
    def _ensure_fresh(item: dict[str, Any], updated_at: str) -> None:
        if item["updated_at"] != updated_at:
            raise StatusConflict("The season changed after you opened it, reload and retry")

    @staticmethod
    def _ensure_editable(part: dict[str, Any]) -> None:
        if part["status"] not in EDITABLE_STATUSES:
            raise InvalidTransition(f"A plan in status '{part['status']}' cannot be changed")

    @staticmethod
    def _part(item: dict[str, Any], mesocycle_id: str | None) -> dict[str, Any]:
        """The season itself, or one of its mesocycles."""
        part = next((m for m in item["mesocycles"] if m["id"] == mesocycle_id), None) if mesocycle_id else item
        if part is None:
            raise ValueError("The mesocycle does not exist")
        return part

    @staticmethod
    def _change(item: dict[str, Any], mesocycle_id: str | None, changes: dict[str, Any]) -> dict[str, Any]:
        """The attributes to set on the row to change one part."""
        if not mesocycle_id:
            return changes
        return {"mesocycles": [{**m, **changes} if m["id"] == mesocycle_id else m for m in item["mesocycles"]]}

    def _save(self, item: dict[str, Any], updates: dict[str, Any], *with_it: dict[str, Any],
              now: str | None = None) -> dict[str, Any]:
        updates = {**updates, "updated_at": now or now_iso()}
        self.repo.update(item, updates, *with_it)
        return self._map({**item, **updates})

    def _row(self, item: dict[str, Any], mesocycle_id: str | None, kind: str, user_id: str, now: str,
             **extra: Any) -> dict[str, Any]:
        version = self._part(item, mesocycle_id)["version"]
        target = {"mesocycle_id": mesocycle_id} if mesocycle_id else {}
        return self.log.reviews.put_op(
            self.log.row({**item, "version": version}, kind, user_id, now, **target, **extra))

    def _fields(self, body: SeasonFields, stored: list[dict[str, Any]]) -> dict[str, Any]:
        """The checked fields of the season. Its mesocycles keep what `stored` has for them."""
        fields = body.model_dump(include=set(SeasonFields.model_fields))
        season = check_season(body.start_date, body.end_date)
        fields["periods"] = check_blocks(fields["periods"], season, "period")
        blocks = check_blocks(fields["mesocycles"], season, "mesocycle", (MIN_MESOCYCLE_DAYS, MAX_MESOCYCLE_DAYS))
        before, after = {m["id"]: m for m in stored}, {m["id"]: m for m in blocks}
        for m in stored:
            same = m["id"] in after and all(after[m["id"]][k] == m[k] for k in STRUCTURE)
            if not same and m["status"] not in EDITABLE_STATUSES:
                raise InvalidTransition(f"The mesocycle '{m['name']}' is submitted or approved and cannot be moved")
        empty = {"objective": "", "objective_ids": [], "principles": "", "content": {}, "loads": [], "evaluation": "",
                 "status": DRAFT, "version": 1}
        fields["mesocycles"] = [{**empty, **before.get(m["id"], {}), **m} for m in blocks]
        fields["evaluation_dates"] = sorted(set(fields["evaluation_dates"]))
        fields["name"] = fields["name"].strip()
        return fields

    @classmethod
    def _map(cls, item: dict[str, Any]) -> dict[str, Any]:
        item = _plain(item)
        principles, content = item["principles"], ("tactical", "technical", "physical", "psychological", "set_pieces")
        return {
            "id": item["id"], "workspaceId": item["workspace_id"], "name": item["name"],
            "startDate": item["start_date"], "endDate": item["end_date"], "stage": item.get("stage"),
            "trainingDays": item["training_days"], "system": item["system"],
            "alternateSystem": item["alternate_system"],
            "principles": {"attack": principles["attack"], "toDefense": principles["to_defense"],
                           "defense": principles["defense"], "toAttack": principles["to_attack"],
                           "setPieceFor": principles["set_piece_for"],
                           "setPieceAgainst": principles["set_piece_against"]},
            "objectives": item["objectives"], "diagnosis": item["diagnosis"],
            "evaluationDates": item["evaluation_dates"],
            "periods": [{"id": p["id"], "type": p["type"], "startDate": p["start_date"], "endDate": p["end_date"]}
                        for p in item["periods"]],
            "mesocycles": [{
                "id": m["id"], "name": m["name"], "type": m["type"], "startDate": m["start_date"],
                "endDate": m["end_date"], "objective": m["objective"], "objectiveIds": m["objective_ids"],
                "principles": m["principles"], "loads": m["loads"], "evaluation": m["evaluation"],
                "content": {"setPieces" if k == "set_pieces" else k: m["content"].get(k, 0) for k in content},
                **cls._status(m),
            } for m in item["mesocycles"]],
            **cls._status(item),
            "createdBy": item["created_by"], "createdAt": item["created_at"], "updatedAt": item["updated_at"],
        }

    @staticmethod
    def _status(part: dict[str, Any]) -> dict[str, Any]:
        return {"status": part["status"], "version": part["version"], "submittedAt": part.get("submitted_at"),
                "reviewComment": part.get("review_comment"), "reviewedBy": part.get("reviewed_by"),
                "reviewedAt": part.get("reviewed_at"), "selfReviewed": part.get("self_reviewed", False)}

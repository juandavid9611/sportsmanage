"""The task library of a club. A task belongs to who wrote it and is shared with the whole club by a reviewer:

private  -> only its author sees it
proposed -> its author offered it; the reviewers see it too
club     -> every coach of the club sees it, and only a reviewer changes it

Using a task copies it into the session (the web does it), so changing the library never changes a session.
"""
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from api.schemas.training_tasks import TaskIn
from repositories.training_diagram_repo_ddb import diagram_row
from repositories.training_task_repo_ddb import DIAGRAM_OWNER, TrainingTaskRepo
from services.training_session_service import NotAllowed

PRIVATE, PROPOSED, CLUB = "private", "proposed", "club"
MAX_FAVORITES = 500


def can_see(task: dict[str, Any], user_id: str, reviewer: bool) -> bool:
    return task["created_by"] == user_id or task["share"] == CLUB or (reviewer and task["share"] == PROPOSED)


def can_change(task: dict[str, Any], user_id: str, reviewer: bool) -> bool:
    return reviewer if task["share"] == CLUB else task["created_by"] == user_id


def ensure_share(task: dict[str, Any], share: str, user_id: str, reviewer: bool) -> None:
    """The author offers a task or takes the offer back; only a reviewer publishes it or stops publishing it."""
    if CLUB in (share, task["share"]):
        allowed = reviewer
    else:
        allowed = task["created_by"] == user_id or (reviewer and share == PRIVATE)
    if not allowed:
        raise NotAllowed("You cannot share this task that way")


class TrainingTaskService:
    def __init__(self, repo: TrainingTaskRepo):
        self.repo = repo

    def library(self, account_id: str, user_id: str, reviewer: bool) -> dict[str, Any]:
        tasks = [t for t in self.repo.list_by_account(account_id) if can_see(t, user_id, reviewer)]
        tasks.sort(key=lambda t: t["updated_at"], reverse=True)
        return {"tasks": [self._map(t) for t in tasks], "favorites": sorted(self.repo.favorites(account_id, user_id))}

    def get(self, task_id: str, account_id: str, user_id: str, reviewer: bool) -> dict[str, Any] | None:
        task = self._visible(task_id, account_id, user_id, reviewer)
        if not task:
            return None
        diagram = self.repo.get_diagram(task_id, account_id) if task.get("has_diagram") else None
        return {**self._map(task), "diagram": diagram}

    def create(self, body: TaskIn, account_id: str, user_id: str) -> dict[str, Any]:
        now = _now()
        task = {"id": uuid4().hex, "account_id": account_id, "created_by": user_id, "created_at": now, "share": PRIVATE}
        return self._save(task, body, now)

    def update(self, task_id: str, body: TaskIn, account_id: str, user_id: str,
               reviewer: bool) -> dict[str, Any] | None:
        task = self._changeable(task_id, account_id, user_id, reviewer)
        return self._save(task, body, _now(), read_at=task["updated_at"]) if task else None

    def delete(self, task_id: str, account_id: str, user_id: str, reviewer: bool) -> bool | None:
        task = self._changeable(task_id, account_id, user_id, reviewer)
        if not task:
            return None
        self.repo.delete(task)
        return True

    def share(self, task_id: str, share: str, account_id: str, user_id: str, reviewer: bool) -> dict[str, Any] | None:
        task = self._visible(task_id, account_id, user_id, reviewer)
        if not task:
            return None
        ensure_share(task, share, user_id, reviewer)
        self.repo.set_share(task, share, user_id, _now())
        return self.get(task_id, account_id, user_id, reviewer) or {"id": task_id, "share": share}

    def set_favorite(self, task_id: str, favorite: bool, account_id: str, user_id: str) -> dict[str, Any]:
        """Any id: the SportsManage templates live in the web."""
        if favorite and len(self.repo.favorites(account_id, user_id)) >= MAX_FAVORITES:
            raise ValueError("Too many favourites")
        self.repo.set_favorite(account_id, user_id, task_id, favorite)
        return {"id": task_id, "favorite": favorite}

    def _visible(self, task_id: str, account_id: str, user_id: str, reviewer: bool) -> dict[str, Any] | None:
        task = self.repo.get(task_id, account_id)
        return task if task and can_see(task, user_id, reviewer) else None

    def _changeable(self, task_id: str, account_id: str, user_id: str, reviewer: bool) -> dict[str, Any] | None:
        task = self._visible(task_id, account_id, user_id, reviewer)
        if task and not can_change(task, user_id, reviewer):
            raise NotAllowed("You cannot change this task; copy it to your own")
        return task

    def _save(self, task: dict[str, Any], body: TaskIn, now: str, *, read_at: str | None = None) -> dict[str, Any]:
        fields = body.model_dump(exclude={"diagram"})
        has_diagram = body.diagram is not None
        item = {**task, **fields, "name": body.name.strip(), "has_diagram": has_diagram, "updated_at": now}
        row = diagram_row(DIAGRAM_OWNER, task["id"], task["account_id"], body.diagram) if has_diagram else None
        self.repo.put(item, row, read_at=read_at)
        return {**self._map(item), "diagram": body.diagram}

    @staticmethod
    def _map(task: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": task["id"],
            "name": task["name"],
            "principle": task.get("principle", ""),
            "moment": task.get("moment"),
            "kind": task.get("kind"),
            "physical": task.get("physical"),
            "ageGroups": task.get("age_groups", []),
            "minPlayers": task.get("min_players"),
            "maxPlayers": task.get("max_players"),
            "length": task.get("length"),
            "width": task.get("width"),
            "durationMinutes": task.get("duration_minutes", 0),
            "instructions": task.get("instructions", ""),
            "variants": task.get("variants", ""),
            "hasDiagram": task.get("has_diagram", False),
            "share": task["share"],
            "createdBy": task["created_by"],
            "createdAt": task["created_at"],
            "updatedAt": task["updated_at"],
        }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

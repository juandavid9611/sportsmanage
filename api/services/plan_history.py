"""History and comments of a plan (a training week or a season), kept in PlanReview. `week_id` holds the plan id."""
from datetime import datetime, timezone
from typing import Any

from repositories.plan_review_repo_ddb import PlanReviewRepo
from repositories.user_repo_ddb import stored_name

REVIEWER_ROLES = ("admin", "team_owner")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def reviewed_categories(memberships, workspaces, user_id: str, account_id: str) -> dict[str, str]:
    """The categories where the user reviews, by id, with their names."""
    names = {w["id"]: w.get("name", "") for w in workspaces.list_all(account_id)}
    reviewed = {m.get("workspace_id") for m in memberships.get_user_account_memberships(user_id, account_id)
                if m.get("role") in REVIEWER_ROLES and (m.get("status") or "active") == "active"}
    return {i: names[i] for i in sorted(names) if i in reviewed}


def active_coaches(memberships, workspace_id: str, account_id: str) -> set[str]:
    return {m["user_id"] for m in memberships.list_workspace_memberships(workspace_id)
            if m.get("account_id") == account_id and m.get("role") == "coach"
            and (m.get("status") or "active") == "active"}


class PlanHistory:
    def __init__(self, reviews: PlanReviewRepo, users):
        self.reviews = reviews
        self.users = users

    def names(self, user_ids: set[str]) -> dict[str, str]:
        return {u["id"]: stored_name(u) for u in self.users.batch_get(sorted(user_ids))} if user_ids else {}

    def row(self, plan: dict[str, Any], kind: str, user_id: str, now: str, **extra: Any) -> dict[str, Any]:
        return {"id": self.reviews.new_id(plan["id"], now), "account_id": plan["account_id"],
                "workspace_id": plan["workspace_id"], "week_id": plan["id"], "version": int(plan.get("version", 1)),
                "kind": kind, "author_id": user_id, "created_at": now, **extra}

    def list_rows(self, plan_id: str, account_id: str) -> list[dict[str, Any]]:
        rows = self.reviews.list_for_week(plan_id, account_id)
        names = self.names({r["author_id"] for r in rows})
        return [self.view(r, names) for r in rows]

    def check_reply(self, reply_to: str, plan_id: str, account_id: str) -> None:
        parent = self.reviews.get(reply_to, account_id)
        if not parent or parent["week_id"] != plan_id or parent["kind"] != "comment" or parent.get("reply_to"):
            raise ValueError("The comment to answer does not exist")

    def comment(self, plan: dict[str, Any], text: str, user_id: str, **target: str | None) -> dict[str, Any]:
        row = self.row(plan, "comment", user_id, now_iso(), text=text.strip(), resolved=False,
                       **{k: v for k, v in target.items() if v})
        self.reviews.put(row)
        return self.view(row, self.names({user_id}))

    def resolve(self, plan_id: str, comment_id: str, account_id: str, resolved: bool,
                user_id: str) -> dict[str, Any] | None:
        row = self.reviews.get(comment_id, account_id)
        if not row or row["week_id"] != plan_id or row["kind"] != "comment":
            return None
        self.reviews.set_resolved(comment_id, resolved, user_id, now_iso())
        return self.view({**row, "resolved": resolved}, self.names({row["author_id"]}))

    @staticmethod
    def view(row: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
        return {
            "id": row["id"], "kind": row["kind"], "version": int(row["version"]), "authorId": row["author_id"],
            "authorName": names.get(row["author_id"], ""), "createdAt": row["created_at"], "text": row.get("text", ""),
            "sessions": row.get("sessions", []), "late": row.get("late", False),
            "selfReviewed": row.get("self_reviewed", False), "replyTo": row.get("reply_to"),
            "sessionId": row.get("session_id"), "exerciseId": row.get("exercise_id"), "day": row.get("day"),
            "mesocycleId": row.get("mesocycle_id"),
            "resolved": row.get("resolved", False), "snapshot": row.get("snapshot"),
        }

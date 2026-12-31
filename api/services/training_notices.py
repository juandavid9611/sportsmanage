"""In-app notices of the training week and the season. A notice that fails is logged and never breaks what caused it."""
import logging
from datetime import date
from typing import Any, Iterable

logger = logging.getLogger(__name__)

MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre")
REVIEWER_ROLES = ("admin", "team_owner")


def week_label(start: str, end: str) -> str:
    """ "4 al 10 de enero", "28 de diciembre al 3 de enero"."""
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    month = "" if first.month == last.month else f" de {MONTHS[first.month - 1]}"
    return f"{first.day}{month} al {last.day} de {MONTHS[last.month - 1]}"


def is_active(membership: dict[str, Any], account_id: str) -> bool:
    return membership.get("account_id") == account_id and (membership.get("status") or "active") == "active"


class TrainingNotices:
    def __init__(self, notifications, users, memberships):
        self.notifications = notifications
        self.users = users
        self.memberships = memberships

    def submitted(self, week: dict[str, Any], coach_name: str) -> None:
        """To the admins of the category, except the coach who submitted it."""
        def send():
            self._send(self.reviewers(week["workspace_id"], week["account_id"]) - {week["created_by"]},
                       "Semana por revisar",
                       f"{coach_name or 'Un entrenador'} entregó la semana del {self._label(week)}.",
                       "training_week_submitted", self.week_path(week))
        self._safely(send)

    def reviewed(self, week: dict[str, Any], *, approved: bool, changes: int, reviewer_id: str) -> None:
        """To the coach, unless they reviewed it themselves."""
        if reviewer_id == week["created_by"]:
            return
        title, text, category = ("Semana aprobada", f"Aprobaron tu semana del {self._label(week)}.",
                                 "training_week_approved")
        if not approved:
            detail = {0: "Revisa el comentario.", 1: "Hay 1 sesión por corregir."}.get(
                changes, f"Hay {changes} sesiones por corregir.")
            title, category = "Tu semana tiene ajustes", "training_week_changes"
            text = f"Te pidieron ajustes en la semana del {self._label(week)}. {detail}"
        self._safely(lambda: self._send({week["created_by"]}, title, text, category, self.week_path(week)))

    def season_submitted(self, plan: dict[str, Any], mesocycle: dict[str, Any] | None, coach_name: str) -> None:
        """The whole season, or one of its mesocycles."""
        what = self._part_label(plan, mesocycle)
        self._safely(lambda: self._send(
            self.reviewers(plan["workspace_id"], plan["account_id"]) - {plan["created_by"]},
            "Mesociclo por revisar" if mesocycle else "Temporada por revisar",
            f"{coach_name or 'Un entrenador'} entregó {what}.", "training_season_submitted",
            self.season_path(plan, mesocycle)))

    def season_reviewed(self, plan: dict[str, Any], mesocycle: dict[str, Any] | None, *, approved: bool,
                        reviewer_id: str) -> None:
        if reviewer_id == plan["created_by"]:
            return
        what, kind = self._part_label(plan, mesocycle), "Mesociclo" if mesocycle else "Temporada"
        title, text, category = (f"{kind} {'aprobado' if mesocycle else 'aprobada'}", f"Aprobaron {what}.",
                                 "training_season_approved")
        if not approved:
            title, category = f"{kind} con ajustes", "training_season_changes"
            text = f"Te pidieron ajustes en {what}. Revisa el comentario."
        self._safely(lambda: self._send({plan["created_by"]}, title, text, category,
                                        self.season_path(plan, mesocycle)))

    def reminder(self, coach_id: str, monday: str, sunday: str, due: str) -> None:
        self._send({coach_id}, "Entrega tu semana", f"La semana del {week_label(monday, sunday)} se entrega {due}",
                   "training_week_reminder", f"dashboard/training-sessions/week?date={monday}")

    def overdue(self, coach_id: str, monday: str, sunday: str) -> None:
        self._send({coach_id}, "Se venció la entrega",
                   f"Aún no entregas la semana del {week_label(monday, sunday)}. Todavía puedes hacerlo.",
                   "training_week_overdue", f"dashboard/training-sessions/week?date={monday}")

    def overdue_summary(self, workspace_id: str, account_id: str, workspace_name: str, count: int, monday: str,
                        sunday: str) -> None:
        who = "1 entrenador no ha entregado" if count == 1 else f"{count} entrenadores no han entregado"
        self._send(self.reviewers(workspace_id, account_id), f"Entregas pendientes · {workspace_name}",
                   f"{who} la semana del {week_label(monday, sunday)}.", "training_week_overdue_summary",
                   f"dashboard/training-sessions/inbox?date={monday}")

    # ── helpers ──

    def reviewers(self, workspace_id: str, account_id: str) -> set[str]:
        return {m["user_id"] for m in self.memberships.list_workspace_memberships(workspace_id)
                if is_active(m, account_id) and m.get("role") in REVIEWER_ROLES}

    @staticmethod
    def week_path(week: dict[str, Any]) -> str:
        return f"dashboard/training-sessions/week?date={week['start_date']}&id={week['id']}"

    @staticmethod
    def season_path(plan: dict[str, Any], mesocycle: dict[str, Any] | None) -> str:
        path = f"dashboard/training-sessions/season/{plan['id']}"
        return f"{path}/mesocycles/{mesocycle['id']}" if mesocycle else path

    @staticmethod
    def _part_label(plan: dict[str, Any], mesocycle: dict[str, Any] | None) -> str:
        season = f"la temporada \"{plan['name']}\""
        if not mesocycle:
            return season
        name = f"\"{mesocycle['name']}\"" if mesocycle["name"] else "del " + week_label(
            mesocycle["start_date"], mesocycle["end_date"])
        return f"el mesociclo {name} de {season}"

    @staticmethod
    def _label(week: dict[str, Any]) -> str:
        return week_label(week["start_date"], week["end_date"])

    def _send(self, user_ids: Iterable[str], title: str, content: str, category: str, path: str) -> None:
        ids = sorted(user_ids)
        emails = [u["email"] for u in self.users.batch_get(ids) if u.get("email")] if ids else []
        if emails:
            self.notifications.training_week(user_emails=emails, title=title, content=content, category=category,
                                             action_url_path=path)

    @staticmethod
    def _safely(send) -> None:
        try:
            send()
        except Exception:  # noqa: BLE001 - the week is already saved
            logger.exception("training week notice failed")

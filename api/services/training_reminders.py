"""Hourly job: remind coaches to submit next week's plan, and tell them and the admins when it is overdue.

Only coaches who already plan here (a week of theirs in the last four weeks, or next week's draft) get a notice. Each
one is sent once: a marker row is stored before sending, so a repeated or overlapping run stays silent.

`handler` is the Lambda entry point. It lives in `services/` because the deployed zip only carries the package folders
(see the NOTE in .github/workflows/api-deploy.yml).
"""
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from core.microcycle import submission_deadline
from core.product import CLUB, account_product
from services.microcycle_service import account_timezone
from services.training_notices import is_active
from services.training_session_service import training_settings

logger = logging.getLogger(__name__)

NOTICE_WINDOW = timedelta(hours=24)  # before the deadline for the reminder, after it for the overdue notice
ACTIVE_WEEKS = 4
STAFF = ("coach", "admin", "team_owner")


class TrainingReminders:
    def __init__(self, accounts, workspaces, memberships, weeks, reviews, notices):
        self.accounts = accounts
        self.workspaces = workspaces
        self.memberships = memberships
        self.weeks = weeks
        self.reviews = reviews
        self.notices = notices

    def run(self, now: datetime | None = None) -> dict[str, int]:
        now = now or datetime.now(timezone.utc)
        totals = {"reminders": 0, "overdue": 0, "failed": 0}
        for account in self.accounts.list_all():
            if account_product(account) != CLUB:
                continue
            try:
                self._account(account, now, totals)
            except Exception:  # noqa: BLE001 - one club must not stop the others
                totals["failed"] += 1
                logger.exception("training reminders failed for one account")
        return totals

    def _account(self, account: dict[str, Any], now: datetime, totals: dict[str, int]) -> None:
        settings, tz = training_settings(account), account_timezone(account)
        today = now.astimezone(ZoneInfo(tz)).date()
        this_monday = today - timedelta(days=today.weekday())
        for monday in (this_monday, this_monday + timedelta(days=7)):
            deadline = submission_deadline(monday, settings["deadlineWeekday"], settings["deadlineTime"], tz)
            if not deadline - NOTICE_WINDOW <= now < deadline + NOTICE_WINDOW:
                continue
            for workspace in self.workspaces.list_all(account["id"]):
                self._category(account["id"], workspace, monday, deadline, now, today, totals)

    def _category(self, account_id: str, workspace: dict[str, Any], monday: date, deadline: datetime, now: datetime,
                  today: date, totals: dict[str, int]) -> None:
        sunday = monday + timedelta(days=6)
        recent = self.weeks.list_overlapping(workspace["id"], account_id,
                                             (monday - timedelta(weeks=ACTIVE_WEEKS)).isoformat(), sunday.isoformat())
        if not recent:
            return
        staff = {m["user_id"] for m in self.memberships.list_workspace_memberships(workspace["id"])
                 if is_active(m, account_id) and m.get("role") in STAFF}
        submitted = {w["created_by"] for w in recent
                     if w["end_date"] >= monday.isoformat() and w.get("first_submitted_at")}
        pending = sorted(({w["created_by"] for w in recent} & staff) - submitted)
        dates = (monday.isoformat(), sunday.isoformat())
        if now < deadline:
            due = f"{'hoy' if deadline.date() == today else 'mañana'} a las {deadline.strftime('%I:%M').lstrip('0')}"
            due += " a. m." if deadline.hour < 12 else " p. m."
            for coach in pending:
                if self._first_time("reminder", workspace["id"], account_id, dates[0], coach):
                    self.notices.reminder(coach, *dates, due)
                    totals["reminders"] += 1
            return
        for coach in pending:
            if self._first_time("overdue", workspace["id"], account_id, dates[0], coach):
                self.notices.overdue(coach, *dates)
                totals["overdue"] += 1
        if pending and self._first_time("summary", workspace["id"], account_id, dates[0], "admins"):
            self.notices.overdue_summary(workspace["id"], account_id, workspace.get("name", ""), len(pending), *dates)

    def _first_time(self, kind: str, workspace_id: str, account_id: str, monday: str, target: str) -> bool:
        return self.reviews.mark_notice(f"notice#{workspace_id}#{monday}#{kind}#{target}", account_id, workspace_id)


def handler(event, context):
    logging.getLogger().setLevel(logging.INFO)
    from di import get_training_reminders
    result = get_training_reminders().run()
    logger.info("training reminders: %s", result)
    if result["failed"]:
        raise RuntimeError(f"training reminders failed for {result['failed']} accounts")
    return result

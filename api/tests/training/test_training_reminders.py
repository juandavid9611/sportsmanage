"""The hourly job of the training week, with the real repos (moto)."""
from datetime import datetime, timedelta, timezone

import pytest

from repositories.ddb_session import microcycle_table
from repositories.microcycle_repo_ddb import MicrocycleRepo
from repositories.plan_review_repo_ddb import PlanReviewRepo
from services.training_notices import TrainingNotices, week_label
from services.training_reminders import TrainingReminders
from tests.finance.test_expenses_support import ACC, FakeMembership
from tests.training.test_week_review_api import Inbox, Names

# Week of Monday 11 January 2027; default deadline Sunday 10, 8 p.m. in Bogota (Monday 01:00 UTC).
DUE = datetime(2027, 1, 11, 1, 0, tzinfo=timezone.utc)
ROLES = {("coach1", "ws"): "coach", ("coach2", "ws"): "coach", ("gone", "ws"): "coach:disabled",
         ("admin1", "ws"): "admin", ("player1", "ws"): "user"}


class Accounts:
    def __init__(self, *accounts):
        self.accounts = accounts

    def list_all(self):
        return list(self.accounts)


class Workspaces:
    def list_all(self, account_id):
        if account_id == "roto":
            raise RuntimeError("boom")
        return [{"id": "ws", "name": "Sub 15"}] if account_id == ACC else []


def week(author, start, **extra):
    end = (datetime.fromisoformat(start) + timedelta(days=6)).date().isoformat()
    microcycle_table().put_item(Item={"id": f"{author}{start}", "account_id": ACC, "workspace_id": "ws",
                                      "created_by": author, "start_date": start, "end_date": end, "status": "draft",
                                      **extra})


@pytest.fixture
def job(finance_db):
    def build(settings=None, *others):
        inbox, members = Inbox(), FakeMembership(ROLES)
        club = {"id": ACC, "product": "club", "settings": settings or {}}
        out = TrainingReminders(Accounts(*others, club), Workspaces(), members, MicrocycleRepo(), PlanReviewRepo(),
                                TrainingNotices(inbox, Names(), members))
        out.inbox = inbox
        return out
    return build


def sent(job, now):
    job.inbox.sent.clear()
    job.run(now)
    return [(emails, category) for emails, category, _, _ in job.inbox.sent]


def test_a_coach_who_plans_here_is_reminded_once_the_day_before(job):
    week("coach1", "2027-01-04", first_submitted_at="x")  # last week's
    run = job()
    assert sent(run, DUE - timedelta(hours=25)) == []
    assert sent(run, DUE - timedelta(hours=23)) == [(["coach1@x.co"], "training_week_reminder")]
    assert run.inbox.sent[0][2] == "La semana del 11 al 17 de enero se entrega mañana a las 8:00 p. m."
    assert sent(run, DUE - timedelta(hours=22)) == []


def test_after_the_deadline_the_coach_and_the_admins_know_once(job):
    week("coach1", "2027-01-11")
    run = job()
    assert sent(run, DUE + timedelta(minutes=5)) == [
        (["coach1@x.co"], "training_week_overdue"), (["admin1@x.co"], "training_week_overdue_summary")]
    assert run.inbox.sent[1][2] == "1 entrenador no ha entregado la semana del 11 al 17 de enero."
    assert sent(run, DUE + timedelta(hours=6)) == []
    assert sent(run, DUE + timedelta(hours=25)) == []


def test_nobody_is_bothered_when_there_is_nothing_to_ask(job):
    run = job()
    assert sent(run, DUE - timedelta(hours=1)) == []  # nobody plans here
    week("coach1", "2027-01-11", first_submitted_at="x", status="sent")
    week("gone", "2027-01-04")
    week("coach2", "2026-11-02")  # planned long ago
    assert sent(run, DUE - timedelta(hours=1)) == [] and sent(run, DUE + timedelta(hours=1)) == []


def test_each_club_uses_its_deadline_and_a_failing_one_does_not_stop_the_rest(job):
    week("coach1", "2027-01-11")
    run = job({"training_deadline_weekday": 4, "training_deadline_time": "18:00", "timezone": "Europe/Madrid"},
              {"id": "torneo", "product": "tournament"}, {"id": "roto", "product": "club"})
    friday = datetime(2027, 1, 8, 17, 0, tzinfo=timezone.utc)
    assert sent(run, friday - timedelta(hours=1)) == [(["coach1@x.co"], "training_week_reminder")]
    assert "hoy a las 6:00 p. m." in run.inbox.sent[0][2]
    late = datetime(2027, 1, 10, 22, 0, tzinfo=timezone.utc)  # inside the default window of the broken club
    assert run.run(late)["failed"] == 1


def test_week_label():
    assert week_label("2027-01-04", "2027-01-10") == "4 al 10 de enero"
    assert week_label("2026-12-28", "2027-01-03") == "28 de diciembre al 3 de enero"


def test_the_job_starts_without_the_email_token(finance_db, monkeypatch):
    import di
    for name in ("COURIER_AUTH_TOKEN", "COURIER_TOURNAMENTS_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    for name in ("ACCOUNT", "WORKSPACE", "MEMBERSHIPS", "USER", "NOTIFICATION"):
        monkeypatch.setenv(f"{name}_TABLE_NAME", name)
    monkeypatch.setenv("ONESIGNAL_APP_ID", "x")
    monkeypatch.setenv("ONESIGNAL_REST_API_KEY", "x")
    assert di.get_training_reminders().notices is not None

"""CalendarService.participate: calendar sign-ups keep the event's `participants` and the tour's `bookers` in step.

Fakes only (no AWS). The rules under test:
  * signing up adds the player to the event and, when the event has a tour, creates his booker once (never resets an existing one);
  * withdrawing removes him from the event, and removes his booker ONLY if nothing was recorded on it (goals, assists, cards, mvp, late);
    a booker that holds recorded stats is kept: a withdrawal must not erase match history;
  * an event whose tour no longer exists still records the sign-up, and the problem is logged as a warning (it used to be a bare print).
"""
import copy
import logging
import unittest

from api.schemas.calendar import ParticipationRequest
from services.calendar_service import CalendarService

ACCOUNT = "acc1"
EVENT = "evt1"
TOUR = "tour1"
USER = {"sub": "user-1", "name": "Franco Test"}


class FakeCalendarRepo:
    def __init__(self, event):
        self.item = copy.deepcopy(event) if event else None
        self.updates = []

    def get(self, event_id, account_id):
        return copy.deepcopy(self.item) if self.item and event_id == EVENT and account_id == ACCOUNT else None

    def update(self, event_id, account_id, updates):
        self.updates.append(updates)
        self.item.update(updates)


class FakeTourSvc:
    def __init__(self, tour):
        self.tour = copy.deepcopy(tour) if tour else None
        self.update_calls = []

    def get(self, tour_id, account_id):
        return copy.deepcopy(self.tour) if self.tour and tour_id == TOUR else None

    def update_attributes(self, tour_id, account_id, **attrs):
        self.update_calls.append(attrs)
        self.tour["bookers"] = attrs["bookers"]


def booker(**over):
    base = {"id": "user-1", "name": "Franco Test", "avatarUrl": None, "guests": 1, "approved": True, "late": False,
            "yellowCard": False, "redCard": False, "mvp": False, "goals": 0, "assists": 0}
    base.update(over)
    return base


def service(event=None, tour=None):
    event = {"id": EVENT, "participants": {}, "tour_id": TOUR} if event is None else event
    repo, tours = FakeCalendarRepo(event), FakeTourSvc(tour)
    return CalendarService(repo, None, None, tours, None), repo, tours


def sign(svc, value):
    return svc.participate(EVENT, ACCOUNT, USER, ParticipationRequest(value=value))


class TestSignUp(unittest.TestCase):
    def test_adds_participant_and_a_default_booker(self):
        svc, repo, tours = service(tour={"bookers": {}})
        sign(svc, True)
        self.assertEqual(repo.item["participants"], {"user-1": "Franco Test"})
        self.assertEqual(tours.tour["bookers"]["user-1"], booker())

    def test_signing_up_twice_does_not_duplicate_or_reset_stats(self):
        svc, repo, tours = service(event={"id": EVENT, "participants": {"user-1": "Franco Test"}, "tour_id": TOUR},
                                   tour={"bookers": {"user-1": booker(goals=2, assists=1, mvp=True)}})
        sign(svc, True)
        self.assertEqual(repo.item["participants"], {"user-1": "Franco Test"})
        self.assertEqual(tours.tour["bookers"]["user-1"]["goals"], 2)
        self.assertTrue(tours.tour["bookers"]["user-1"]["mvp"])

    def test_event_without_tour_only_records_the_participant(self):
        svc, repo, tours = service(event={"id": EVENT, "participants": {}})
        sign(svc, True)
        self.assertEqual(repo.item["participants"], {"user-1": "Franco Test"})
        self.assertEqual(tours.update_calls, [])

    def test_unknown_event_returns_none(self):
        svc = CalendarService(FakeCalendarRepo(None), None, None, FakeTourSvc(None), None)
        self.assertIsNone(sign(svc, True))

    def test_user_without_id_or_name_is_rejected(self):
        svc, _, _ = service(tour={"bookers": {}})
        with self.assertRaises(ValueError):
            svc.participate(EVENT, ACCOUNT, {"sub": "user-1"}, ParticipationRequest(value=True))


class TestWithdraw(unittest.TestCase):
    def event(self):
        return {"id": EVENT, "participants": {"user-1": "Franco Test", "user-2": "Otro"}, "tour_id": TOUR}

    def test_withdrawing_removes_an_untouched_booker(self):
        svc, repo, tours = service(event=self.event(), tour={"bookers": {"user-1": booker(), "user-2": booker(id="user-2")}})
        sign(svc, False)
        self.assertEqual(repo.item["participants"], {"user-2": "Otro"})
        self.assertEqual(list(tours.tour["bookers"]), ["user-2"])

    def test_withdrawing_keeps_a_booker_with_recorded_stats(self):
        for field, value in (("goals", 1), ("assists", 3), ("yellowCard", True), ("redCard", True), ("mvp", True), ("late", True)):
            with self.subTest(field=field):
                svc, repo, tours = service(event=self.event(), tour={"bookers": {"user-1": booker(**{field: value})}})
                sign(svc, False)
                self.assertNotIn("user-1", repo.item["participants"])
                self.assertEqual(tours.tour["bookers"]["user-1"][field], value)

    def test_withdrawing_when_not_signed_up_changes_nothing(self):
        svc, repo, tours = service(event={"id": EVENT, "participants": {}, "tour_id": TOUR}, tour={"bookers": {"user-2": booker(id="user-2")}})
        sign(svc, False)
        self.assertEqual(repo.item["participants"], {})
        self.assertEqual(list(tours.tour["bookers"]), ["user-2"])

    def test_signing_up_again_after_a_kept_withdrawal_keeps_the_stats(self):
        svc, repo, tours = service(event=self.event(), tour={"bookers": {"user-1": booker(goals=4)}})
        sign(svc, False)
        sign(svc, True)
        self.assertEqual(repo.item["participants"]["user-1"], "Franco Test")
        self.assertEqual(tours.tour["bookers"]["user-1"]["goals"], 4)


class TestMissingTour(unittest.TestCase):
    def test_sign_up_is_recorded_and_the_missing_tour_is_logged(self):
        svc, repo, tours = service(tour=None)  # event points at TOUR, which does not exist
        with self.assertLogs("services.calendar_service", level=logging.WARNING) as logs:
            result = sign(svc, True)
        self.assertEqual(repo.item["participants"], {"user-1": "Franco Test"})
        self.assertIsNotNone(result)
        self.assertEqual(tours.update_calls, [])
        message = "\n".join(logs.output)
        self.assertIn(EVENT, message)
        self.assertIn(TOUR, message)


if __name__ == "__main__":
    unittest.main()

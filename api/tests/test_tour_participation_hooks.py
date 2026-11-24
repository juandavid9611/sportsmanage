import copy

from api.schemas.calendar import ParticipationRequest
from api.schemas.tours import PatchProperty, PutTour
from core.participation import booker_changes
from services.calendar_service import CalendarService
from services.tour_service import TourService
from tests.services.test_calendar_participate import ACCOUNT, EVENT, TOUR, USER, FakeCalendarRepo


class FakeTourRepo:
    """Returns fresh copies, like the real repo (TourService._map_tour mutates what it is given)."""

    def __init__(self, items=None):
        self.items = {i["id"]: copy.deepcopy(i) for i in (items or [])}

    def get(self, tour_id, account_id):
        item = self.items.get(tour_id)
        return copy.deepcopy(item) if item and item["account_id"] == account_id else None

    def put(self, item):
        self.items[item["id"]] = copy.deepcopy(item)

    def update(self, tour_id, account_id, updates):
        self.items[tour_id].update(copy.deepcopy(updates))

    def delete(self, tour_id, account_id):
        self.items.pop(tour_id, None)


class RecordingSync:
    def __init__(self):
        self.calls = []

    def sync(self, before, after):
        self.calls.append((copy.deepcopy(before), copy.deepcopy(after)))


class S3Stub:
    def get_s3_public_url(self, key):
        return key


def tour(bookers=None, **extra):
    return {"id": "tour_1", "account_id": "acc1", "tour_name": "Partido", "bookers": bookers or {},
            "images": [], **extra}


def booker(user_id="u1", **kw):
    base = {"id": user_id, "name": "Ana", "approved": True, "late": False, "yellowCard": False, "redCard": False,
            "mvp": False, "goals": 0, "assists": 0}
    base.update(kw)
    return base


def make(items=None, with_sync=True):
    repo = FakeTourRepo(items)
    sync = RecordingSync() if with_sync else None
    return TourService(repo, S3Stub(), notifier=None, participation_sync=sync), repo, sync


def test_create_mirrors_the_new_tour():
    svc, repo, sync = make()
    svc.create(PutTour(id="tour_9", name="Nuevo", images=[], bookers={"u1": booker()}), "acc1")
    before, after = sync.calls[0]
    assert before is None and after["id"] == "tour_9" and "u1" in after["bookers"]


def test_update_attributes_with_bookers_mirrors_before_and_after():
    svc, repo, sync = make([tour({"u1": booker()})])
    svc.update_attributes("tour_1", "acc1", bookers={"u1": booker(), "u2": booker("u2")})
    before, after = sync.calls[0]
    assert set(before["bookers"]) == {"u1"} and set(after["bookers"]) == {"u1", "u2"}
    assert after["tour_name"] == "Partido"  # stored form: not yet mapped to the API shape


def test_update_attributes_without_bookers_still_passes_both_versions_but_changes_none():
    svc, repo, sync = make([tour({"u1": booker()})])
    svc.update_attributes("tour_1", "acc1", name="Renombrado")
    before, after = sync.calls[0]
    assert before["bookers"] == after["bookers"]


def test_booker_property_patch_mirrors_the_change():
    svc, repo, sync = make([tour({"u1": booker()})])
    svc.update_booker_property("tour_1", "acc1", "u1", PatchProperty(name="goals", value="2"))
    before, after = sync.calls[0]
    assert before["bookers"]["u1"]["goals"] == 0
    assert after["bookers"]["u1"]["goals"] == 2


def test_put_with_bookers_mirrors():
    svc, repo, sync = make([tour({"u1": booker()})])
    svc.update("tour_1", "acc1", PutTour(name="Partido", bookers={}))
    before, after = sync.calls[0]
    assert set(before["bookers"]) == {"u1"} and after["bookers"] == {}


def test_delete_mirrors_the_removal():
    svc, repo, sync = make([tour({"u1": booker()})])
    svc.delete("tour_1", "acc1")
    before, after = sync.calls[0]
    assert before["id"] == "tour_1" and after is None
    assert "tour_1" not in repo.items


def test_without_a_mirror_nothing_changes():
    svc, repo, _ = make([tour({"u1": booker()})], with_sync=False)
    svc.update_booker_property("tour_1", "acc1", "u1", PatchProperty(name="goals", value="1"))
    svc.update_attributes("tour_1", "acc1", bookers={})
    svc.delete("tour_1", "acc1")
    assert repo.items == {}


def test_a_tour_that_does_not_exist_is_not_mirrored():
    svc, repo, sync = make([])
    assert svc.update_attributes("nope", "acc1", bookers={}) is None
    svc.delete("nope", "acc1")
    assert sync.calls == []


# --- CalendarService.participate through a REAL TourService: proves sign-up and withdrawal reach the mirror ---

def participate_setup(bookers, participants):
    stored = {"id": TOUR, "account_id": ACCOUNT, "tour_name": "Partido", "bookers": bookers, "images": []}
    sync = RecordingSync()
    tours = TourService(FakeTourRepo([stored]), S3Stub(), notifier=None, participation_sync=sync)
    event = {"id": EVENT, "participants": participants, "tour_id": TOUR}
    return CalendarService(FakeCalendarRepo(event), None, None, tours, None), sync


def sign(svc, value):
    return svc.participate(EVENT, ACCOUNT, USER, ParticipationRequest(value=value))


def test_participate_sign_up_mirrors_the_new_booker():
    svc, sync = participate_setup({}, {})
    sign(svc, True)
    before, after = sync.calls[0]
    assert "user-1" not in before["bookers"]
    assert after["bookers"]["user-1"]["approved"] is True
    assert after["tour_name"] == "Partido"  # stored form
    assert booker_changes(before, after) == (["user-1"], [])


def test_participate_withdrawal_without_data_mirrors_a_delete():
    svc, sync = participate_setup({"user-1": booker("user-1")}, {"user-1": "Franco Test"})
    sign(svc, False)
    before, after = sync.calls[0]
    assert "user-1" in before["bookers"] and "user-1" not in after["bookers"]
    assert booker_changes(before, after) == ([], ["user-1"])


def test_participate_withdrawal_with_recorded_data_keeps_the_booker():
    svc, sync = participate_setup({"user-1": booker("user-1", goals=1)}, {"user-1": "Franco Test"})
    sign(svc, False)
    before, after = sync.calls[0]
    assert after["bookers"]["user-1"]["goals"] == 1
    assert booker_changes(before, after) == ([], [])

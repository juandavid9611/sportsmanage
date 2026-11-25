"""core/legacy_wire.py: the old item shapes rendered from an Event and the old bodies parsed (pure)."""
from core.legacy_wire import (
    PutCalendarEvent, PutTour, legacy_category, calendar_body, has_tour, match_create_body, match_update_body, on_calendar, to_calendar_item, to_match_item,
    to_tour_item, tour_body,
)

START = "2025-11-24T16:00:00+00:00"  # 11:00 Bogota


def test_which_old_views_an_event_has():
    assert has_tour({"id": "cm_m1", "has_details": True}) and not has_tour({"id": "tour_1"})
    assert not has_tour({"id": "e1", "club_match_id": "e1", "has_details": False})  # a match never on the calendar
    assert on_calendar({"calendar_event_id": "c1"}) and not on_calendar({"id": "e1"})


def test_calendar_item_has_every_old_key_with_epoch_ms_and_the_account():
    item = to_calendar_item({"id": "t1", "account_id": "acc1", "workspace_id": "ws1", "title": "x",
                             "start_at": START, "calendar_event_id": "c1", "club_match_id": "m1", "has_details": True})
    assert item == {"id": "c1", "account_id": "acc1", "title": "x", "category": None, "start": 1764000000000,
                    "end": None, "allDay": False, "group": "ws1", "location": None, "description": None,
                    "color": None, "participants": {}, "createTour": True, "tourId": "t1", "clubMatchId": "m1"}
    assert to_calendar_item({"id": "cal_c2", "calendar_event_id": "c2"})["tourId"] is None


def test_tour_item_maps_staff_and_passes_image_urls_through_the_url_function():
    item = to_tour_item({"id": "t1", "staff": ["u9"], "images": ["k/1.jpg", "https://x/2.jpg"], "category": "match",
                         "start_at": START}, lambda k: k if k.startswith("https://") else f"https://b/{k}")
    assert item["tourGuides"] == ["u9"] and item["eventType"] == "match"
    assert item["images"] == ["https://b/k/1.jpg", "https://x/2.jpg"]
    assert item["available"] == {"startDate": 1764000000000, "endDate": None} and item["bookers"] == {}


def test_match_item_uses_the_bogota_date_and_camel_case_lineup():
    late = "2025-11-25T03:00:00+00:00"  # 22:00 on the 24th in Bogota
    item = to_match_item({"club_match_id": "m1", "competition_id": "ct1", "start_at": late, "opponent": "Rojos",
                          "lineup": {"saved_at": "s", "entries": [{"roster_entry_id": "r1", "called_up": True,
                                                                   "yellow_card": True}]}})
    assert item["date"] == "2025-11-24" and item["rival"] == "Rojos" and item["calendarEventId"] is None
    assert item["lineup"]["entries"][0] == {"rosterEntryId": "r1", "calledUp": True, "status": "", "minutes": 0,
                                            "goals": 0, "assists": 0, "mvp": False, "late": False,
                                            "yellowCard": True, "redCard": False}
    assert to_match_item({"club_match_id": "m1"})["lineup"] is None


def test_old_bodies_become_event_bodies():
    put = PutCalendarEvent(id="c1", title="x", start=1, end=2, description=None, category="match", group="ws1",
                           clubMatchId="m1", tourId="t1")
    assert calendar_body(put, only_set=False) == {"title": "x", "category": "match", "start_at": 1, "end_at": 2,
                                                  "workspace_id": "ws1"}
    tour = PutTour(name="n", tourGuides=["u1"], available={"startDate": 5, "endDate": None}, eventType="training",
                   calendarEventId="c1", createdAt="x")
    assert tour_body(tour, only_set=True) == {"title": "n", "staff": ["u1"], "category": "training", "start_at": 5}


def test_match_bodies():
    assert match_create_body("ws1", "ct1", "2025-12-01", " Azules ") == {
        "workspace_id": "ws1", "title": "Azules", "opponent": "Azules", "category": "match",
        "start_at": "2025-12-01", "all_day": True, "competition_id": "ct1"}
    timed = {"id": "e1", "start_at": START, "end_at": "2025-11-24T18:00:00+00:00", "calendar_event_id": "e1"}
    assert match_update_body(timed, "2025-12-05", "Rojos") == {
        "opponent": "Rojos", "start_at": "2025-12-05T11:00:00-05:00", "end_at": "2025-12-05T18:00:00+00:00"}
    assert match_update_body({"id": "e1", "all_day": True, "start_at": START}, "2025-12-05", "Rojos") == {
        "opponent": "Rojos", "title": "Rojos", "start_at": "2025-12-05"}


def test_legacy_inputs_map_money_to_other_and_outputs_render_a_friendly_as_a_match():
    put = PutCalendarEvent(id="c1", title="Cuota", start=1, end=2, description=None, category="money", group="ws1")
    assert calendar_body(put, only_set=False)["category"] == "other"
    assert tour_body(PutTour(name="n", eventType="money"), only_set=True)["category"] == "other"
    friendly = {"id": "e1", "category": "friendly", "type": "match", "has_details": True, "calendar_event_id": "e1"}
    assert to_calendar_item(friendly)["category"] == "match"
    assert to_tour_item(friendly, lambda k: k)["eventType"] == "match"
    assert legacy_category({"category": "friendly"}) == "match" and legacy_category({"category": "other"}) == "other"

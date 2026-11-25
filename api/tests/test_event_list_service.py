"""EventListService: window, cursor and tenant scoping of GET /events (fake repo, no AWS)."""
import base64
import json

import pytest

from services.event_list_service import EventListService, InvalidQuery, decode_cursor, encode_cursor, window

SINCE = "2026-11-25T05:00:00+00:00"


class FakeRepo:
    def __init__(self, pages=None):
        self.pages, self.calls = list(pages or [([], None)]), []

    def page_by_workspace_window(self, workspace_id, account_id, since, until, *, limit, start_key=None):
        self.calls.append({"workspace_id": workspace_id, "account_id": account_id, "since": since, "until": until,
                           "limit": limit, "start_key": start_key})
        return self.pages.pop(0)


def test_returns_public_items_and_an_opaque_cursor_that_round_trips():
    last = {"id": "t2", "workspace_id": "ws1", "start_at": "2026-11-26T15:00:00+00:00"}
    repo = FakeRepo([([{"id": "t1", "account_id": "acc1", "synced_at": "x", "title": "vs Rojos"}], last),
                     ([], None)])
    svc = EventListService(repo)
    page = svc.list_workspace("acc1", "ws1", since="2026-11-25T00:00:00-05:00", limit=1)
    assert page["items"] == [{"id": "t1", "title": "vs Rojos"}] and page["next_cursor"]
    assert repo.calls[0]["since"] == SINCE and repo.calls[0]["account_id"] == "acc1"
    second = svc.list_workspace("acc1", "ws1", since="2026-11-25T00:00:00-05:00", limit=1, cursor=page["next_cursor"])
    assert repo.calls[1]["start_key"] == last and second == {"items": [], "next_cursor": None}


def raw_cursor(key):
    return base64.urlsafe_b64encode(json.dumps(key).encode()).decode()


def test_default_until_is_366_days_after_since():
    assert window(SINCE, None) == (SINCE, "2027-11-26T05:00:00+00:00")


def test_explicit_window_and_its_limits():
    assert window(SINCE, "2026-12-01T00:00:00Z") == (SINCE, "2026-12-01T00:00:00+00:00")
    for since, until in (("nope", None), (SINCE, "nope"), (SINCE, "2026-11-01T00:00:00Z"),
                         (SINCE, "2028-01-01T00:00:00Z")):
        with pytest.raises(InvalidQuery):
            window(since, until)


@pytest.mark.parametrize("key", [
    {"id": "t1", "workspace_id": "ws2", "start_at": "2026-11-26T00:00:00+00:00"},  # another workspace
    {"id": "t1", "workspace_id": "ws1", "start_at": "2020-01-01T00:00:00+00:00"},  # outside the window
    {"id": "t1", "workspace_id": "ws1", "start_at": "2026-11-26T00:00:00+00:00", "account_id": "x"},  # extra key
    {"id": 1, "workspace_id": "ws1", "start_at": "2026-11-26T00:00:00+00:00"},  # not a string
])
def test_foreign_or_forged_cursors_are_refused(key):
    with pytest.raises(InvalidQuery):
        decode_cursor(raw_cursor(key), workspace_id="ws1", since=SINCE, until="2027-11-26T05:00:00+00:00")


def test_our_own_cursor_decodes_to_the_start_key():
    key = {"id": "t1", "workspace_id": "ws1", "start_at": "2026-11-26T00:00:00+00:00"}
    assert decode_cursor(encode_cursor(key), workspace_id="ws1", since=SINCE,
                         until="2027-11-26T05:00:00+00:00") == key


def test_garbage_cursor_is_refused():
    with pytest.raises(InvalidQuery):
        decode_cursor("%%%not-base64", workspace_id="ws1", since=SINCE, until="2027-11-26T05:00:00+00:00")


@pytest.mark.parametrize("since,until", [("9999-12-31T23:00:00", None), ("0001-01-01T00:00:00+14:00", None),
                                         (SINCE, "9999-12-31T23:59:59")])
def test_unrepresentable_instants_are_invalid_queries_not_crashes(since, until):
    with pytest.raises(InvalidQuery):
        window(since, until)


@pytest.mark.parametrize("field", ["id", "workspace_id", "start_at"])
def test_a_cursor_with_an_empty_field_is_refused(field):
    key = {"id": "t1", "workspace_id": "ws1", "start_at": "2026-11-26T00:00:00+00:00", field: ""}
    with pytest.raises(InvalidQuery):
        decode_cursor(raw_cursor(key), workspace_id="ws1", since=SINCE, until="2027-11-26T05:00:00+00:00")

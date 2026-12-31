"""Match-day labels and the dates of a week."""
from datetime import date, datetime, timedelta, timezone

import pytest

from core.microcycle import (
    days_between,
    describe_day,
    match_label,
    match_offset,
    parse_week,
    submission_deadline,
)

MON = date(2027, 1, 4)


def labels(days, *match_days):
    matches = [MON + timedelta(days=n) for n in match_days]
    return [match_label(match_offset(MON + timedelta(days=n), matches)) for n in range(days)]


def test_a_normal_week_from_match_to_match():
    # Sunday matches: the one before (day -1) and the one of the week (day 6)
    assert labels(7, -1, 6) == ["MD+1", "MD+2", "MD-4", "MD-3", "MD-2", "MD-1", "MD"]


def test_four_days_between_matches_a_tie_looks_at_the_next_one():
    assert labels(5, 0, 4) == ["MD", "MD+1", "MD-2", "MD-1", "MD"]


def test_two_matches_in_a_week():
    assert labels(7, -1, 2, 6) == ["MD+1", "MD-1", "MD", "MD+1", "MD-2", "MD-1", "MD"]


def test_no_match_close_has_no_label():
    assert labels(4) == [None] * 4
    assert labels(4, -1) == ["MD+1", "MD+2", None, None]
    assert labels(2, 15) == [None, "MD-14"]


def test_a_moved_match_changes_the_labels():
    assert labels(3, 4)[2] == "MD-2" and labels(3, 5)[2] == "MD-3"


def test_suggestion_of_the_day():
    day = describe_day(MON, [MON + timedelta(days=3)])
    assert (day["matchLabel"], day["suggestedOrientation"], day["suggestedLoad"]) == ("MD-3", "endurance", "high")
    assert describe_day(MON, [])["suggestedOrientation"] is None


def test_a_week_lasts_3_to_14_days():
    assert len(days_between(*parse_week("2027-01-04", "2027-01-06"))) == 3
    for end in ("2027-01-05", "2027-01-18", "2027-01-01", "mañana"):
        with pytest.raises(ValueError):
            parse_week("2027-01-04", end)


def test_the_deadline_is_the_day_before_the_week_in_the_club_timezone():
    due = submission_deadline(MON, 6, "20:00", "America/Bogota")
    assert due.astimezone(timezone.utc) == datetime(2027, 1, 4, 1, 0, tzinfo=timezone.utc)
    assert submission_deadline(MON, 4, "18:30", "America/Bogota").date() == date(2027, 1, 1)
    # a week that starts on the deadline's weekday is due the week before
    assert submission_deadline(MON, 0, "08:00", "America/Bogota").date() == date(2026, 12, 28)

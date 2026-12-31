"""The training week ("microciclo"): dates, and the match-day label of each day. Pure functions.

A label is computed from the club's matches every time, never stored: "MD" is a match day, "MD-n" n days before the
next match, "MD+1"/"MD+2" the two days after one. Between two matches the nearest wins, and a tie is "MD-n".
"""
from datetime import date, datetime, time, timedelta
from typing import Any, Iterable
from zoneinfo import ZoneInfo

TYPES = ("introductory", "loading", "impact", "competitive", "recovery", "congested", "no_match")
ORIENTATIONS = ("recovery", "strength", "endurance", "speed", "activation", "technical", "rest")
LOADS = ("low", "medium", "high")

MIN_DAYS, MAX_DAYS = 3, 14
DAYS_AFTER_MATCH = 2  # from the third day on, the week already looks at the next match
LOOK_AHEAD_DAYS = 14

# Offset to the match -> what is usually trained that day and its load. A suggestion, never a rule.
SUGGESTIONS = {
    2: ("recovery", "medium"), 1: ("recovery", "low"), -4: ("strength", "high"), -3: ("endurance", "high"),
    -2: ("speed", "medium"), -1: ("activation", "low"),
}


def parse_week(start: str, end: str) -> tuple[date, date]:
    """The dates of a week, both inclusive. ValueError unless it lasts 3 to 14 days."""
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError as e:
        raise ValueError("Dates must be YYYY-MM-DD") from e
    if not MIN_DAYS <= (last - first).days + 1 <= MAX_DAYS:
        raise ValueError(f"A training week lasts {MIN_DAYS} to {MAX_DAYS} days")
    return first, last


def days_between(first: date, last: date) -> list[date]:
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


def submission_deadline(start: date, weekday: int, at: str, tz: str) -> datetime:
    """When a week must be submitted: the last `weekday` (Monday is 0) before its first day, at the club's `at`."""
    days_before = (start.weekday() - weekday) % 7 or 7
    return datetime.combine(start - timedelta(days=days_before), time.fromisoformat(at), ZoneInfo(tz))


def match_offset(day: date, matches: Iterable[date]) -> int | None:
    """0 on a match day, -n before the next match, 1 or 2 after the last one, None with no match close enough."""
    distances = [(day - m).days for m in matches]
    before = max((d for d in distances if -LOOK_AHEAD_DAYS <= d <= 0), default=None)
    after = min((d for d in distances if 0 < d <= DAYS_AFTER_MATCH), default=None)
    if before is None or after is None:
        return after if before is None else before
    return before if -before <= after else after


def match_label(offset: int | None) -> str | None:
    if offset is None:
        return None
    return "MD" if offset == 0 else f"MD{offset:+d}"


def describe_day(day: date, matches: Iterable[date]) -> dict[str, Any]:
    offset = match_offset(day, matches)
    orientation, load = SUGGESTIONS.get(offset, (None, None))
    return {"date": day.isoformat(), "matchOffset": offset, "matchLabel": match_label(offset),
            "suggestedOrientation": orientation, "suggestedLoad": load}

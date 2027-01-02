"""The season plan ("macrociclo"): its periods and mesocycles as blocks of dates. Pure functions."""
from datetime import date
from typing import Any, Iterable

MIN_SEASON_DAYS, MAX_SEASON_DAYS = 14, 550
MIN_MESOCYCLE_DAYS, MAX_MESOCYCLE_DAYS = 7, 84


def parse_range(start: str, end: str) -> tuple[date, date]:
    """Both inclusive. ValueError if a date does not exist or they are upside down."""
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError as e:
        raise ValueError("Dates must be YYYY-MM-DD") from e
    if last < first:
        raise ValueError("The end is before the start")
    return first, last


def check_season(start: str, end: str) -> tuple[date, date]:
    first, last = parse_range(start, end)
    if not MIN_SEASON_DAYS <= (last - first).days + 1 <= MAX_SEASON_DAYS:
        raise ValueError(f"A season lasts {MIN_SEASON_DAYS} to {MAX_SEASON_DAYS} days")
    return first, last


def check_blocks(blocks: Iterable[dict[str, Any]], season: tuple[date, date], what: str,
                 days: tuple[int, int] = (1, MAX_SEASON_DAYS)) -> list[dict[str, Any]]:
    """The blocks by date. ValueError if one leaves the season, two share a day or an id, or one is too short or
    long. Gaps are allowed: the club may not train."""
    ordered = sorted(blocks, key=lambda b: b["start_date"])
    if len({b["id"] for b in ordered}) != len(ordered):
        raise ValueError(f"Two {what}s have the same id")
    previous = None
    for block in ordered:
        first, last = parse_range(block["start_date"], block["end_date"])
        if first < season[0] or last > season[1]:
            raise ValueError(f"A {what} is out of the season")
        if previous and first <= previous:
            raise ValueError(f"Two {what}s share dates")
        if not days[0] <= (last - first).days + 1 <= days[1]:
            raise ValueError(f"A {what} lasts {days[0]} to {days[1]} days")
        previous = last
    return ordered

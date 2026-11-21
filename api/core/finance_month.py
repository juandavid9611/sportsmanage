"""`month=YYYY-MM` filter shared by the finance lists (expenses, club payment requests)."""
import calendar
import re

MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"
MONTH_DOC = "Only the rows of this month (YYYY-MM). Without it the whole history is returned."

_MONTH_RE = re.compile(MONTH_PATTERN)


def month_bounds(month: str) -> tuple[str, str]:
    """('YYYY-MM-01', 'YYYY-MM-<last day>') of a 'YYYY-MM' month. ValueError if it is not one."""
    if not isinstance(month, str) or not _MONTH_RE.fullmatch(month):
        raise ValueError("month must be YYYY-MM")
    year, mon = int(month[:4]), int(month[5:])
    return f"{month}-01", f"{month}-{calendar.monthrange(year, mon)[1]:02d}"


def month_key_of(value) -> str | None:
    """'YYYY-MM' of a stored date ('YYYY-MM-DD' or an ISO datetime); None when it is not a usable date."""
    if not isinstance(value, str):
        return None
    key = value[:7]
    return key if _MONTH_RE.fullmatch(key) else None

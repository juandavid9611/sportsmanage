"""The club's events from the Event read model, for the web (GET /events). Read-only, tenant- and workspace-scoped.

The sources (Calendar, Tour, ClubMatch) stay canonical; this only lists what the mirror derived."""
import base64
import binascii
import json
from datetime import datetime, timedelta
from typing import Any

from core.events import public_event, to_utc_iso

MAX_WINDOW = timedelta(days=366)
_CURSOR_KEYS = {"id", "workspace_id", "start_at"}  # the table key plus the workspace_start_index keys


class InvalidQuery(ValueError):
    """A malformed date, window or cursor (HTTP 400)."""


def window(since: str, until: str | None) -> tuple[str, str]:
    """The [since, until] bounds as UTC ISO strings (the format `start_at` is stored in, so they compare as text)."""
    start = to_utc_iso(since)
    if start is None:
        raise InvalidQuery("since must be an ISO-8601 date or instant.")
    try:
        longest = (datetime.fromisoformat(start) + MAX_WINDOW).isoformat()
    except OverflowError as exc:
        raise InvalidQuery("since is out of range.") from exc
    if until is None:
        return start, longest
    end = to_utc_iso(until)
    if end is None or end < start:
        raise InvalidQuery("until must be an ISO-8601 instant not before since.")
    if end > longest:
        raise InvalidQuery("The window is at most 366 days.")
    return start, end


def encode_cursor(key: dict[str, Any] | None) -> str | None:
    if not key:
        return None
    raw = json.dumps({k: str(key[k]) for k in sorted(_CURSOR_KEYS)}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None, *, workspace_id: str, since: str, until: str) -> dict[str, str] | None:
    """The DynamoDB start key a cursor names. Refused unless it is exactly our key, for this workspace, inside the
    window (a client can never page into another workspace or account: the query also filters the account)."""
    if not cursor:
        return None
    try:
        key = json.loads(base64.urlsafe_b64decode((cursor + "=" * (-len(cursor) % 4)).encode()).decode())
    except (binascii.Error, UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise InvalidQuery("Invalid cursor.") from exc
    if (not isinstance(key, dict) or set(key) != _CURSOR_KEYS
            or not all(isinstance(v, str) and v for v in key.values())
            or key["workspace_id"] != workspace_id or not since <= key["start_at"] <= until):
        raise InvalidQuery("Invalid cursor.")
    return key


class EventListService:
    def __init__(self, repo) -> None:
        self._repo = repo

    def list_workspace(self, account_id: str, workspace_id: str, *, since: str, until: str | None = None,
                       limit: int = 100, cursor: str | None = None) -> dict[str, Any]:
        start, end = window(since, until)
        start_key = decode_cursor(cursor, workspace_id=workspace_id, since=start, until=end)
        items, last_key = self._repo.page_by_workspace_window(workspace_id, account_id, start, end,
                                                              limit=limit, start_key=start_key)
        return {"items": [public_event(i) for i in items], "next_cursor": encode_cursor(last_key)}

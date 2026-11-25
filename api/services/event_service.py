"""The canonical club Event service (R2.3, docs/NAMING.md): every event read and write, on EventRepo.

Replaces the services of the retired model (calendar, details, club matches) and its builder. Every
write first checks EventWrites (the migration freeze), then writes ONE item; after it the Participation mirrors run
with the stored item before and after the write (booker rows `{event_id}#{user_id}`, lineup rows
`lineup#<club_match_id>#<roster entry>`). The mirrors and the notifier are best-effort: they never fail a request.

Tenant isolation is the repo's (account_id on every read and write); workspace checks are the caller's (the routers
answer 400 when an event is not in the requested workspace, as the old routes did).
"""
import base64
import binascii
import json
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Callable, Iterable
from uuid import uuid4

from core.events import (
    has_details,
    EventValidationError, apply_map_ops, apply_rsvp, booker_field, booker_has_recorded_data, lineup_entry_index,
    new_event, parse_lineup_stat, public_view, to_utc_iso, update_fields, validate_lineup,
)

logger = logging.getLogger(__name__)

MAX_WINDOW = timedelta(days=366)
_CURSOR_KEYS = ("id", "workspace_id", "start_at")


class InvalidQuery(ValueError):
    """A malformed date, window or cursor (HTTP 400)."""


class EventConflict(ValueError):
    """An event with that id already exists (HTTP 409)."""


class LineupConflict(ValueError):
    """The lineup changed while saving a stat (HTTP 400, like the old route)."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    return uuid4().hex


# ── list window and cursor ──

def window(since: str | None, until: str | None) -> tuple[str | None, str | None]:
    """[since, until] as UTC ISO (the format `start_at` is stored in). With `since`, the window is at most 366 days
    (default since + 366 days), as today's GET /events. Without it the whole history up to `until` is listed."""
    start = to_utc_iso(since) if since is not None else None
    if since is not None and start is None:
        raise InvalidQuery("since must be an ISO-8601 date or instant.")
    end = to_utc_iso(until) if until is not None else None
    if until is not None and end is None:
        raise InvalidQuery("until must be an ISO-8601 instant.")
    if start is None:
        return None, end
    try:
        longest = (datetime.fromisoformat(start) + MAX_WINDOW).isoformat()
    except OverflowError as exc:
        raise InvalidQuery("since is out of range.") from exc
    if end is None:
        return start, longest
    if end < start:
        raise InvalidQuery("until must be an ISO-8601 instant not before since.")
    if end > longest:
        raise InvalidQuery("The window is at most 366 days.")
    return start, end


def encode_cursor(key: dict[str, Any] | None) -> str | None:
    if not key:
        return None
    raw = json.dumps({k: str(key[k]) for k in _CURSOR_KEYS}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> dict[str, Any] | None:
    """The page start key a cursor names (the repo then refuses it unless it is ours, for this workspace and
    window)."""
    if not cursor:
        return None
    try:
        key = json.loads(base64.urlsafe_b64decode((cursor + "=" * (-len(cursor) % 4)).encode()).decode())
    except (binascii.Error, UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise InvalidQuery("Invalid cursor.") from exc
    if not isinstance(key, dict):
        raise InvalidQuery("Invalid cursor.")
    return key


class EventService:
    def __init__(self, repo, *, writes, s3, notifier=None, user_svc=None, competitions=None, roster=None,
                 participation_sync=None, lineup_sync=None, clock: Callable[[], str] = _utc_now,
                 new_id: Callable[[], str] = _new_id) -> None:
        self.repo = repo                    # EventRepo
        self.writes = writes                # EventWrites
        self.s3 = s3                        # S3Adapter
        self.notifier = notifier            # Notifications (calendar_event_created)
        self.user_svc = user_svc            # UserService (who to notify)
        self.competitions = competitions    # ClubTournamentRepo: get(id, account_id)
        self.roster = roster                # ClubRosterRepo: list_by_tournament(id, account_id)
        self._participation_sync = participation_sync
        self._lineup_sync = lineup_sync
        self._clock = clock
        self._new_id = new_id

    # ── reads ──

    def get(self, any_id: str, account_id: str) -> dict[str, Any] | None:
        """The stored event an id names (event id, legacy calendar id or legacy match id), this account's only."""
        return self.repo.resolve(any_id, account_id)

    def view(self, item: dict[str, Any]) -> dict[str, Any]:
        """An event on the `/events` wire, with image keys as public URLs (URLs pass through unchanged)."""
        out = public_view(item)
        if "images" in out:
            out["images"] = [self.s3.get_s3_public_url(key=image) for image in out["images"]]
        return out

    def list_events(self, account_id: str, workspace_id: str, *, since: str | None = None, until: str | None = None,
             type: str | None = None, competition_id: str | None = None, limit: int = 100,
             cursor: str | None = None) -> dict[str, Any]:
        """A workspace's events, oldest start first, one page at a time. With `competition_id`, the matches of that
        competition (newest first, one page). Events without a start are only in the competition and legacy lists."""
        if competition_id:
            items = [e for e in self.repo.list_by_competition(competition_id, account_id)
                     if e.get("workspace_id") == workspace_id and (not type or e.get("type") == type)]
            return {"items": [self.view(i) for i in items], "next_cursor": None}
        start, end = window(since, until)
        try:
            items, last_key = self.repo.list_by_workspace(workspace_id, account_id, start, end, limit=limit,
                                                          start_key=decode_cursor(cursor), type=type)
        except InvalidQuery:
            raise
        except ValueError as exc:  # InvalidStartKey
            raise InvalidQuery("Invalid cursor.") from exc
        return {"items": [self.view(i) for i in items], "next_cursor": encode_cursor(last_key)}

    # ── writes ──

    def _check_competition(self, competition_id: str | None, workspace_id: str | None, account_id: str) -> None:
        if not competition_id:
            return
        competition = self.competitions.get(competition_id, account_id) if self.competitions else None
        if not competition or competition.get("workspace_id") != workspace_id:
            raise EventValidationError("Competition not found in this workspace")

    def create(self, body: dict[str, Any], account_id: str, *, on_calendar: bool = True, notify: bool = True,
               event_id: str | None = None, has_details: bool = True,
               allow_bookers: bool = False) -> dict[str, Any]:
        """Create an event. `on_calendar` gives it a calendar id (its own id: the legacy /calendar lists it); a
        match in a competition gets its own id as `club_match_id` (D4). `notify` sends the in-app notice the old
        calendar create sent."""
        self.writes.check()
        now = self._clock()
        item = new_event(body, event_id=event_id or self._new_id(), account_id=account_id, now=now,
                         has_details=has_details, allow_bookers=allow_bookers)
        self._check_competition(item.get("competition_id"), item["workspace_id"], account_id)
        if on_calendar:
            item["calendar_event_id"] = item["id"]
        if item["type"] == "match" and item.get("competition_id"):
            item["club_match_id"] = item["id"]
        if not self.repo.create(item):
            raise EventConflict(f"Event {item['id']} already exists")
        self._mirror(None, item)
        if notify:
            self.notify_created(item, account_id)
        return item

    def update(self, event_id: str, account_id: str, body: dict[str, Any], *,
               internal: dict[str, Any] | None = None,
               move_to_workspace: str | None = None, allow_bookers: bool = False) -> dict[str, Any] | None:
        """Apply an update body (validated by the core) plus `internal` fields set by this code only (legacy id
        pointers; None = remove). Returns the stored event after the write, None when it does not exist.

        `move_to_workspace` is for the legacy PUT /calendar adapter ONLY (the old route moved an event to the
        workspace in its body); the /events routes never pass it and refuse a workspace change."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing:
            return None
        fields = update_fields(body, existing, allow_bookers=allow_bookers)
        fields.update(internal or {})
        if move_to_workspace and move_to_workspace != existing.get("workspace_id"):
            fields["workspace_id"] = move_to_workspace
        merged = {**existing, **fields}
        if "competition_id" in fields:
            self._check_competition(fields["competition_id"], existing.get("workspace_id"), account_id)
        if merged.get("type") == "match" and merged.get("competition_id") and not merged.get("club_match_id"):
            fields["club_match_id"] = existing["id"]
        if not fields:
            return existing
        after = self.repo.update(existing["id"], account_id, fields, now=self._clock())
        if after is None:
            return None
        self._mirror(existing, after)
        return after

    def delete(self, event_id: str, account_id: str) -> bool:
        """Delete an event; its booker and lineup Participation rows go with it."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing or not self.repo.delete(existing["id"], account_id):
            return False
        self._mirror(existing, None)
        return True

    def remove_from_competition(self, event_id: str, account_id: str) -> bool:
        """A match leaves its competition (the old "delete a club match"): an event on the calendar or with details
        (bookers, score: the old details record survived a match delete) stays as a plain event (its competition,
        club match id, opponent and lineup go, and so do its lineup rows); a match without either is deleted. False
        when the event does not exist."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing:
            return False
        if existing.get("calendar_event_id") or has_details(existing):
            return self.update(existing["id"], account_id, {}, internal={
                "competition_id": None, "club_match_id": None, "opponent": None, "lineup": None}) is not None
        return self.delete(existing["id"], account_id)

    def strip_roster_entry(self, competition_id: str, roster_entry_id: str, account_id: str) -> list[str]:
        """Remove a roster entry from every saved lineup of a competition's matches (so stats don't count a ghost);
        returns the ids of the events changed. Each event is written (and mirrored) on its own."""
        self.writes.check()
        changed = []
        for event in self.repo.list_by_competition(competition_id, account_id):
            lineup = event.get("lineup")
            if lineup and any(e.get("roster_entry_id") == roster_entry_id for e in lineup.get("entries") or []):
                lineup = {**lineup, "entries": [e for e in lineup["entries"]
                                                if e.get("roster_entry_id") != roster_entry_id]}
                if self.update(event["id"], account_id, {}, internal={"lineup": lineup}) is not None:
                    changed.append(event["id"])
        return changed

    def resync_lineups_of_entry(self, competition_id: str, roster_entry_id: str, account_id: str) -> None:
        """Re-mirror the lineup rows of the competition's matches that contain this roster entry (a guest rename).
        Best-effort, like every mirror."""
        try:
            for event in self.repo.list_by_competition(competition_id, account_id):
                entries = (event.get("lineup") or {}).get("entries") or []
                if any(e.get("roster_entry_id") == roster_entry_id for e in entries):
                    self._mirror(event, event)
        except Exception:  # noqa: BLE001 - the mirror must never break the request
            logger.warning("lineup mirror failed", exc_info=True)

    def participate(self, event_id: str, account_id: str, user: dict[str, Any], value: bool) -> dict | None:
        """RSVP yes/no (core.events.apply_rsvp rules), each map key written atomically."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing:
            return None
        ops = apply_rsvp(existing, user, value)
        bookers = existing.get("bookers") if isinstance(existing.get("bookers"), dict) else {}
        if value is False and user.get("sub") in bookers and booker_has_recorded_data(bookers[user["sub"]]):
            logger.info("participate: a user withdrew from event %s but keeps his booker (recorded data)",
                        existing["id"])
        after = existing
        for map_name, key, map_value in ops:
            stored = self.repo.set_map_entry(existing["id"], account_id, map_name, key, map_value, now=self._clock())
            if stored is None:
                return None
            after = stored
        if ops:
            self._mirror(existing, after, lineup=False)
        return after

    def patch_booker(self, event_id: str, account_id: str, user_id: str, name: str, value: Any) -> dict | None:
        """Set one field of one booker (core.events.booker_field rules). Returns the event's bookers."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing:
            return None
        field, parsed = booker_field(existing, user_id, name, value)
        booker = {**existing["bookers"][user_id], field: parsed}
        after = self.repo.set_map_entry(existing["id"], account_id, "bookers", user_id, booker, now=self._clock())
        if after is None:
            return None
        self._mirror(existing, after, lineup=False)
        return after.get("bookers", {})

    def presign_images(self, event_id: str, account_id: str, files: Iterable[Any]) -> dict[str, str] | None:
        """Presigned PUT URLs under `{env}/accounts/{a}/events/{id}/` (D13), by file name."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing:
            return None
        urls = {}
        for file in files:
            if not file.file_name or not file.content_type:
                raise EventValidationError("File 'name' and 'content_type' cannot be empty.")
            urls[file.file_name] = self.s3.presign_event_image_put(
                account_id=account_id, event_id=existing["id"], filename=file.file_name,
                content_type=file.content_type)["url"]
        return urls

    def add_images(self, event_id: str, account_id: str, file_names: list[str]) -> list[str] | None:
        """Set the event's images to these uploaded files (the old add_images REPLACED the list; kept)."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing:
            return None
        keys = [self.s3.event_image_key(account_id, existing["id"], name) for name in file_names]
        after = self.repo.update(existing["id"], account_id, {"images": keys}, now=self._clock())
        if after is None:
            return None
        return keys

    def save_lineup(self, event_id: str, account_id: str, entries: list[dict[str, Any]]) -> dict | None:
        """Save a match event's lineup against its competition roster; stats of kept entries survive."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing:
            return None
        competition_id = existing.get("competition_id")
        if not competition_id:
            raise EventValidationError("This event is not a match of a competition")
        roster_ids = {r["id"] for r in self.roster.list_by_tournament(competition_id, account_id)}
        previous = (existing.get("lineup") or {}).get("entries", [])
        now = self._clock()
        lineup = {"entries": validate_lineup(entries, roster_ids, previous), "saved_at": now}
        after = self.repo.update(existing["id"], account_id, {"lineup": lineup}, now=now)
        if after is None:
            return None
        self._mirror(existing, after)
        return after

    def patch_lineup_entry_stat(self, event_id: str, account_id: str, roster_entry_id: str, name: str,
                                value: Any) -> dict | None:
        """Set one stat of a called-up player's lineup entry, atomically at its index."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing:
            return None
        index = lineup_entry_index(existing, roster_entry_id)
        field, parsed = parse_lineup_stat(name, value)
        if not self.repo.set_lineup_entry_field(existing["id"], account_id, index, roster_entry_id, field, parsed,
                                                now=self._clock()):
            raise LineupConflict("The lineup changed while saving, please retry")
        after = self.repo.get(existing["id"], account_id)
        self._mirror(existing, after)
        return after

    # ── best-effort side effects ──

    def _mirror(self, before: dict[str, Any] | None, after: dict[str, Any] | None, *, lineup: bool = True) -> None:
        """`lineup=False` for map-only writes (RSVP, booker patch): they cannot change a lineup."""
        if self._participation_sync is not None:
            try:
                self._participation_sync.sync(before, after)
            except Exception:  # noqa: BLE001 - the mirror must never break the request
                logger.warning("participation mirror failed", exc_info=True)
        if lineup and self._lineup_sync is not None:
            try:
                self._lineup_sync.sync(before, after)
            except Exception:  # noqa: BLE001
                logger.warning("lineup mirror failed", exc_info=True)

    def notify_created(self, item: dict[str, Any], account_id: str) -> None:
        if self.notifier is None or self.user_svc is None:
            return
        try:
            users = self.user_svc.list_users(account_id, group=item["workspace_id"], include_disabled=False)
            start_ms = int(datetime.fromisoformat(item["start_at"]).timestamp() * 1000)
            notice = SimpleNamespace(title=item.get("title") or "", start=start_ms, location=item.get("location"),
                                     description=item.get("description"))
            self.notifier.calendar_event_created(user_emails=[u["email"] for u in users if u.get("email")],
                                                 calendar_event=notice)
        except Exception:  # noqa: BLE001 - a notification never fails the create
            logger.warning("event created notification failed for event %s", item["id"], exc_info=True)

"""The canonical club Event service (R2.3, docs/NAMING.md): every event read and write, on EventRepo.

Replaces the services of the retired model (calendar, details, club matches) and its builder. Every
write first checks EventWrites (the migration freeze), then writes ONE item. The per-person facts (sign-ups,
attendance, call-up, stats) are Participation rows written by ParticipationService (plan participation-fold-in P1.3);
every event view carries them as `participations` and `participation_summary`. The notifier is best-effort: it
never fails a request.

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

from core.event_media import (
    MAX_FILES_PER_UPLOAD, MAX_MEDIA_PER_EVENT, MEDIA_FIELD, check_media_file, media_view,
)
from core.events import EventValidationError, has_details, new_event, public_view, to_utc_iso, update_fields
from core.participation import summary as participation_summary, view as participation_view

logger = logging.getLogger(__name__)

MAX_WINDOW = timedelta(days=366)
_CURSOR_KEYS = ("id", "workspace_id", "start_at")


class InvalidQuery(ValueError):
    """A malformed date, window or cursor (HTTP 400)."""


class EventConflict(ValueError):
    """An event with that id already exists (HTTP 409)."""


# The rows of an event attached to a returned item by a per-person write (read fresh after it), so the view does
# not re-read them through the eventually consistent index. Never stored, never on the wire.
ROWS_KEY = "_participation_rows"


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
                 participations=None, clock: Callable[[], str] = _utc_now,
                 new_id: Callable[[], str] = _new_id,
                 new_token: Callable[[], str] = lambda: uuid4().hex[:12]) -> None:
        self.repo = repo                    # EventRepo
        self.writes = writes                # EventWrites
        self.s3 = s3                        # S3Adapter
        self.notifier = notifier            # Notifications (calendar_event_created)
        self.user_svc = user_svc            # UserService (who to notify)
        self.competitions = competitions    # ClubTournamentRepo: get(id, account_id)
        self.roster = roster                # ClubRosterRepo: list_by_tournament(id, account_id)
        self.participations = participations  # ParticipationService
        self._clock = clock
        self._new_id = new_id
        self._new_token = new_token

    # ── reads ──

    def get(self, any_id: str, account_id: str) -> dict[str, Any] | None:
        """The stored event an id names (event id, legacy calendar id or legacy match id), this account's only."""
        return self.repo.resolve(any_id, account_id)

    def _people(self) -> Any:
        if self.participations is None:
            raise RuntimeError("Participation is not configured")
        return self.participations

    def rows_of(self, item: dict[str, Any]) -> list[dict[str, Any]]:
        """The event's Participation rows: the ones a write attached (read fresh after it), else read."""
        rows = item.get(ROWS_KEY)
        if rows is None:
            rows = self._people().for_event(item, item["account_id"])
        return list(rows)

    def view(self, item: dict[str, Any], rows: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """An event on the `/events` wire, with image keys as public URLs (URLs pass through unchanged) and the
        event's people: `participations` (one row view per person, by id) and `participation_summary` (from `rows`,
        else `rows_of`)."""
        out = public_view(item)
        if "images" in out:
            out["images"] = [self.s3.get_s3_public_url(key=image) for image in out["images"]]
        if MEDIA_FIELD in out:
            out[MEDIA_FIELD] = [media_view(key, self.s3.get_s3_public_url(key=key)) for key in out[MEDIA_FIELD]]
        rows = self.rows_of(item) if rows is None else rows
        out["participations"] = [participation_view(r) for r in sorted(rows, key=lambda r: str(r.get("id")))]
        out["participation_summary"] = participation_summary(rows)
        return out

    def participations_of(self, item: dict[str, Any]) -> dict[str, Any]:
        """`GET /events/{id}/participations`: the event's row views and their summary."""
        rows = self.rows_of(item)
        return {"event_id": item["id"],
                "items": [participation_view(r) for r in sorted(rows, key=lambda r: str(r.get("id")))],
                "summary": participation_summary(rows)}

    def list_page(self, account_id: str, workspace_id: str, *, since: str | None = None, until: str | None = None,
                  type: str | None = None, competition_id: str | None = None, limit: int = 100,
                  cursor: str | None = None) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]], str | None]:
        """One page of a workspace's events (stored form), oldest start first, with the rows of each event and the
        next cursor. With `competition_id`, the matches of that competition (newest first, one page). Events
        without a start are only in the competition list and list_all_of_workspace."""
        if competition_id:
            items = [e for e in self.repo.list_by_competition(competition_id, account_id)
                     if e.get("workspace_id") == workspace_id and (not type or e.get("type") == type)]
            return items, self._people().for_events(items, account_id), None
        start, end = window(since, until)
        try:
            items, last_key = self.repo.list_by_workspace(workspace_id, account_id, start, end, limit=limit,
                                                          start_key=decode_cursor(cursor), type=type)
        except InvalidQuery:
            raise
        except ValueError as exc:  # InvalidStartKey
            raise InvalidQuery("Invalid cursor.") from exc
        return items, self._people().for_events(items, account_id), encode_cursor(last_key)

    def list_events(self, account_id: str, workspace_id: str, **query: Any) -> dict[str, Any]:
        """`GET /events`: one page of event views, each with its people."""
        items, rows, cursor = self.list_page(account_id, workspace_id, **query)
        return {"items": [self.view(i, rows.get(i["id"], [])) for i in items], "next_cursor": cursor}

    # ── writes ──

    def _check_competition(self, competition_id: str | None, workspace_id: str | None, account_id: str) -> None:
        if not competition_id:
            return
        competition = self.competitions.get(competition_id, account_id) if self.competitions else None
        if not competition or competition.get("workspace_id") != workspace_id:
            raise EventValidationError("Competition not found in this workspace")

    def create(self, body: dict[str, Any], account_id: str, *, on_calendar: bool = True, notify: bool = True,
               event_id: str | None = None, has_details: bool = True) -> dict[str, Any]:
        """Create an event. `on_calendar` gives it a calendar id (its own id: the calendar lists it); a
        match in a competition gets its own id as `club_match_id` (D4). `notify` sends the in-app notice the old
        calendar create sent."""
        self.writes.check()
        now = self._clock()
        item = new_event(body, event_id=event_id or self._new_id(), account_id=account_id, now=now,
                         has_details=has_details)
        self._check_competition(item.get("competition_id"), item["workspace_id"], account_id)
        if on_calendar:
            item["calendar_event_id"] = item["id"]
        if item["type"] == "match" and item.get("competition_id"):
            item["club_match_id"] = item["id"]
        if not self.repo.create(item):
            raise EventConflict(f"Event {item['id']} already exists")
        if notify:
            self.notify_created(item, account_id)
        return item

    def update(self, event_id: str, account_id: str, body: dict[str, Any], *,
               internal: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Apply an update body (validated by the core) plus `internal` fields set by this code only (legacy id
        pointers; None = remove). Returns the stored event after the write, None when it does not exist. The
        workspace of an event never changes (the core refuses it)."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing:
            return None
        fields = update_fields(body, existing)
        fields.update(internal or {})
        merged = {**existing, **fields}
        if "competition_id" in fields:
            self._check_competition(fields["competition_id"], existing.get("workspace_id"), account_id)
        if merged.get("type") == "match" and merged.get("competition_id") and not merged.get("club_match_id"):
            fields["club_match_id"] = existing["id"]
        if not fields:
            return existing
        return self.repo.update(existing["id"], account_id, fields, now=self._clock())

    def delete(self, event_id: str, account_id: str) -> bool:
        """Delete an event, then its Participation rows (an orphan row is invisible to readers; the other order
        could lose rows of an event that survives)."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing or not self.repo.delete(existing["id"], account_id):
            return False
        self._people().delete_event_rows(existing)
        return True

    def remove_from_competition(self, event_id: str, account_id: str) -> bool:
        """A match leaves its competition (the old "delete a club match"): an event on the calendar or with details
        (attendance, score: the old details record survived a match delete) stays as a plain event (its
        competition, club match id, opponent, `lineup_saved_at` and every call-up go); a match without either is
        deleted. False when the event does not exist."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing:
            return False
        if existing.get("calendar_event_id") or has_details(existing):
            # The call-ups first, the event last: a failure in between leaves a match without call-ups (a rerun
            # finishes it), never a plain event that still carries call-up fields.
            self._people().clear_call_ups(existing)
            return self.update(existing["id"], account_id, {}, internal={
                "competition_id": None, "club_match_id": None, "opponent": None, "lineup_saved_at": None}) is not None
        return self.delete(existing["id"], account_id)

    def strip_roster_entry(self, competition_id: str, roster_entry_id: str, account_id: str) -> list[str]:
        """Remove a roster entry from every call-up of a competition's matches (so stats don't count a ghost; its
        guest rows go); returns the ids of the events changed."""
        self.writes.check()
        return self._people().strip_roster_entry(self.repo.list_by_competition(competition_id, account_id),
                                                 roster_entry_id)

    def resync_lineups_of_entry(self, competition_id: str, roster_entry_id: str, account_id: str) -> None:
        """A guest was renamed in the roster: the name on its rows follows. Best-effort (the roster write already
        happened; the next call-up save or the fold re-derives the name): it never fails the rename."""
        try:
            entry = self.roster.get(roster_entry_id, account_id, consistent=True) if self.roster else None
            if not entry or entry.get("user_id") or not entry.get("guest_name"):
                return
            self._people().rename_guest(self.repo.list_by_competition(competition_id, account_id), roster_entry_id,
                                        entry["guest_name"])
        except Exception:  # noqa: BLE001 - never fail the rename
            logger.warning("guest rename did not reach the call-ups of competition %s", competition_id,
                           exc_info=True)

    # ── per-person writes (Participation) ──

    def rsvp(self, event_id: str, account_id: str, user: dict[str, Any], value: bool) -> dict | None:
        """A sign-up answer (core.participation.rsvp_change rules). Returns the event with its rows attached, None
        when it does not exist."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing:
            return None
        return {**existing, ROWS_KEY: self._people().rsvp(existing, user, value)}

    def patch_participation(self, event_id: str, account_id: str, person: str, body: dict[str, Any]) -> dict | None:
        """Set some attendance/stat fields of one person (core.participation.patch_change rules). Returns
        `(event, row after)`, None when the event does not exist."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing:
            return None
        return existing, self._people().patch(existing, person, body)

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

    # ── gallery (photos and videos of a match) ──

    def _match_for_media(self, event_id: str, account_id: str) -> dict[str, Any] | None:
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if existing and existing.get("category") != "match":
            raise EventValidationError("Only a match has a gallery.")
        return existing

    def presign_media(self, event_id: str, account_id: str, files: list[Any]) -> list[dict[str, str]] | None:
        """Presigned PUTs for gallery files (photos or videos, type and size pinned), one per file in order, each
        `{file_name, key, url}` under `{env}/accounts/{a}/events/{id}/media/`. None when the event is missing."""
        existing = self._match_for_media(event_id, account_id)
        if not existing:
            return None
        if not 0 < len(files) <= MAX_FILES_PER_UPLOAD:
            raise EventValidationError(f"Send between 1 and {MAX_FILES_PER_UPLOAD} files.")
        if len(existing.get(MEDIA_FIELD) or []) + len(files) > MAX_MEDIA_PER_EVENT:
            raise EventValidationError(f"A match gallery holds at most {MAX_MEDIA_PER_EVENT} files.")
        uploads = []
        for file in files:
            try:
                check_media_file(file.file_name, file.content_type, file.size)
            except ValueError as exc:
                raise EventValidationError(f"{file.file_name}: {exc}") from exc
            key = self.s3.event_media_key(account_id, existing["id"], self._new_token(), file.file_name)
            url = self.s3.presign_event_media_put(key=key, content_type=file.content_type.lower(),
                                                  content_length=file.size)["url"]
            uploads.append({"file_name": file.file_name, "key": key, "url": url})
        return uploads

    def add_media(self, event_id: str, account_id: str, keys: list[str]) -> list[dict[str, Any]] | None:
        """Append uploaded gallery files (keys from `presign_media`) to the match's gallery; a key already there is
        skipped, so a replay changes nothing. Returns the gallery, None when the event is missing."""
        existing = self._match_for_media(event_id, account_id)
        if not existing:
            return None
        prefix = self.s3.event_media_prefix(account_id, existing["id"])
        if any(not isinstance(k, str) or not k.startswith(prefix) or "/" in k[len(prefix):] for k in keys):
            raise EventValidationError("Every key must be an upload of this match's gallery.")
        current = list(existing.get(MEDIA_FIELD) or [])
        new = [k for k in dict.fromkeys(keys) if k not in current]
        after = existing
        if new:
            after = self.repo.append_media(existing["id"], account_id, new, now=self._clock(),
                                           max_items=MAX_MEDIA_PER_EVENT)
            if after is None:
                if self.repo.get(existing["id"], account_id) is None:
                    return None
                raise EventConflict(f"A match gallery holds at most {MAX_MEDIA_PER_EVENT} files.")
        return self._media_of(after)

    def remove_media(self, event_id: str, account_id: str, key: str) -> list[dict[str, Any]] | None:
        """Take one file out of the match's gallery and delete it from S3 (best effort: the gallery never points at
        a deleted file, an orphan object is harmless). Returns the gallery, None when the event is missing."""
        existing = self._match_for_media(event_id, account_id)
        if not existing:
            return None
        had = key in (existing.get(MEDIA_FIELD) or [])
        after = self.repo.remove_media(existing["id"], account_id, key, now=self._clock())
        if after is None:
            return None
        if had:
            try:
                self.s3.delete_file(key)
            except Exception:  # noqa: BLE001 - the gallery is already right; log and move on
                logger.exception("Could not delete gallery file %s of event %s", key, existing["id"])
        return self._media_of(after)

    def _media_of(self, item: dict[str, Any]) -> list[dict[str, Any]]:
        return [media_view(k, self.s3.get_s3_public_url(key=k)) for k in item.get(MEDIA_FIELD) or []]

    def save_lineup(self, event_id: str, account_id: str, entries: list[dict[str, Any]]) -> dict | None:
        """Save a match event's call-up against its competition roster (one transaction with `lineup_saved_at`);
        stats are other fields and survive. Entries carry `lineup_status` (starter | sub | ""). Returns the event
        after it with its rows attached."""
        self.writes.check()
        existing = self.repo.resolve(event_id, account_id)
        if not existing:
            return None
        rows = self._people().save_lineup(existing, entries)
        after = self.repo.get(existing["id"], account_id)
        if after is None:
            return None
        return {**after, ROWS_KEY: rows}

    # ── best-effort side effects ──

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

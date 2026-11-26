"""Participation: ONE row per (event, person), the single stored copy of every per-person fact of a club event (plan
participation-fold-in, section 2). Pure functions only: the rules decide, the repo writes.

A person is a user (`person_id` = the Cognito user id) or a named guest of a competition roster (`guest#<roster
entry id>`; Cognito ids never contain "#"). The row id is `{event_id}#{person_id}`; `user_id` holds the person id
(the `event_index`/`user_index` keys), `guest: true` marks a guest.

What a row holds (absent values are omitted, never None):
  - the sign-up (asistencia / inscripcion): `rsvp` "yes" | "no", `rsvp_at`; absent = never answered;
  - the attendance record: `attended` (True = present, False = "dio aviso"), `late`. A row without `attended` is
    NOT an attendance record and no reader counts it;
  - the call-up the coach decides (convocatoria): `roster_entry_id`, `called_up`, `lineup_status` ("starter",
    "sub", ""), `minutes`;
  - the stats, stored once: `goals`, `assists`, `yellow_card`, `red_card`, `mvp`.

Every change is an `Op` on one row: SET some fields and REMOVE others (created when missing), or delete it.
"""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Iterable

GUEST_PREFIX = "guest#"
ROW_ATTRIBUTES = (
    "id", "account_id", "workspace_id", "event_id", "user_id", "guest", "name", "rsvp", "rsvp_at", "attended", "late",
    "roster_entry_id", "called_up", "lineup_status", "minutes", "goals", "assists", "yellow_card", "red_card", "mvp",
    "created_at", "updated_at",
)
# Recorded after a match: a person holding any of them is match history (a withdrawal keeps the row).
RECORDED_STATS = ("goals", "assists", "yellow_card", "red_card", "mvp", "late")
COUNTERS = ("goals", "assists")
FLAGS = ("attended", "late", "yellow_card", "red_card", "mvp")
PATCH_FIELDS = ("attended", "late", "goals", "assists", "yellow_card", "red_card", "mvp")
CALL_UP_FIELDS = ("roster_entry_id", "called_up", "lineup_status", "minutes")
LINEUP_STATUSES = ("starter", "sub", "")
MAX_COUNT = 99
MAX_MINUTES = 300
MAX_LINEUP_ENTRIES = 99  # one transaction: the entries' rows + the event = at most 100 actions
RSVP_YES, RSVP_NO = "yes", "no"


class ParticipationError(ValueError):
    """A per-person change that breaks a rule (HTTP 400)."""


@dataclass(frozen=True)
class Op:
    """One write on one row: SET `set` and REMOVE `remove` (the row is created when missing), or delete it."""
    set: dict[str, Any] = field(default_factory=dict)
    remove: tuple[str, ...] = ()
    delete: bool = False


# ── identity ──

def person_id(user_id: str | None = None, roster_entry_id: str | None = None) -> str:
    """The person of a row: the user id, else the guest id of the roster entry."""
    if user_id:
        return user_id
    if roster_entry_id:
        return f"{GUEST_PREFIX}{roster_entry_id}"
    raise ParticipationError("A person is a user or a roster entry.")


def participation_id(event_id: str, person: str) -> str:
    return f"{event_id}#{person}"


def is_guest(row: dict[str, Any]) -> bool:
    return row.get("guest") is True or str(row.get("user_id") or "").startswith(GUEST_PREFIX)


def has_attendance(row: dict[str, Any]) -> bool:
    """Whether the row is an attendance record (the only rows readers count)."""
    return row.get("attended") is not None


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError, ArithmeticError):
        return 0


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def _base(event: dict[str, Any], person: str) -> dict[str, Any]:
    """The identity attributes of a new row of `event` (the event's tenant and workspace, immutable)."""
    base = {"account_id": event["account_id"], "event_id": event["id"], "user_id": person}
    if event.get("workspace_id"):
        base["workspace_id"] = event["workspace_id"]
    if person.startswith(GUEST_PREFIX):
        base["guest"] = True
    return base


def _keeps_something(row: dict[str, Any]) -> bool:
    """Whether a row without a call-up still holds a fact: a sign-up "yes" or an attendance record of a user."""
    return not is_guest(row) and (row.get("rsvp") == RSVP_YES or has_attendance(row))


def _follow_attendance(sets: dict[str, Any], roster_entry: dict[str, Any] | None) -> None:
    """D4: "Convocado" follows attendance. When a write sets `attended` on the row of a user rostered in the event's
    competition (the caller passes that roster entry only for a competition match), the call-up follows it."""
    if roster_entry is None or "attended" not in sets:
        return
    sets["called_up"] = bool(sets["attended"])
    sets["roster_entry_id"] = roster_entry["id"]
    if not sets["attended"]:
        sets["lineup_status"] = ""
        sets["minutes"] = 0


# ── sign-up (POST /events/{id}/participate) ──

def rsvp_change(row: dict[str, Any] | None, event: dict[str, Any], user: dict[str, Any], value: bool, now: str,
                roster_entry: dict[str, Any] | None = None) -> Op | None:
    """The change one sign-up answer makes to the user's row (None = nothing changes). D2:

    - yes: `rsvp = "yes"`, `rsvp_at`, the name (kept when the row has one) and, only on an event with details, an
      attendance record `attended = True` when the row has none (an existing record is never reset);
    - no: with recorded stats or `late` -> `rsvp = "no"`, the record is kept (a withdrawal never erases match
      history); else with a call-up -> `rsvp = "no"` and the attendance record goes (the call-up stays); else the
      row is deleted;
    - answering yes twice, or no on a row that holds no answer (never signed up), changes nothing; a withdrawal
      never writes `rsvp` on a row that did not have one.
    """
    user_id, user_name = (user or {}).get("sub"), (user or {}).get("name")
    if not user_id or not user_name:
        raise ParticipationError("User ID and User Name must be provided.")
    if value is True:
        sets: dict[str, Any] = {}
        if row is None or row.get("rsvp") != RSVP_YES:
            sets.update({"rsvp": RSVP_YES, "rsvp_at": now})
        if row is None or not row.get("name"):
            sets["name"] = user_name
        if event.get("has_details") is True and (row is None or not has_attendance(row)):
            sets["attended"] = True
            _follow_attendance(sets, roster_entry)
        if not sets:
            return None
        if row is None:
            sets = {**_base(event, user_id), **sets}
        return Op(set={**sets, "updated_at": now})
    if value is False:
        if row is None or row.get("rsvp") is None:
            return None  # never answered: nothing to withdraw (a withdrawal never writes an answer it did not get)
        answer = {"rsvp": RSVP_NO, "rsvp_at": now} if row.get("rsvp") == RSVP_YES else {}
        if any(row.get(stat) for stat in RECORDED_STATS):
            return Op(set={**answer, "updated_at": now}) if answer else None
        if row.get("roster_entry_id") or row.get("called_up"):
            if not answer and not has_attendance(row):
                return None
            return Op(set={**answer, "updated_at": now}, remove=("attended",) if has_attendance(row) else ())
        return Op(delete=True)
    raise ParticipationError("value must be true or false.")


# ── attendance and stats (PATCH /events/{id}/participations/{person_id}) ──

def parse_patch(body: dict[str, Any]) -> dict[str, Any]:
    """The validated fields of a partial patch: counters 0..99, flags true/false, nothing else."""
    if not isinstance(body, dict) or not body:
        raise ParticipationError("Nothing to change.")
    out: dict[str, Any] = {}
    for name, value in body.items():
        if name in COUNTERS:
            if isinstance(value, bool) or not isinstance(value, (int, Decimal)) or value != int(value):
                raise ParticipationError(f"Invalid integer value for {name}: {value}")
            if not 0 <= int(value) <= MAX_COUNT:
                raise ParticipationError(f"{name} must be between 0 and {MAX_COUNT}")
            out[name] = int(value)
        elif name in FLAGS:
            if not isinstance(value, bool):
                raise ParticipationError(f"Invalid boolean value for {name}: {value}")
            out[name] = value
        else:
            raise ParticipationError(f"Property {name} not found")
    return out


def patch_change(row: dict[str, Any] | None, body: dict[str, Any], roster_entry: dict[str, Any] | None = None, *,
                 now: str, call_up_stat: bool = False) -> Op:
    """Set some attendance/stat fields of one row. A user's row must hold an attendance record; a guest's row must
    be called up (and a guest has no attendance record). Setting `attended` applies the D4 call-up rule.

    `call_up_stat`: a stat recorded on a call-up (the old lineup stat patch): the person must be called up, user or
    guest, and an attendance record is not needed (the stat is stored once, on the row); `attended` is refused."""
    fields = parse_patch(body)
    if row is None:
        raise ParticipationError("Participation not found in this event")
    if call_up_stat:
        if not row.get("called_up"):
            raise ParticipationError("Player is not called up in this match")
        if "attended" in fields:
            raise ParticipationError("Property attended not found")
        return Op(set={**fields, "updated_at": now})
    if is_guest(row):
        if not row.get("called_up"):
            raise ParticipationError("Player is not called up in this match")
        if "attended" in fields:
            raise ParticipationError("A guest has no attendance record")
    elif not has_attendance(row):
        raise ParticipationError("This person has no attendance record in this event")
    sets = dict(fields)
    if not is_guest(row):
        _follow_attendance(sets, roster_entry)
    return Op(set={**sets, "updated_at": now})


# ── call-up (PUT /events/{id}/lineup) and the roster cascades ──

def _clear_call_up(row: dict[str, Any], now: str) -> Op:
    """The call-up of a row goes; a row with nothing else left (a guest, a user who never signed up) is deleted."""
    if not _keeps_something(row):
        return Op(delete=True)
    return Op(set={"updated_at": now}, remove=tuple(f for f in CALL_UP_FIELDS if f in row))


def _status(entry: dict[str, Any]) -> str:
    status = entry.get("lineup_status") or ""
    if status not in LINEUP_STATUSES:
        raise ParticipationError(f"Invalid lineup status '{status}'")
    return status


def _minutes(entry: dict[str, Any]) -> int:
    raw = entry.get("minutes") or 0
    if isinstance(raw, bool) or not isinstance(raw, (int, Decimal)) or raw != int(raw) or not 0 <= raw <= MAX_MINUTES:
        raise ParticipationError(f"minutes must be a whole number between 0 and {MAX_MINUTES}")
    return int(raw)


def lineup_changes(event: dict[str, Any], rows: Iterable[dict[str, Any]], entries: list[dict[str, Any]],
                   roster_by_id: dict[str, dict[str, Any]], now: str) -> list[tuple[str, Op]]:
    """`[(row id, op)]` of one call-up save of a competition match (D4): every sent entry's row gets the call-up
    (created for a guest or a user who never signed up); rows whose roster entry is not sent lose it (a row with
    nothing else left is deleted). Stats are other fields: a save never touches them. `roster_by_id` is the
    competition roster. Unchanged rows are not written."""
    if len(entries) > MAX_LINEUP_ENTRIES:
        raise ParticipationError(f"A lineup has at most {MAX_LINEUP_ENTRIES} entries")
    by_id = {row["id"]: row for row in rows}
    ops: list[tuple[str, Op]] = []
    sent: set[str] = set()
    for entry in entries:
        rid = entry.get("roster_entry_id")
        roster = roster_by_id.get(rid) if rid else None
        if roster is None:
            raise ParticipationError(f"Roster entry {rid} does not belong to this competition")
        if rid in sent:
            raise ParticipationError(f"Roster entry {rid} appears more than once in the lineup")
        sent.add(rid)
        person = person_id(roster.get("user_id"), rid)
        pid = participation_id(event["id"], person)
        target: dict[str, Any] = {"roster_entry_id": rid, "called_up": bool(entry.get("called_up")),
                                  "lineup_status": _status(entry), "minutes": _minutes(entry)}
        if not roster.get("user_id") and roster.get("guest_name"):
            target["name"] = roster["guest_name"]
        row = by_id.get(pid)
        if row is None:
            ops.append((pid, Op(set={**_base(event, person), **target, "updated_at": now})))
            continue
        changed = {k: v for k, v in target.items() if _plain(row.get(k)) != v}
        if changed:
            ops.append((pid, Op(set={**changed, "updated_at": now})))
    for pid, row in sorted(by_id.items()):
        if row.get("roster_entry_id") and row["roster_entry_id"] not in sent:
            ops.append((pid, _clear_call_up(row, now)))
    return ops


def strip_entry_changes(rows: Iterable[dict[str, Any]], roster_entry_id: str, now: str) -> list[tuple[str, Op]]:
    """A roster entry leaves the competition: its rows lose the call-up (guest rows are deleted)."""
    return [(row["id"], _clear_call_up(row, now)) for row in sorted(rows, key=lambda r: r["id"])
            if row.get("roster_entry_id") == roster_entry_id]


def call_up_clear_changes(rows: Iterable[dict[str, Any]], now: str) -> list[tuple[str, Op]]:
    """A match leaves its competition: every call-up of the event goes (guest rows are deleted)."""
    return [(row["id"], _clear_call_up(row, now)) for row in sorted(rows, key=lambda r: r["id"])
            if any(f in row for f in CALL_UP_FIELDS)]


def rename_guest_changes(rows: Iterable[dict[str, Any]], roster_entry_id: str, name: str,
                         now: str) -> list[tuple[str, Op]]:
    """A guest is renamed in the roster: the name on its rows follows."""
    return [(row["id"], Op(set={"name": name, "updated_at": now})) for row in sorted(rows, key=lambda r: r["id"])
            if is_guest(row) and row.get("roster_entry_id") == roster_entry_id and row.get("name") != name]


# ── reads ──

def view(row: dict[str, Any]) -> dict[str, Any]:
    """A row on the wire (snake_case): missing flags are false, counters 0, `rsvp`/`attended` null."""
    guest = is_guest(row)
    person = row.get("user_id")
    out: dict[str, Any] = {
        "id": row.get("id"), "event_id": row.get("event_id"), "person_id": person,
        "user_id": None if guest else person, "guest": guest, "roster_entry_id": row.get("roster_entry_id"),
        "name": row.get("name") or "", "rsvp": row.get("rsvp"),
        "attended": bool(row["attended"]) if has_attendance(row) else None,
        "late": bool(row.get("late")), "called_up": bool(row.get("called_up")),
        "lineup_status": row.get("lineup_status") or "", "minutes": _int(row.get("minutes")),
    }
    for counter in COUNTERS:
        out[counter] = _int(row.get(counter))
    for flag in ("yellow_card", "red_card", "mvp"):
        out[flag] = bool(row.get(flag))
    out["updated_at"] = row.get("updated_at")
    return out


def is_attendance_record(row: dict[str, Any]) -> bool:
    """The rows the readers (analytics, votation, public overview, insights) count: a user's attendance record.
    Sign-up-only, call-up-only and guest rows are not counted (a guest never has an attendance record)."""
    return has_attendance(row) and not is_guest(row) and bool(row.get("user_id")) and bool(row.get("event_id"))


def attendance_by_event(rows: Iterable[dict[str, Any]],
                        event_ids: Iterable[str] | None = None) -> dict[str, dict[str, dict[str, Any]]]:
    """`{event_id: {user_id: row}}` of the attendance records among `rows` (of `event_ids` only, when given), each
    event's records ordered by user id so every reader's result is deterministic."""
    wanted = None if event_ids is None else set(event_ids)
    grouped: dict[str, dict[str, dict[str, Any]]] = {}
    for row in sorted(rows, key=lambda r: (str(r.get("event_id") or ""), str(r.get("user_id") or ""))):
        if is_attendance_record(row) and (wanted is None or row["event_id"] in wanted):
            grouped.setdefault(row["event_id"], {})[row["user_id"]] = row
    return grouped


def summary(rows: Iterable[dict[str, Any]]) -> dict[str, int]:
    """Counts of an event's rows: signed up (`rsvp` yes), attendance records, present, called up."""
    rows = list(rows)
    return {
        "going": sum(1 for r in rows if r.get("rsvp") == RSVP_YES),
        "attended": sum(1 for r in rows if has_attendance(r)),
        "present": sum(1 for r in rows if r.get("attended") is True),
        "called_up": sum(1 for r in rows if r.get("called_up") is True),
    }

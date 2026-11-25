"""The canonical club Event (training, match, other): what the three records of the retired model (calendar event,
event details, club match) held, in ONE record stored in the `ClubEvent` table (docs/NAMING.md). Pure functions only: attributes, the `/events` wire view, the date and
type rules, body validation, the RSVP rules, booker and lineup validation.

Ids (D3, D4): migrated events keep the read-model id (the details id, "cal_<calendar id>", "cm_<match id>"); new events get a
uuid4 hex. `calendar_event_id` and `club_match_id` hold the legacy ids (sparse indexes resolve them). Absent values are
omitted, never stored as None: they key sparse indexes.
"""
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Iterable
from zoneinfo import ZoneInfo

BOGOTA = ZoneInfo("America/Bogota")  # naive dates are club-local
CAL_PREFIX = "cal_"
MATCH_PREFIX = "cm_"

# Every attribute of a stored Event (section 2 of the plan).
EVENT_ATTRIBUTES = (
    "id", "account_id", "workspace_id", "type", "category", "title", "start_at", "end_at", "all_day", "location",
    "description", "color", "participants", "bookers", "scores", "images", "services", "content", "tags", "publish",
    "staff", "opponent", "competition_id", "lineup", "calendar_event_id", "club_match_id", "has_details",
    "created_at", "updated_at", "migrated_at", "migration_digest", "app_written_at",
)
# Stored only: the tenant and the migration/app write markers never leave the API.
INTERNAL_ATTRIBUTES = ("account_id", "migrated_at", "migration_digest", "app_written_at")
# The `/events` wire (D7), snake_case.
WIRE_FIELDS = tuple(a for a in EVENT_ATTRIBUTES if a not in INTERNAL_ATTRIBUTES)
# Index keys: never stored empty (DynamoDB refuses an empty string as a GSI key).
INDEX_KEYS = ("account_id", "workspace_id", "start_at", "competition_id", "calendar_event_id", "club_match_id")
EVENT_TYPES = ("training", "match", "other")


class EventValidationError(ValueError):
    """An event body, RSVP, booker or lineup change that breaks a rule (HTTP 400)."""


# ── dates and type ──

def to_utc_iso(raw: Any) -> str | None:
    """An instant as an ISO-8601 UTC string with whole seconds, from epoch seconds or milliseconds (number, Decimal
    or numeric string), an ISO string (naive = America/Bogota) or a date "YYYY-MM-DD" (midnight America/Bogota).
    None when absent or unreadable."""
    if raw is None or isinstance(raw, bool) or raw == "":
        return None
    try:
        number = float(raw)
        if number > 1e10:
            number /= 1000.0
        return datetime.fromtimestamp(number, tz=timezone.utc).replace(microsecond=0).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    try:
        parsed = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=BOGOTA)
        return parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat()
    except (ValueError, OverflowError):  # unreadable, or an instant that does not exist in UTC (year 1 / 9999)
        return None


# The categories of a club event (owner decision). Stored as these English codes; the web labels them
# Partido, Entrenamiento, Amistoso, Otro. A friendly is a match (opponent, score, optional competition and lineup)
# and every match reader counts it: readers filter by `type`, never by category.
CATEGORIES = ("match", "training", "friendly", "other")
TRAINING_TITLE_PREFIX = "Entrenamiento"


def event_type(category: Any) -> str:
    """`training` is training, `match` and `friendly` are matches; everything else (missing, legacy values) is
    `other`."""
    if category == "training":
        return "training"
    return "match" if category in ("match", "friendly") else "other"


def training_title(start: Any) -> str:
    """The title of a training: always generated, never typed. Exactly the old details name:
    "Entrenamiento <Weekday> <d> de <Month> de <yyyy> - <h:mm AM/PM>" in America/Bogota."""
    instant = to_utc_iso(start)
    if instant is None:
        return TRAINING_TITLE_PREFIX
    from utils.datetime_utils import format_datetime_pretty_es
    return f"{TRAINING_TITLE_PREFIX} {format_datetime_pretty_es(datetime.fromisoformat(instant).astimezone(BOGOTA))}"


def has_details(item: dict[str, Any]) -> bool:
    """Whether the event has details (bookers, results, images): the stored `has_details` marker, never the id.

    The copy sets it when the old group had a details record; every event created on the calendar or as details gets
    it, a competition match created without a calendar entry does not, and putting such a match on the calendar sets
    it (the old code created the details then). The RSVP rule writes bookers only on events that have it, and the
    readers count only those events, as the old code counted only the details records."""
    return item.get("has_details") is True


# ── wire view ──

def _plain(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def public_view(item: dict[str, Any]) -> dict[str, Any]:
    """An Event on the `/events` wire: the D7 fields only (never the tenant, the migration markers or an attribute
    this model does not own), Decimals as numbers. Image keys are presigned by the service, not here."""
    return {f: _plain(item[f]) for f in WIRE_FIELDS if item.get(f) is not None}


# ── create and update bodies ──

_TEXT_FIELDS = ("category", "title", "location", "description", "color", "content", "publish", "opponent",
                "competition_id")
_STR_LIST_FIELDS = ("images", "services", "tags", "staff")
BODY_FIELDS = frozenset(
    _TEXT_FIELDS + _STR_LIST_FIELDS + ("workspace_id", "type", "start_at", "end_at", "all_day", "scores"))
# Removable on update with "" (index keys cannot hold an empty string).
_REMOVABLE_WITH_BLANK = ("competition_id", "end_at")

# Defaults of a new event, as the old builder gave every new event.
SERVICE_BY_GROUP = {"male": "Vittoria Masculino", "female": "Vittoria Femenino"}


def _scores(value: Any) -> dict[str, int]:
    if not isinstance(value, dict) or set(value) - {"home", "away"}:
        raise EventValidationError("scores must be an object with home and away.")
    out = {}
    for side in ("home", "away"):
        raw = value.get(side, 0)
        if isinstance(raw, bool) or not isinstance(raw, (int, Decimal, float)) or raw != int(raw) or raw < 0:
            raise EventValidationError(f"scores.{side} must be a whole number of goals.")
        out[side] = int(raw)
    return out


def _bookers(value: Any) -> dict[str, dict]:
    if not isinstance(value, dict) or not all(isinstance(k, str) and isinstance(v, dict) for k, v in value.items()):
        raise EventValidationError("bookers must map a user id to a booker.")
    return value


def _validate_fields(body: dict[str, Any], *, allow_bookers: bool = False) -> dict[str, Any]:
    """The stored form of the given (non-None) body fields. `bookers` is only accepted for the legacy details body
    (the old details update replaced the whole map); on /events the bookers change through RSVP and the booker patch."""
    unknown = sorted(set(body) - BODY_FIELDS - ({"bookers"} if allow_bookers else set()))
    if unknown:
        raise EventValidationError(f"Unknown event fields: {', '.join(unknown)}.")
    out: dict[str, Any] = {}
    for key, value in body.items():
        if value is None:
            continue
        if key in _TEXT_FIELDS or key == "workspace_id":
            if not isinstance(value, str):
                raise EventValidationError(f"{key} must be a string.")
            out[key] = value
        elif key in _STR_LIST_FIELDS:
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise EventValidationError(f"{key} must be a list of strings.")
            out[key] = list(value)
        elif key in ("start_at", "end_at"):
            if value == "" and key in _REMOVABLE_WITH_BLANK:
                out[key] = ""
                continue
            instant = to_utc_iso(value)
            if instant is None:
                raise EventValidationError(f"{key} must be an ISO-8601 instant or epoch milliseconds.")
            out[key] = instant
        elif key == "all_day":
            if not isinstance(value, bool):
                raise EventValidationError("all_day must be true or false.")
            out[key] = value
        elif key == "scores":
            out[key] = _scores(value)
        elif key == "bookers":
            out[key] = _bookers(value)
        elif key == "type":
            if value not in EVENT_TYPES:
                raise EventValidationError(f"type must be one of {', '.join(EVENT_TYPES)}.")
            out[key] = value
    if "category" in out and out["category"] not in CATEGORIES:
        raise EventValidationError(f"category must be one of {', '.join(CATEGORIES)}.")
    category = out.get("category")
    if "type" in out:
        if "category" not in out:
            out["category"] = out["type"]
        elif event_type(category) != out["type"]:
            raise EventValidationError("type does not match category.")
        del out["type"]
    if "category" in out:
        out["type"] = event_type(out["category"])
    return out


def _check_window(start: str | None, end: str | None) -> None:
    if start and end and end < start:
        raise EventValidationError("end_at cannot be before start_at.")


def _dedup(values: Iterable[str | None]) -> list[str]:
    out: list[str] = []
    for value in values:
        if value and value not in out:
            out.append(value)
    return out


def _service_category(category: Any) -> Any:
    """The category the old builder put in `services`: a friendly is a match there."""
    return "match" if category == "friendly" else category


def details_defaults(event: dict[str, Any]) -> dict[str, Any]:
    """The fields the old builder gave every new details record, for the ones `event` lacks (an event that gets
    details later, such as a competition match put on the calendar, gets what the old code created then)."""
    defaults = {
        "bookers": {}, "scores": {"home": 0, "away": 0}, "images": [], "content": "", "tags": [], "publish": "draft",
        "staff": [], "services": _dedup([SERVICE_BY_GROUP.get(event.get("workspace_id")),
                                         _service_category(event.get("category"))]),
    }
    return {k: v for k, v in defaults.items() if event.get(k) is None}


def new_event(body: dict[str, Any], *, event_id: str, account_id: str, now: str,
              has_details: bool = True, allow_bookers: bool = False) -> dict[str, Any]:
    """A new Event item from a create body. Needs a workspace, a title and a start; fills the defaults every old
    event got (draft, no scores yet, services from the group and category, empty RSVP and booker maps)."""
    fields = _validate_fields(body, allow_bookers=allow_bookers)
    fields["type"] = event_type(fields.get("category"))  # no category: type other, no category stored (as before)
    if fields["type"] == "training":
        fields["title"] = training_title(fields.get("start_at"))  # a typed title is ignored
    for required in ("workspace_id", "title", "start_at"):
        if not fields.get(required):
            raise EventValidationError(f"{required} is required.")
    if fields.get("end_at") == "":
        del fields["end_at"]
    if fields.get("competition_id") == "":
        del fields["competition_id"]
    _check_window(fields["start_at"], fields.get("end_at"))
    category = fields.get("category")
    item: dict[str, Any] = {
        "type": event_type(category),
        "all_day": False,
        "participants": {},
        "bookers": {},
        "scores": {"home": 0, "away": 0},
        "images": [],
        "services": _dedup([SERVICE_BY_GROUP.get(fields["workspace_id"]), _service_category(category)]),
        "content": "",
        "tags": [],
        "publish": "draft",
        "staff": [],
        **fields,
        "id": event_id,
        "account_id": account_id,
        "created_at": now,
        "updated_at": now,
        "app_written_at": now,
        "has_details": has_details,
    }
    return {k: v for k, v in item.items() if v is not None}


def update_fields(body: dict[str, Any], existing: dict[str, Any], *, allow_bookers: bool = False) -> dict[str, Any]:
    """The changes an update body makes to `existing`: {attribute: value}, where None means REMOVE. A None in the
    body leaves the attribute as is (the old PUT semantics); "" removes `end_at` or `competition_id`. The workspace
    of an event never changes."""
    fields = _validate_fields(body, allow_bookers=allow_bookers)
    workspace = fields.pop("workspace_id", None)
    if workspace is not None and workspace != existing.get("workspace_id"):
        raise EventValidationError("An event cannot move to another workspace.")
    if "title" in fields and not fields["title"].strip():
        raise EventValidationError("title cannot be empty.")
    for key in _REMOVABLE_WITH_BLANK:
        if fields.get(key) == "":
            fields[key] = None
    start = fields.get("start_at", existing.get("start_at"))
    end = fields["end_at"] if "end_at" in fields else existing.get("end_at")
    _check_window(start, end)
    stored_category = existing.get("category")
    if "category" not in fields and stored_category is not None and stored_category not in CATEGORIES:
        fields["category"] = "other"  # a legacy value (money, unknown) is normalized by any write
        fields["type"] = "other"
    if event_type(fields.get("category", stored_category)) == "training":
        # The title of a training is generated: a typed one is ignored, and every write sets the generated one
        # when the stored title differs (it follows the start; an event that becomes a training gets it).
        fields.pop("title", None)
        generated = training_title(start)
        if generated != existing.get("title"):
            fields["title"] = generated
    return fields


# ── RSVP (POST /events/{id}/participate; the old CalendarService.participate rules) ──

# Booker fields an admin records after the match. A booker holding any of them is match history.
BOOKER_RECORDED_FIELDS = ("goals", "assists", "yellowCard", "redCard", "mvp", "late")


def booker_has_recorded_data(booker: dict[str, Any] | None) -> bool:
    return any((booker or {}).get(field) for field in BOOKER_RECORDED_FIELDS)


def new_booker(user_id: str, name: str) -> dict[str, Any]:
    """The booker a sign-up creates (exactly the old shape; `avatarUrl` is re-derived by readers)."""
    return {"id": user_id, "name": name, "avatarUrl": None, "guests": 1, "approved": True, "late": False,
            "yellowCard": False, "redCard": False, "mvp": False, "goals": 0, "assists": 0}


MapOp = tuple[str, str, Any]  # (map attribute, key, value); value None = remove the key


def apply_rsvp(item: dict[str, Any], user: dict[str, Any], value: bool) -> list[MapOp]:
    """The map changes of one RSVP, as atomic per-key operations:

    - signing up adds the user to `participants` and, when the event has details, creates his booker once (an
      existing booker is never reset);
    - withdrawing removes him from `participants`, and removes his booker ONLY if nothing was recorded on it
      (goals, assists, cards, mvp, late): a withdrawal never erases match history;
    - signing up twice or withdrawing when not signed up changes nothing.
    """
    user_id, user_name = (user or {}).get("sub"), (user or {}).get("name")
    if not user_id or not user_name:
        raise EventValidationError("User ID and User Name must be provided.")
    participants = item.get("participants") if isinstance(item.get("participants"), dict) else {}
    bookers = item.get("bookers") if isinstance(item.get("bookers"), dict) else {}
    ops: list[MapOp] = []
    if value is True:
        if user_id not in participants:
            ops.append(("participants", user_id, user_name))
        if has_details(item) and user_id not in bookers:
            ops.append(("bookers", user_id, new_booker(user_id, user_name)))
    elif value is False:
        if user_id in participants:
            ops.append(("participants", user_id, None))
        if has_details(item) and user_id in bookers and not booker_has_recorded_data(bookers[user_id]):
            ops.append(("bookers", user_id, None))
    return ops


def apply_map_ops(item: dict[str, Any], ops: Iterable[MapOp]) -> dict[str, Any]:
    """`item` after the map operations (a new dict; the input is not changed)."""
    out = dict(item)
    for map_name, key, value in ops:
        current = dict(out[map_name]) if isinstance(out.get(map_name), dict) else {}
        if value is None:
            current.pop(key, None)
        else:
            current[key] = value
        out[map_name] = current
    return out


# ── booker fields (PATCH /events/{id}/bookers/{user_id}; the old booker patch rules) ──

BOOKER_BOOL_FIELDS = frozenset({"approved", "late", "yellowCard", "redCard", "mvp"})
BOOKER_INT_FIELDS = frozenset({"goals", "assists"})


def _parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y", "t"}
    if isinstance(value, (int, float)):
        return bool(value)
    return False


def booker_field(item: dict[str, Any], user_id: str, name: str, value: Any) -> tuple[str, Any]:
    """Validate one booker field patch; returns (field, parsed value). The booker must exist."""
    bookers = item.get("bookers") if isinstance(item.get("bookers"), dict) else {}
    if user_id not in bookers:
        raise EventValidationError(f"Booker {user_id} not found in event {item.get('id')}")
    if name in BOOKER_BOOL_FIELDS:
        return name, _parse_bool(value)
    if name in BOOKER_INT_FIELDS:
        try:
            return name, int(value)
        except (TypeError, ValueError):
            raise EventValidationError(f"Invalid integer value for {name}: {value}")
    raise EventValidationError(f"Property {name} not found")


# ── lineup (PUT/PATCH /events/{id}/lineup; moved from services/club_tournament_service.py) ──

LINEUP_STATUSES = ("titular", "suplente", "")
# Per-player match stats on a lineup entry. Keys are the wire (camelCase) names used by the PATCH body; values are
# the snake_case names stored on the entry.
LINEUP_STAT_COUNTERS = {"goals": "goals", "assists": "assists"}
LINEUP_STAT_FLAGS = {"mvp": "mvp", "late": "late", "yellowCard": "yellow_card", "redCard": "red_card"}
LINEUP_STAT_KEYS = (*LINEUP_STAT_COUNTERS.values(), *LINEUP_STAT_FLAGS.values())
MAX_STAT_COUNT = 99


def validate_match_date(value: str) -> str:
    """A legacy match date "YYYY-MM-DD"."""
    try:
        date.fromisoformat(value)
    except (TypeError, ValueError):
        raise EventValidationError(f"Invalid match date '{value}', expected YYYY-MM-DD")
    return value


def parse_lineup_stat(name: str, value: str) -> tuple[str, int | bool]:
    """Validate one stat patch. Returns the stored key and the parsed value."""
    if name in LINEUP_STAT_COUNTERS:
        try:
            count = int(str(value).strip())
        except (TypeError, ValueError):
            raise EventValidationError(f"Invalid integer value for {name}: {value}")
        if not 0 <= count <= MAX_STAT_COUNT:
            raise EventValidationError(f"{name} must be between 0 and {MAX_STAT_COUNT}")
        return LINEUP_STAT_COUNTERS[name], count
    if name in LINEUP_STAT_FLAGS:
        flag = str(value).strip().lower()
        if flag not in ("true", "false"):
            raise EventValidationError(f"Invalid boolean value for {name}: {value}")
        return LINEUP_STAT_FLAGS[name], flag == "true"
    raise EventValidationError(f"Property {name} not found")


def validate_lineup(
    entries: list[dict[str, Any]],
    roster_ids: set[str],
    existing_entries: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Check lineup entries against the competition roster and return them normalized. A lineup save never writes
    stats: it carries over whatever the previous lineup stored for the same roster entry, so the call-up editor
    can't wipe or overwrite goals/cards."""
    previous = {e["roster_entry_id"]: e for e in existing_entries or []}
    seen: set[str] = set()
    out = []
    for e in entries:
        rid = e["roster_entry_id"]
        if rid not in roster_ids:
            raise EventValidationError(f"Roster entry {rid} does not belong to this tournament")
        if rid in seen:
            raise EventValidationError(f"Roster entry {rid} appears more than once in the lineup")
        seen.add(rid)
        status = e.get("status") or ""
        if status not in LINEUP_STATUSES:
            raise EventValidationError(f"Invalid lineup status '{status}'")
        entry = {
            "roster_entry_id": rid,
            "called_up": bool(e["called_up"]),
            "status": status,
            "minutes": int(e.get("minutes") or 0),
        }
        entry.update({k: previous[rid][k] for k in LINEUP_STAT_KEYS if rid in previous and k in previous[rid]})
        out.append(entry)
    return out


def lineup_entry_index(item: dict[str, Any], roster_entry_id: str) -> int:
    """The position of a called-up player's entry in the event's lineup (the stat patch writes that index only)."""
    entries = (item.get("lineup") or {}).get("entries", [])
    index = next((i for i, e in enumerate(entries) if e["roster_entry_id"] == roster_entry_id), None)
    if index is None or not entries[index].get("called_up"):
        raise EventValidationError("Player is not called up in this match")
    return index

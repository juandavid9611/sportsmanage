"""Competition: the club's own record of a tournament it plays in (spec 4.2, step 3 of the entity re-architecture).

It is stored in the `ClubTournament` table and its players (RosterEntry) in `ClubRosterEntry`. There is no table
rename and no data move: the ids, the attributes and the `/club-tournaments` routes stay as they are (DynamoDB cannot
rename a table, and the deployed AWS names keep their old names on purpose). This module is the domain name, and the
contract finance (step 4) uses to point a charge, an expense or a budget at a competition: a subject key.

Pure functions only.
"""
from typing import Any

SUBJECT_COMPETITION = "competition"
SUBJECT_EVENT = "event"  # an Event id (core/events.py); step 4 may add more kinds (order, team_fee, manual)
SUBJECT_KINDS = (SUBJECT_COMPETITION, SUBJECT_EVENT)
_SEP = "#"


def subject_key(kind: str, subject_id: str) -> str:
    """`"<kind>#<id>"`: one string, so a single sparse index can find everything that points at a subject."""
    if kind not in SUBJECT_KINDS:
        raise ValueError(f"Unknown subject kind '{kind}'")
    if not isinstance(subject_id, str) or not subject_id.strip():
        raise ValueError("A subject needs an id")
    return f"{kind}{_SEP}{subject_id}"


def parse_subject_key(key: Any) -> tuple[str, str] | None:
    """`(kind, id)` of a subject key, or None when it is not one."""
    if not isinstance(key, str) or _SEP not in key:
        return None
    kind, subject_id = key.split(_SEP, 1)
    if kind not in SUBJECT_KINDS or not subject_id:
        return None
    return kind, subject_id


def competition_subject(competition_id: str) -> str:
    return subject_key(SUBJECT_COMPETITION, competition_id)


def to_competition(item: dict[str, Any]) -> dict[str, Any]:
    """The competition view of a stored ClubTournament row (camelCase, like the club-tournaments API)."""
    return {
        "id": item["id"],
        "workspaceId": item.get("workspace_id"),
        "name": item.get("name"),
        "category": item.get("category", ""),
        "createdAt": item.get("created_at"),
        "subject": competition_subject(item["id"]),
    }

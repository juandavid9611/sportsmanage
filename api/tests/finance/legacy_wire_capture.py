"""Constants and normalisation of the golden capture of the OLD event routes (tests/fixtures/legacy_wire/*.json).

The fixtures were captured from the old CalendarService, TourService and ClubTournamentService (match part) through
their routers, before those were deleted (remove-tour-term R2, Part 3 deleted the capture code with them). What is
left here is what the replay (tests/test_legacy_routes.py) needs to drive the same flow the same way: the fixed
accounts, users and clocks, the fakes of the notifier, users and accounts, and the answer normalisation (presigned
signatures dropped, scan lists sorted by id). The fixtures can no longer be regenerated; they are deleted in R4.
"""
import json
import pathlib
from decimal import Decimal
from typing import Any

from fastapi.encoders import jsonable_encoder

FIXTURES = pathlib.Path(__file__).resolve().parent.parent / "fixtures" / "legacy_wire"

ACC = "acc-golden"
OTHER_ACC = "acc-other"
WS = "ws-golden"
ADMIN = {"sub": "u-admin", "name": "Admin Golden"}
PLAYER_1 = {"sub": "u-player-1", "name": "Jugador Uno"}
PLAYER_2 = {"sub": "u-player-2", "name": "Jugador Dos"}
FIXED_UTC = "2026-11-20T14:00:00+00:00"  # the clocks of the capture (and of the replay)


class _Users:
    def list_users(self, account_id, group=None, include_disabled=False):
        return [{"email": "golden@example.test"}]


class _Notifier:
    def calendar_event_created(self, **kwargs):
        pass


class _Accounts:
    def get(self, account_id):
        return {"id": account_id, "product": "club", "settings": {"timezone": "America/Bogota"}}


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in sorted(value.items())}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, set):
        return sorted(_plain(v) for v in value)
    return value


def _scan(table) -> list[dict[str, Any]]:
    return sorted((_plain(i) for i in table.scan()["Items"]), key=lambda i: i["id"])


def _normalize(path: str, body: Any) -> Any:
    """Scan-ordered lists sorted by id; presigned PUT URLs without their (time-dependent) signature."""
    if isinstance(body, list) and body and all(isinstance(i, dict) and "id" in i for i in body) \
            and (path.startswith("/calendar") or path.startswith("/tours")):
        return sorted(body, key=lambda i: i["id"])
    if isinstance(body, dict) and isinstance(body.get("urls"), dict):
        return {**body, "urls": {k: v.split("?", 1)[0] for k, v in body["urls"].items()}}
    return body


def dumps(content: Any) -> str:
    return json.dumps(jsonable_encoder(content), indent=2, ensure_ascii=False, sort_keys=False) + "\n"

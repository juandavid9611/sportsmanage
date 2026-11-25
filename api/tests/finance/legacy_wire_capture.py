"""Golden capture of the OLD event routes (`/calendar`, `/tours`, `/club-tournaments/{id}/matches*`).

Drives the current routers and services (CalendarService, TourService, ClubTournamentService match part, with the
real DynamoDB repositories on moto, the Participation and lineup mirrors on) through one fixed, representative flow
and records every request and the exact JSON the route answered. The files in `tests/fixtures/legacy_wire/` are the
proof that the legacy adapters of the canonical Event (plan remove-tour-term, R2.5) keep the old web bundle working:
they are captured from the code that the adapters replace, BEFORE it is deleted.

Determinism: ids come from a counter (`uuid4` is patched in the four modules that mint ids), the clocks are fixed,
the S3 presigned PUT URL keeps only its path (the signature changes every second) and list answers that come from a
table scan are sorted by id (scan order is not part of the contract).

Regenerate (only while the old code still exists): `UPDATE_LEGACY_WIRE=1 pytest tests/finance/test_legacy_wire_capture.py`.
"""
import json
import pathlib
from datetime import datetime
from types import SimpleNamespace
from typing import Any
from unittest import mock

from decimal import Decimal

from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

FIXTURES = pathlib.Path(__file__).resolve().parent.parent / "fixtures" / "legacy_wire"

ACC = "acc-golden"
OTHER_ACC = "acc-other"
WS = "ws-golden"
ADMIN = {"sub": "u-admin", "name": "Admin Golden"}
PLAYER_1 = {"sub": "u-player-1", "name": "Jugador Uno"}
PLAYER_2 = {"sub": "u-player-2", "name": "Jugador Dos"}
FIXED_NOW = datetime(2026, 11, 20, 9, 0, 0)            # TourService: datetime.now().isoformat() (naive)
FIXED_UTC = "2026-11-20T14:00:00+00:00"                # ClubTournamentService._now and the mirrors' clocks

# Epoch milliseconds, as the web sends them.
MATCH_START, MATCH_END = 1764000000000, 1764007200000          # 2025-11-24 11:00-13:00 America/Bogota
MATCH_MOVED_START, MATCH_MOVED_END = 1764090000000, 1764097200000
TRAINING_START, TRAINING_END = 1764172800000, 1764178200000
OTHER_START, OTHER_END = 1764259200000, 1764262800000
DETAIL_START, DETAIL_END = 1764345600000, 1764352800000


class _Ids:
    """Deterministic stand-in for uuid4(): `.hex` is "gold" + a zero-padded counter."""

    def __init__(self) -> None:
        self.n = 0

    def __call__(self):
        self.n += 1
        return SimpleNamespace(hex=f"gold{self.n:04d}")


class _FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return FIXED_NOW if tz is None else FIXED_NOW.replace(tzinfo=tz)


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


def _build_app(ctx: dict[str, Any]):
    import auth
    import di
    from api import calendar as calendar_api
    from api import club_tournaments as club_api
    from api import tours as tours_api
    from repositories.calendar_repo_ddb import CalendarRepo
    from repositories.club_match_repo_ddb import ClubMatchRepo
    from repositories.club_roster_repo_ddb import ClubRosterRepo
    from repositories.club_tournament_repo_ddb import ClubTournamentRepo
    from repositories.event_repo_ddb import EventSources
    from repositories.participation_repo_ddb import ParticipationRepo
    from repositories.s3_adapter import S3Adapter
    from repositories.tour_repo_ddb import TourRepo
    from services.calendar_service import CalendarService
    from services.club_tournament_service import ClubTournamentService
    from services.lineup_sync import LineupSync
    from services.participation_sync import ParticipationSync
    from services.tour_service import TourService

    s3 = S3Adapter()
    participation_sync = ParticipationSync(ParticipationRepo(), clock=lambda: FIXED_UTC, alert=lambda **k: None)
    lineup_sync = LineupSync(ParticipationRepo(), EventSources(), ClubRosterRepo(), clock=lambda: FIXED_UTC,
                             alert=lambda **k: None)

    def tour_service():
        return TourService(TourRepo(), s3, _Notifier(), participation_sync=participation_sync)

    def calendar_service():
        return CalendarService(CalendarRepo(), s3, _Notifier(), tour_svc=tour_service(), user_svc=_Users(),
                               club_match_repo=ClubMatchRepo(), account_svc=_Accounts())

    def club_service():
        return ClubTournamentService(ClubTournamentRepo(), ClubRosterRepo(), ClubMatchRepo(),
                                     calendar_repo=CalendarRepo(), lineup_sync=lineup_sync)

    app = FastAPI()
    for module in (calendar_api, tours_api, club_api):
        app.include_router(module.router)
    app.dependency_overrides.update({
        di.get_tour_service: tour_service,
        di.get_calendar_service: calendar_service,
        di.get_calendar_events_shadow: lambda: None,
        di.get_club_tournament_service: club_service,
        di.get_account_service: _Accounts,
        auth.get_current_user: lambda: ctx["user"],
        auth.get_account_id: lambda: ctx["account"],
        auth.get_account_role: lambda: "admin",
        auth.get_workspace_role: lambda: "admin",
    })
    return TestClient(app)


def _normalize(path: str, body: Any) -> Any:
    """Scan-ordered lists sorted by id; presigned PUT URLs without their (time-dependent) signature."""
    if isinstance(body, list) and body and all(isinstance(i, dict) and "id" in i for i in body) \
            and (path.startswith("/calendar") or path.startswith("/tours")):
        return sorted(body, key=lambda i: i["id"])
    if isinstance(body, dict) and isinstance(body.get("urls"), dict):
        return {**body, "urls": {k: v.split("?", 1)[0] for k, v in body["urls"].items()}}
    return body


def capture(resource) -> dict[str, Any]:
    """Run the golden flow on the moto `resource` (the `finance_db` fixture). Returns {file name: content}."""
    from repositories.ddb_session import (calendar_table, club_match_table, club_roster_table,
                                          club_tournament_table, participation_table, tour_table)

    ids = _Ids()
    ctx = {"user": ADMIN, "account": ACC}
    steps: list[dict[str, Any]] = []
    with mock.patch("services.calendar_service.uuid4", ids), mock.patch("builders.tour_builder.uuid4", ids), \
            mock.patch("services.club_tournament_service.uuid4", ids), mock.patch("services.tour_service.uuid4", ids), \
            mock.patch("services.tour_service.datetime", _FixedDatetime), \
            mock.patch("services.club_tournament_service._now", lambda: FIXED_UTC):
        client = _build_app(ctx)

        def call(name: str, method: str, path: str, *, params=None, body=None, user=ADMIN, account=ACC) -> Any:
            ctx["user"], ctx["account"] = user, account
            params = {"workspace_id": WS, **(params or {})} if params is not False else {}
            res = client.request(method, path, params=params, json=body)
            answer = _normalize(path, _plain(res.json()))
            steps.append({"name": name, "request": {"method": method, "path": path, "params": params, "body": body,
                                                    "user": user["sub"], "account": account},
                          "status": res.status_code, "response": answer})
            return answer

        # Competition and roster (not legacy routes: seeded straight into their tables).
        club_tournament_table().put_item(Item={"id": "ct-golden", "account_id": ACC, "workspace_id": WS,
                                               "name": "Liga Golden", "category": "Libre",
                                               "created_at": FIXED_UTC, "updated_at": FIXED_UTC})
        club_roster_table().put_item(Item={"id": "r-user", "account_id": ACC, "workspace_id": WS,
                                           "tournament_id": "ct-golden", "user_id": PLAYER_1["sub"], "number": 9,
                                           "position": "DEL", "created_at": FIXED_UTC, "updated_at": FIXED_UTC})
        club_roster_table().put_item(Item={"id": "r-guest", "account_id": ACC, "workspace_id": WS,
                                           "tournament_id": "ct-golden", "guest_name": "Invitado Golden",
                                           "number": 4, "position": "DEF", "created_at": FIXED_UTC,
                                           "updated_at": FIXED_UTC})
        matches = "/club-tournaments/ct-golden/matches"

        # ── create: a match to link, a lone match, three calendar events (each with its tour), a lone tour ──
        linked = call("match_create_to_link", "POST", matches, body={"date": "2025-11-24", "rival": "Rojos FC"})
        alone = call("match_create_alone", "POST", matches, body={"date": "2025-12-01", "rival": " Azules "})
        cal_match = call("calendar_create_match_linked", "POST", "/calendar", body={
            "id": "ignored", "title": "vs Rojos FC", "category": "match", "start": MATCH_START, "end": MATCH_END,
            "allDay": False, "color": "#00AB55", "description": "Traer peto", "location": "Cancha 1",
            "group": WS, "clubMatchId": linked["id"]})
        cal_training = call("calendar_create_training", "POST", "/calendar", body={
            "id": "ignored", "title": "Entreno", "category": "training", "start": TRAINING_START,
            "end": TRAINING_END, "allDay": False, "description": None, "location": "Sede", "group": WS})
        cal_other = call("calendar_create_other_all_day", "POST", "/calendar", body={
            "id": "ignored", "title": "Reunión de padres", "category": "other", "start": OTHER_START,
            "end": OTHER_END, "allDay": True, "description": "Salón comunal", "group": WS})
        detail = call("tour_create_detail_only", "POST", "/tours", body={
            "name": "Amistoso", "images": [], "publish": "published", "services": ["Amistosos"],
            "available": {"startDate": DETAIL_START, "endDate": DETAIL_END}, "tourGuides": [ADMIN["sub"]],
            "bookers": {}, "content": "<p>Partido amistoso</p>", "tags": ["amistoso"], "location": "Cancha 3",
            "scores": {"home": 0, "away": 0}, "eventType": "match"})
        call("calendar_create_bad_match_link", "POST", "/calendar", body={
            "id": "ignored", "title": "x", "category": "match", "start": MATCH_START, "end": MATCH_END,
            "description": None, "group": WS, "clubMatchId": "no-such-match"})
        match_tour = cal_match["tourId"]
        training_tour = cal_training["tourId"]

        # ── reads after create ──
        call("calendar_list_workspace_after_create", "GET", "/calendar")
        call("calendar_list_account_after_create", "GET", "/calendar", params=False)
        call("tours_list_workspace_after_create", "GET", "/tours")
        call("tours_list_match_after_create", "GET", "/tours", params={"tour_type": "match"})
        call("tours_list_training_after_create", "GET", "/tours", params={"tour_type": "training"})
        call("tour_get_match_after_create", "GET", f"/tours/{match_tour}", params=False)
        call("matches_list_after_create", "GET", matches)

        # ── RSVP and bookers ──
        rsvp = f"/calendar/{cal_match['id']}/participate"
        call("participate_player1_yes", "POST", rsvp, body={"value": True}, user=PLAYER_1)
        call("participate_player1_yes_again", "POST", rsvp, body={"value": True}, user=PLAYER_1)
        call("participate_player2_yes", "POST", rsvp, body={"value": True}, user=PLAYER_2)
        call("participate_player2_no", "POST", rsvp, body={"value": False}, user=PLAYER_2)
        call("participate_training_player2_yes", "POST", f"/calendar/{cal_training['id']}/participate",
             body={"value": True}, user=PLAYER_2)
        call("booker_patch_goals", "PATCH", f"/tours/{match_tour}/bookers/{PLAYER_1['sub']}",
             body={"name": "goals", "value": "2"})
        call("booker_patch_yellow_card", "PATCH", f"/tours/{match_tour}/bookers/{PLAYER_1['sub']}",
             body={"name": "yellowCard", "value": "true"})
        call("participate_player1_no_keeps_booker_with_data", "POST", rsvp, body={"value": False}, user=PLAYER_1)
        call("participate_wrong_workspace", "POST", rsvp, params={"workspace_id": "ws-elsewhere"},
             body={"value": True}, user=PLAYER_2)
        call("participate_unknown_event", "POST", "/calendar/no-such-event/participate", body={"value": True},
             user=PLAYER_2)
        call("tour_get_match_after_rsvp", "GET", f"/tours/{match_tour}", params=False)

        # ── updates ──
        call("calendar_update_match", "PUT", "/calendar", body={
            "id": cal_match["id"], "title": "vs Rojos FC (final)", "category": "match", "start": MATCH_MOVED_START,
            "end": MATCH_MOVED_END, "allDay": False, "color": "#FF5630", "description": "Llegar 30 min antes",
            "location": "Cancha 2", "group": WS})
        call("calendar_update_unknown", "PUT", "/calendar", body={
            "id": "no-such-event", "title": "x", "start": 1, "end": 2, "description": None, "category": None,
            "group": WS})
        call("tour_update_detail", "PUT", f"/tours/{detail['id']}", body={
            "name": "Amistoso 2", "scores": {"home": 3, "away": 1}, "tourGuides": [ADMIN["sub"], "u-coach"]})
        call("tour_update_match_scores", "PUT", f"/tours/{match_tour}", body={"scores": {"home": 2, "away": 1}})
        call("tour_update_wrong_workspace", "PUT", f"/tours/{match_tour}", params={"workspace_id": "ws-elsewhere"},
             body={"name": "x"})
        call("match_update_alone", "PUT", f"{matches}/{alone['id']}", body={"date": "2025-12-02", "rival": "Azules FC"})
        call("match_update_bad_date", "PUT", f"{matches}/{alone['id']}", body={"date": "2025-02-31", "rival": "x"})

        # ── lineup ──
        lineup = f"{matches}/{linked['id']}/lineup"
        call("lineup_save", "PUT", lineup, body={"entries": [
            {"rosterEntryId": "r-user", "calledUp": True, "status": "titular", "minutes": 90},
            {"rosterEntryId": "r-guest", "calledUp": True, "status": "suplente", "minutes": 15}]})
        call("lineup_patch_goals", "PATCH", f"{lineup}/r-user", body={"name": "goals", "value": "1"})
        call("lineup_patch_mvp", "PATCH", f"{lineup}/r-user", body={"name": "mvp", "value": "true"})
        call("lineup_patch_guest_red_card", "PATCH", f"{lineup}/r-guest", body={"name": "redCard", "value": "true"})
        call("lineup_save_again_keeps_stats", "PUT", lineup, body={"entries": [
            {"rosterEntryId": "r-user", "calledUp": True, "status": "titular", "minutes": 80},
            {"rosterEntryId": "r-guest", "calledUp": False, "status": "", "minutes": 0}]})
        call("lineup_patch_not_called_up", "PATCH", f"{lineup}/r-guest", body={"name": "goals", "value": "1"})
        call("lineup_save_unknown_roster_entry", "PUT", lineup, body={"entries": [
            {"rosterEntryId": "r-nobody", "calledUp": True}]})

        # ── images ──
        call("tour_presign_images", "POST", f"/tours/{match_tour}/generate-presigned-urls",
             body=[{"file_name": "foto 1.jpg", "content_type": "image/jpeg"}])
        call("tour_add_images", "POST", f"/tours/{match_tour}/add_images", body=["foto 1.jpg"])

        # ── tenant isolation and missing ids ──
        call("tour_get_other_account", "GET", f"/tours/{match_tour}", params=False, account=OTHER_ACC)
        call("tour_get_unknown", "GET", "/tours/no-such-tour", params=False)
        call("calendar_list_other_account", "GET", "/calendar", account=OTHER_ACC)
        call("matches_list_unknown_competition", "GET", "/club-tournaments/no-such-competition/matches")

        # ── full state before the deletes ──
        call("calendar_list_workspace_final", "GET", "/calendar")
        call("tours_list_workspace_final", "GET", "/tours")
        call("tour_get_match_final", "GET", f"/tours/{match_tour}", params=False)
        call("tour_get_training_final", "GET", f"/tours/{training_tour}", params=False)
        call("tour_get_detail_final", "GET", f"/tours/{detail['id']}", params=False)
        call("matches_list_final", "GET", matches)
        sources = {"calendar": _scan(calendar_table()), "tour": _scan(tour_table()),
                   "club_match": _scan(club_match_table())}
        participation = _scan(participation_table())

        # ── deletes ──
        call("calendar_delete_training_keeps_tour", "DELETE", f"/calendar/{cal_training['id']}")
        call("tour_delete_detail", "DELETE", f"/tours/{detail['id']}")
        call("match_delete_alone", "DELETE", f"{matches}/{alone['id']}")
        call("calendar_delete_other", "DELETE", f"/calendar/{cal_other['id']}")
        call("calendar_list_workspace_after_delete", "GET", "/calendar")
        call("tours_list_workspace_after_delete", "GET", "/tours")
        call("matches_list_after_delete", "GET", matches)
        participation_after_delete = _scan(participation_table())

    return {
        "flow.json": {"account": ACC, "workspace": WS, "steps": steps},
        "stored_sources.json": sources,
        "participation.json": {"before_delete": participation, "after_delete": participation_after_delete},
    }


def dumps(content: Any) -> str:
    return json.dumps(jsonable_encoder(content), indent=2, ensure_ascii=False, sort_keys=False) + "\n"

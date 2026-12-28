"""POST /payment_requests/tournament-match-charges: the created card fines carry subject tournament#<id>."""
import asyncio

from api.payments import TournamentMatchChargesRequest, create_tournament_match_charges
from tests.finance.installments_support import ACC, WS, make_service
from repositories.ddb_session import payment_request_table


class Fake:
    def __init__(self, **methods):
        for name, fn in methods.items():
            setattr(self, name, fn)


class Repo:
    def get(self, *a, **k):
        return None

    def get_by_email(self, email):
        return None


def test_endpoint_fines_carry_the_tournament_subject(finance_db):
    tournament = {"id": "t9", "name": "Copa", "payments_enabled": True, "rules": {"yellow_card_fee": 5000}}
    asyncio.run(create_tournament_match_charges(
        TournamentMatchChargesRequest(tournamentId="t9", matchId="m1"),
        account_id=ACC,
        t_svc=Fake(get_tournament=lambda tid, acc: tournament),
        m_svc=Fake(get_match=lambda mid: {"id": "m1", "tournament_id": "t9", "status": "finished", "date": "2026-11-24"}),
        ev_svc=Fake(list_events=lambda mid: [{"id": "ev1", "type": "yellow_card", "team_id": "tm1"}]),
        team_svc=Fake(get_team=lambda tid: {"id": tid, "name": "Rojos", "contact_email": "c@example.com"}),
        user_svc=Fake(repo=Repo()),
        pr_svc=make_service(),
        account_svc=Fake(get=lambda acc: {"settings": {"default_workspace": WS}}),
        player_svc=Fake(repo=Fake(get=lambda pid: None)),
    ))
    rows = [r for r in payment_request_table().scan()["Items"] if r.get("category") == "tournament_fine"]
    assert len(rows) == 1
    assert rows[0]["reference"] == "ev1"
    assert rows[0]["subject_key"] == "tournament#t9"


class UsersByIdAndEmail:
    """UserRepo contract: raw rows, the name stored as `user_name`."""

    def __init__(self, *rows):
        self.rows = rows

    def get(self, user_id, account_id=None):
        return next((r for r in self.rows if r["id"] == user_id), None)

    def get_by_email(self, email):
        return next((r for r in self.rows if r["email"] == email), None)


def _fine_payer(team, users):
    tournament = {"id": "t9", "name": "Copa", "payments_enabled": True, "rules": {"yellow_card_fee": 5000}}
    asyncio.run(create_tournament_match_charges(
        TournamentMatchChargesRequest(tournamentId="t9", matchId="m1"),
        account_id=ACC,
        t_svc=Fake(get_tournament=lambda tid, acc: tournament),
        m_svc=Fake(get_match=lambda mid: {"id": "m1", "tournament_id": "t9", "status": "finished", "date": "2026-11-24"}),
        ev_svc=Fake(list_events=lambda mid: [{"id": "ev1", "type": "yellow_card", "team_id": "tm1"}]),
        team_svc=Fake(get_team=lambda tid: {"id": tid, "name": "Rojos", **team}),
        user_svc=Fake(repo=users),
        pr_svc=make_service(),
        account_svc=Fake(get=lambda acc: {"settings": {"default_workspace": WS}}),
        player_svc=Fake(repo=Fake(get=lambda pid: None)),
    ))
    rows = [r for r in payment_request_table().scan()["Items"] if r.get("category") == "tournament_fine"]
    assert len(rows) == 1
    return rows[0]["payment_request_to"]


def test_fines_go_to_the_team_owner_by_their_stored_name(finance_db):
    owner = {"id": "own1", "user_name": "Laura Dueña", "email": "laura@example.com"}
    payer = _fine_payer({"owner_user_id": "own1"}, UsersByIdAndEmail(owner))
    assert payer == {"id": "own1", "name": "Laura Dueña", "email": "laura@example.com"}


def test_fines_found_by_contact_email_use_the_users_stored_name(finance_db):
    contact = {"id": "c1", "user_name": "Carlos Contacto", "email": "c@example.com"}
    payer = _fine_payer({"contact_email": "c@example.com"}, UsersByIdAndEmail(contact))
    assert payer == {"id": "c1", "name": "Carlos Contacto", "email": "c@example.com"}


def test_fines_fall_back_to_the_team_name_when_the_user_has_no_name(finance_db):
    owner = {"id": "own1", "email": "laura@example.com"}
    payer = _fine_payer({"owner_user_id": "own1"}, UsersByIdAndEmail(owner))
    assert payer["name"] == "Rojos"

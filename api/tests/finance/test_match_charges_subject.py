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


def test_endpoint_fines_carry_the_tournament_subject(finance_db, monkeypatch):
    monkeypatch.delenv("CHARGE_SUBJECT_WRITES", raising=False)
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

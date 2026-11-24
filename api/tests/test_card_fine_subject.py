from api.tournaments import _create_card_charges


class Rec:
    def __init__(self):
        self.calls = []

    def bulk_create(self, bulk_item, account_id, **kw):
        self.calls.append((bulk_item, account_id, kw))
        return [{"id": "x"}]


class Events:
    def list_events(self, match_id):
        return [{"id": "ev1", "type": "yellow_card", "team_id": "tm1"}]


class Teams:
    def get_team(self, team_id):
        return {"id": team_id, "name": "Rojos", "contact_email": "c@example.com"}


def test_auto_card_fines_carry_the_tournament_subject():
    pr = Rec()
    tournament = {"id": "t9", "name": "Copa", "rules": {"yellow_card_fee": 5000}}
    _create_card_charges({"id": "m1", "date": "2026-11-24"}, tournament, Events(), Teams(), pr, "acc1")
    assert [kw["subject"] for _, _, kw in pr.calls] == [("tournament", "t9")]

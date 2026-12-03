import os
import unittest

os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")

from services.player_card_service import PlayerCardNotFound, PlayerCardService

TOKEN = "tok_" + "a" * 20
NOW = "2026-12-03T15:00:00Z"


class FakeUserRepo:
    def __init__(self, users):
        self.users = users
        self.updates = []

    def get(self, user_id, account_id):
        u = self.users.get(user_id)
        return dict(u) if u else None

    def update(self, user_id, account_id, updates):
        self.updates.append((user_id, updates))
        self.users[user_id].update(updates)

    def set_if_absent(self, user_id, field, value, extra=None):
        user = self.users.get(user_id)
        if user is None or field in user:
            return False
        self.updates.append((user_id, {field: value, **(extra or {})}))
        user.update({field: value, **(extra or {})})
        return True


class FakeMembershipRepo:
    def __init__(self, rows):
        self.rows = rows

    def get_user_account_memberships(self, user_id, account_id):
        return [r for r in self.rows if r["user_id"] == user_id and r["account_id"] == account_id]


class FakeAccountRepo:
    def get(self, account_id):
        if account_id != "club1":
            return None
        return {
            "id": "club1",
            "name": "Club Uno",
            "branding": {"logo_url": "acc/logo.png", "primary_color": "#0A3D91", "secondary_color": None},
            "subscription": {"plan": "pro"},
        }


class FakeWorkspaceRepo:
    def get(self, workspace_id, account_id):
        return {"ws1": {"id": "ws1", "name": "Sub-15", "account_id": "club1"},
                "ws2": {"id": "ws2", "name": "Sub-17", "account_id": "club1"}}.get(workspace_id)


class FakeS3:
    def presign_get_from_explicit_key(self, key, content_type):
        return f"https://signed/{key}"

    def get_s3_public_url(self, key):
        return f"https://public/{key}"


def player(**overrides):
    base = {
        "id": "u1",
        "user_name": "Ana Pérez",
        "email": "ana@example.com",
        "phone_number": "3001234567",
        "identity_card_number": "1012345678",
        "rh": "O+",
        "eps": "Sura",
        "shirt_number": "10",
        "avatar_url": "users/u1/avatar.png",
        "user_status": "active",
        "emergency_contact_name": "Mamá",
        "address": "Calle 1",
    }
    base.update(overrides)
    return base


def membership(ws="ws1", status="active", role="user", user="u1", account="club1"):
    return {"user_id": user, "account_id": account, "workspace_id": ws, "role": role, "status": status}


def service(users=None, rows=None):
    users = users if users is not None else {"u1": player()}
    rows = rows if rows is not None else [membership()]
    repo = FakeUserRepo(users)
    svc = PlayerCardService(
        user_repo=repo,
        membership_repo=FakeMembershipRepo(rows),
        account_repo=FakeAccountRepo(),
        workspace_repo=FakeWorkspaceRepo(),
        s3=FakeS3(),
        token_factory=lambda: TOKEN,
        clock=lambda: NOW,
    )
    return svc, repo


class GetMyCardTests(unittest.TestCase):
    def test_issues_token_once_and_returns_full_card(self):
        svc, repo = service()
        card = svc.get_my_card("u1", "club1")
        self.assertEqual(card["token"], TOKEN)
        self.assertEqual(repo.updates, [("u1", {"card_token_club1": TOKEN, "card_issued_at_club1": NOW})])
        self.assertEqual(card["issuedAt"], NOW)
        self.assertEqual(card["name"], "Ana Pérez")
        self.assertEqual(card["avatarUrl"], "https://signed/users/u1/avatar.png")
        self.assertEqual(card["club"], {"name": "Club Uno", "logoUrl": "https://public/acc/logo.png",
                                        "primaryColor": "#0A3D91", "secondaryColor": None})
        self.assertEqual(card["categories"], [{"id": "ws1", "name": "Sub-15", "role": "user"}])
        self.assertEqual(card["identityCardNumber"], "1012345678")
        self.assertEqual(card["rh"], "O+")
        self.assertTrue(card["active"])

        svc.get_my_card("u1", "club1")
        self.assertEqual(len(repo.updates), 1, "an existing token is reused")

    def test_no_membership_in_account_is_not_found(self):
        svc, _ = service(rows=[membership(account="other")])
        with self.assertRaises(PlayerCardNotFound):
            svc.get_my_card("u1", "club1")

    def test_unknown_user_is_not_found(self):
        svc, _ = service(users={})
        with self.assertRaises(PlayerCardNotFound):
            svc.get_my_card("u1", "club1")

    def test_only_disabled_memberships_marks_card_inactive(self):
        svc, _ = service(rows=[membership(status="disabled")])
        card = svc.get_my_card("u1", "club1")
        self.assertFalse(card["active"])
        self.assertEqual(card["categories"], [])

    def test_zero_shirt_number_is_hidden(self):
        svc, _ = service(users={"u1": player(shirt_number="0")})
        self.assertIsNone(svc.get_my_card("u1", "club1")["shirtNumber"])

    def test_rotate_replaces_token(self):
        svc, repo = service(users={"u1": player(card_token_club1="old_" + "b" * 20)})
        svc._token_factory = lambda: "new_" + "c" * 20
        card = svc.rotate_token("u1", "club1")
        self.assertEqual(card["token"], "new_" + "c" * 20)
        self.assertIsNone(svc.verify("club1", "u1", "old_" + "b" * 20))
        self.assertIsNotNone(svc.verify("club1", "u1", "new_" + "c" * 20), "the new token verifies")


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.svc, _ = service(users={"u1": player(card_token_club1=TOKEN)},
                              rows=[membership("ws1"), membership("ws2", role="coach")])

    def test_valid_token_returns_allowlisted_fields_only(self):
        card = self.svc.verify("club1", "u1", TOKEN)
        self.assertEqual(
            set(card),
            {"userId", "accountId", "name", "avatarUrl", "shirtNumber", "categories", "active",
             "issuedAt", "club", "verifiedAt"},
        )
        self.assertEqual(card["categories"], [{"id": "ws1", "name": "Sub-15"}, {"id": "ws2", "name": "Sub-17"}])
        self.assertEqual(card["verifiedAt"], NOW)
        flat = repr(card)
        for private in ("O+", "Sura", "ana@example.com", "3001234567", "Mamá", "Calle 1", "pro", TOKEN,
                        "5678", "coach"):
            self.assertNotIn(private, flat)

    def test_wrong_token(self):
        self.assertIsNone(self.svc.verify("club1", "u1", "x" * 24))

    def test_user_without_token_never_verifies(self):
        svc, _ = service()
        self.assertIsNone(svc.verify("club1", "u1", TOKEN))

    def test_token_from_another_account(self):
        self.assertIsNone(self.svc.verify("club2", "u1", TOKEN))

    def test_malformed_input(self):
        self.assertIsNone(self.svc.verify("club1", "u1", "short"))
        self.assertIsNone(self.svc.verify("club/1", "u1", TOKEN))
        self.assertIsNone(self.svc.verify("club1", "", TOKEN))

    def test_disabled_member_still_verifies_but_inactive(self):
        svc, _ = service(users={"u1": player(card_token_club1=TOKEN)}, rows=[membership(status="disabled")])
        card = svc.verify("club1", "u1", TOKEN)
        self.assertFalse(card["active"])


class HardeningTests(unittest.TestCase):
    def test_first_issue_race_returns_the_stored_token(self):
        svc, repo = service()
        # Another request stored its token between our read and our conditional write.
        repo.users["u1"]["card_token_club1"] = "winner_" + "w" * 20
        svc._token_factory = lambda: "loser_" + "l" * 20
        self.assertEqual(svc._issue_first_token("u1", "club1"), "winner_" + "w" * 20)
        self.assertEqual(repo.updates, [], "the losing request writes nothing")

    def test_token_is_per_club(self):
        rows = [membership(), membership(account="club2")]
        svc, repo = service(users={"u1": player(card_token_club1=TOKEN)}, rows=rows)
        self.assertIsNotNone(svc.verify("club1", "u1", TOKEN))
        self.assertIsNone(svc.verify("club2", "u1", TOKEN), "a club1 QR does not verify under club2")

    def test_disabled_user_with_active_membership_is_inactive(self):
        svc, _ = service(users={"u1": player(card_token_club1=TOKEN, user_status="disabled")})
        self.assertFalse(svc.verify("club1", "u1", TOKEN)["active"])

    def test_membership_in_a_missing_workspace_is_not_active(self):
        svc, _ = service(users={"u1": player(card_token_club1=TOKEN)}, rows=[membership("gone")])
        card = svc.verify("club1", "u1", TOKEN)
        self.assertEqual((card["active"], card["categories"]), (False, []))

    def test_external_avatar_is_not_public(self):
        svc, _ = service(users={"u1": player(card_token_club1=TOKEN, avatar_url="https://cdn.x/a.png")})
        self.assertIsNone(svc.verify("club1", "u1", TOKEN)["avatarUrl"])
        self.assertEqual(svc.get_my_card("u1", "club1")["avatarUrl"], "https://cdn.x/a.png")

    def test_own_card_keeps_roles(self):
        svc, _ = service(rows=[membership(role="coach")])
        self.assertEqual(svc.get_my_card("u1", "club1")["categories"][0]["role"], "coach")

    def test_invalid_account_header_is_not_found(self):
        svc, _ = service()
        with self.assertRaises(PlayerCardNotFound):
            svc.get_my_card("u1", "club 1")


if __name__ == "__main__":
    unittest.main()

import unittest

from services.club_tournament_service import normalize_roster_identity

# The match, lineup and stat rules moved to core/event_model.py (tests/test_event_model.py).


class TestRosterIdentity(unittest.TestCase):
    def test_user_only(self):
        self.assertEqual(normalize_roster_identity("u1", None), ("u1", None))

    def test_guest_only_is_trimmed(self):
        self.assertEqual(normalize_roster_identity(None, "  Pepe "), (None, "Pepe"))

    def test_blank_strings_count_as_missing(self):
        self.assertEqual(normalize_roster_identity("", "Pepe"), (None, "Pepe"))

    def test_both_is_rejected(self):
        with self.assertRaises(ValueError):
            normalize_roster_identity("u1", "Pepe")

    def test_neither_is_rejected(self):
        with self.assertRaises(ValueError):
            normalize_roster_identity(None, "  ")


if __name__ == "__main__":
    unittest.main()

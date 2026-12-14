import os
import unittest

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")

from api.schemas.users import PutUser
from services.user_service import UserService


def _put_user(**extra):
    return PutUser(
        id="u1", name="Ana", identityCardNumber="123", email="ana@example.com", phoneNumber="300",
        country="Colombia", city="Bogota", address="Calle 1", rh="O+", eps="Sura",
        emergencyContactName="Luis", emergencyContactPhoneNumber="301", emergencyContactRelationship="Padre",
        status="active", **extra,
    )


class PutUserShirtNumberTest(unittest.TestCase):
    """A profile save without a shirt number leaves the stored one alone instead of writing "0"."""

    def _updates(self, item):
        svc = UserService(None, None, None, None, None, None, None)
        return svc._get_needed_updates(item)

    def test_shirt_number_is_optional(self):
        self.assertIsNone(_put_user().shirtNumber)

    def test_missing_shirt_number_is_not_written(self):
        updates = self._updates(_put_user())
        self.assertNotIn("shirt_number", updates)
        self.assertEqual(updates["identity_card_number"], "123")

    def test_sent_shirt_number_is_written(self):
        self.assertEqual(self._updates(_put_user(shirtNumber="10"))["shirt_number"], "10")
        self.assertEqual(self._updates(_put_user(shirtNumber="0"))["shirt_number"], "0")


if __name__ == "__main__":
    unittest.main()

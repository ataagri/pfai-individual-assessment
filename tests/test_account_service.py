"""Tests for AccountService."""

import unittest

from src.account_service import LOCAL_USER_EMAIL, LOCAL_USER_SUB, AccountService
from tests.postgres_test_case import PostgresTestCase


class TestGetOrCreateUser(PostgresTestCase):
    """get_or_create_user() and get_local_user()."""

    def setUp(self):
        super().setUp()
        self.accounts = AccountService(self.connection)

    def test_first_login_creates_user(self):
        user_id = self.accounts.get_or_create_user("sub-a", "a@warwick.ac.uk")
        row = self.connection.execute(
            "SELECT cognito_sub, email, onboarded_at FROM users WHERE user_id = %s", (user_id,)
        ).fetchone()
        # onboarded_at stays empty until the sample-or-upload choice is made (M46).
        self.assertEqual(row, ("sub-a", "a@warwick.ac.uk", None))

    def test_second_login_returns_same_user(self):
        first = self.accounts.get_or_create_user("sub-a", "a@warwick.ac.uk")
        second = self.accounts.get_or_create_user("sub-a", "a@warwick.ac.uk")
        self.assertEqual(first, second)
        self.assertEqual(self.count("SELECT COUNT(*) FROM users"), 1)

    def test_changed_email_is_updated(self):
        user_id = self.accounts.get_or_create_user("sub-a", "a@warwick.ac.uk")
        self.accounts.get_or_create_user("sub-a", "new@live.warwick.ac.uk")
        email = self.connection.execute(
            "SELECT email FROM users WHERE user_id = %s", (user_id,)
        ).fetchone()[0]
        self.assertEqual(email, "new@live.warwick.ac.uk")

    def test_different_subs_are_different_users(self):
        first = self.accounts.get_or_create_user("sub-a", "same@warwick.ac.uk")
        second = self.accounts.get_or_create_user("sub-b", "same@warwick.ac.uk")
        self.assertNotEqual(first, second)

    def test_local_user(self):
        user_id = self.accounts.get_local_user()
        row = self.connection.execute(
            "SELECT cognito_sub, email FROM users WHERE user_id = %s", (user_id,)
        ).fetchone()
        self.assertEqual(row, (LOCAL_USER_SUB, LOCAL_USER_EMAIL))
        self.assertEqual(self.accounts.get_local_user(), user_id)


if __name__ == "__main__":
    unittest.main()

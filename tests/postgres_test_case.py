"""Shared set-up for the tests that need the PostgreSQL test database."""

import os
import unittest

from src.account_service import AccountService
from src.database_manager import DatabaseManager
from src.dataset_manager import DatasetManager

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@unittest.skipUnless(TEST_DATABASE_URL, "TEST_DATABASE_URL is not set: run the tests in Docker")
class PostgresTestCase(unittest.TestCase):
    """Give each test an empty schema inside a transaction that is rolled back afterwards.

    The tables are created inside the transaction too, so every test starts with no
    rows and identity ids counting from 1, and nothing a test writes is ever kept.
    The code under test uses connection.transaction(), which becomes a savepoint inside
    this outer transaction, so its own commits and rollbacks still behave as in the app.
    """

    def setUp(self):
        self.database = DatabaseManager(TEST_DATABASE_URL)
        self.connection = self.database.connect()
        # Cleanups run last-added first: roll back, then close.
        self.addCleanup(self.database.close)
        self.connection.execute("BEGIN")
        self.addCleanup(self.connection.execute, "ROLLBACK")

        # Tables kept from an earlier run would make the ids in the tests wrong.
        existing = self.connection.execute("SELECT to_regclass('baskets')").fetchone()[0]
        if existing is not None:
            self.fail("The test database must have no tables. Use a separate, empty database.")
        self.database.create_tables()

    def make_dataset(self, cognito_sub="test-user"):
        """Create a user (if new) with a new empty dataset and return the dataset_id."""
        user_id = AccountService(self.connection).get_or_create_user(
            cognito_sub, "test@warwick.ac.uk"
        )
        return DatasetManager(self.connection).create_dataset(user_id, "Test data", "sample")

    def count(self, query, params=()):
        """Return the single number a COUNT query gives."""
        return self.connection.execute(query, params).fetchone()[0]

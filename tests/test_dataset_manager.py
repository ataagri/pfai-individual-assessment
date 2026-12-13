"""Tests for DatasetManager."""

import unittest

from src.account_service import AccountService
from src.dataset_manager import DatasetManager
from tests.postgres_test_case import PostgresTestCase


class TestDatasets(PostgresTestCase):
    """create_dataset() and list_datasets()."""

    def setUp(self):
        super().setUp()
        accounts = AccountService(self.connection)
        self.user_a = accounts.get_or_create_user("sub-a", "a@warwick.ac.uk")
        self.user_b = accounts.get_or_create_user("sub-b", "b@warwick.ac.uk")
        self.datasets = DatasetManager(self.connection)

    def test_new_user_has_no_datasets(self):
        self.assertEqual(self.datasets.list_datasets(self.user_a), [])

    def test_create_and_list(self):
        dataset_id = self.datasets.create_dataset(self.user_a, "Sample dataset", "sample")
        self.assertEqual(
            self.datasets.list_datasets(self.user_a), [(dataset_id, "Sample dataset", "sample")]
        )

    def test_listed_oldest_first(self):
        first = self.datasets.create_dataset(self.user_a, "First", "sample")
        second = self.datasets.create_dataset(self.user_a, "Second", "upload")
        ids = [row[0] for row in self.datasets.list_datasets(self.user_a)]
        self.assertEqual(ids, [first, second])

    def test_user_sees_only_own_datasets(self):
        self.datasets.create_dataset(self.user_a, "A's data", "sample")
        self.assertEqual(self.datasets.list_datasets(self.user_b), [])

    def test_unknown_source_refused(self):
        with self.assertRaises(ValueError):
            self.datasets.create_dataset(self.user_a, "Web data", "web")
        self.assertEqual(self.datasets.list_datasets(self.user_a), [])


if __name__ == "__main__":
    unittest.main()

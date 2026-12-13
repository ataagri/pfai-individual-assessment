"""Tests for DatasetManager."""

import unittest
from datetime import datetime

from src.account_service import AccountService
from src.dataset_manager import MAX_DATASETS, DatasetManager
from tests.postgres_test_case import PostgresTestCase
from tests.test_basket_analytics import SAMPLE_ROWS, make_cleaned


class DatasetTestCase(PostgresTestCase):
    """Two users, A and B, with no datasets yet."""

    def setUp(self):
        super().setUp()
        accounts = AccountService(self.connection)
        self.user_a = accounts.get_or_create_user("sub-a", "a@warwick.ac.uk")
        self.user_b = accounts.get_or_create_user("sub-b", "b@warwick.ac.uk")
        self.datasets = DatasetManager(self.database)

    def ids(self, user_id):
        """Return the ids of the user's datasets, oldest first."""
        return [row[0] for row in self.datasets.list_datasets(user_id)]


class TestCreateAndList(DatasetTestCase):
    """create_dataset() and list_datasets()."""

    def test_new_user_has_no_datasets(self):
        self.assertEqual(self.datasets.list_datasets(self.user_a), [])

    def test_create_and_list(self):
        dataset_id = self.datasets.create_dataset(self.user_a, "Sample dataset", "sample")
        [row] = self.datasets.list_datasets(self.user_a)
        self.assertEqual(row[:3], (dataset_id, "Sample dataset", "sample"))
        self.assertIsInstance(row[3], datetime)

    def test_listed_oldest_first(self):
        first = self.datasets.create_dataset(self.user_a, "First", "sample")
        second = self.datasets.create_dataset(self.user_a, "Second", "upload")
        self.assertEqual(self.ids(self.user_a), [first, second])

    def test_user_sees_only_own_datasets(self):
        self.datasets.create_dataset(self.user_a, "A's data", "sample")
        self.assertEqual(self.datasets.list_datasets(self.user_b), [])

    def test_unknown_source_refused(self):
        with self.assertRaises(ValueError):
            self.datasets.create_dataset(self.user_a, "Web data", "web")
        self.assertEqual(self.datasets.list_datasets(self.user_a), [])

    def test_unknown_user_refused(self):
        with self.assertRaises(ValueError):
            self.datasets.create_dataset(999, "Nobody's data", "sample")

    def test_count(self):
        self.datasets.create_dataset(self.user_a, "First", "sample")
        self.datasets.create_dataset(self.user_a, "Second", "upload")
        self.assertEqual(self.datasets.count_datasets(self.user_a), 2)
        self.assertEqual(self.datasets.count_datasets(self.user_b), 0)


class TestLimit(DatasetTestCase):
    """M53: at most MAX_DATASETS per user, checked when a dataset is created."""

    def fill_up(self, user_id):
        for number in range(MAX_DATASETS):
            self.datasets.create_dataset(user_id, f"Dataset {number}", "sample")

    def test_sixth_dataset_refused(self):
        self.fill_up(self.user_a)
        with self.assertRaises(ValueError) as context, \
                self.assertLogs("src.dataset_manager", level="WARNING"):
            self.datasets.create_dataset(self.user_a, "One too many", "upload")
        self.assertIn("Delete one", str(context.exception))
        self.assertEqual(self.datasets.count_datasets(self.user_a), MAX_DATASETS)

    def test_sixth_upload_with_data_refused_and_nothing_stored(self):
        self.fill_up(self.user_a)
        with self.assertRaises(ValueError), self.assertLogs("src.dataset_manager", "WARNING"):
            self.datasets.add_dataset(self.user_a, "One too many", "upload",
                                      make_cleaned(SAMPLE_ROWS))
        self.assertEqual(self.count("SELECT COUNT(*) FROM baskets"), 0)

    def test_limit_is_per_user(self):
        self.fill_up(self.user_a)
        self.datasets.create_dataset(self.user_b, "B's data", "sample")
        self.assertEqual(self.datasets.count_datasets(self.user_b), 1)

    def test_room_again_after_a_delete(self):
        self.fill_up(self.user_a)
        self.datasets.delete_dataset(self.user_a, self.ids(self.user_a)[0])
        self.datasets.create_dataset(self.user_a, "Replacement", "upload")
        self.assertEqual(self.datasets.count_datasets(self.user_a), MAX_DATASETS)


class TestAddDataset(DatasetTestCase):
    """add_dataset() creates and fills a dataset in one transaction."""

    def test_creates_and_fills(self):
        dataset_id, counts = self.datasets.add_dataset(
            self.user_a, "Shop", "upload", make_cleaned(SAMPLE_ROWS)
        )
        self.assertEqual(self.ids(self.user_a), [dataset_id])
        self.assertEqual(counts, {"members": 3, "items": 5, "baskets": 4, "basket_items": 8})
        self.assertEqual(
            self.count("SELECT COUNT(*) FROM baskets WHERE dataset_id = %s", (dataset_id,)), 4
        )

    def test_failed_load_leaves_no_dataset_and_no_onboarding(self):
        with self.assertRaises(ValueError), self.assertLogs("src.database_manager", "ERROR"):
            self.datasets.add_dataset(self.user_a, "Empty", "upload", make_cleaned([]))
        self.assertEqual(self.datasets.list_datasets(self.user_a), [])
        self.assertTrue(AccountService(self.connection).needs_onboarding(self.user_a))


class TestDelete(DatasetTestCase):
    """delete_dataset() removes only the user's own dataset and everything in it."""

    def setUp(self):
        super().setUp()
        self.dataset_a, _counts = self.datasets.add_dataset(
            self.user_a, "A's data", "sample", make_cleaned(SAMPLE_ROWS)
        )
        self.dataset_b, _counts = self.datasets.add_dataset(
            self.user_b, "B's data", "sample", make_cleaned(SAMPLE_ROWS)
        )

    def test_delete_own_dataset_and_its_rows(self):
        with self.assertLogs("src.dataset_manager", level="INFO"):
            self.assertTrue(self.datasets.delete_dataset(self.user_a, self.dataset_a))
        self.assertEqual(self.ids(self.user_a), [])
        ids = (self.dataset_a,)
        self.assertEqual(self.count("SELECT COUNT(*) FROM members WHERE dataset_id = %s", ids), 0)
        self.assertEqual(self.count("SELECT COUNT(*) FROM items WHERE dataset_id = %s", ids), 0)
        self.assertEqual(self.count("SELECT COUNT(*) FROM baskets WHERE dataset_id = %s", ids), 0)
        # B's copy of the same rows is untouched.
        self.assertEqual(self.count("SELECT COUNT(*) FROM basket_items"), 8)

    def test_other_users_dataset_not_deleted(self):
        # M48: A guesses B's dataset_id.
        with self.assertLogs("src.dataset_manager", level="WARNING"):
            self.assertFalse(self.datasets.delete_dataset(self.user_a, self.dataset_b))
        self.assertEqual(self.ids(self.user_b), [self.dataset_b])
        self.assertEqual(
            self.count("SELECT COUNT(*) FROM baskets WHERE dataset_id = %s", (self.dataset_b,)), 4
        )

    def test_unknown_dataset_not_deleted(self):
        with self.assertLogs("src.dataset_manager", level="WARNING"):
            self.assertFalse(self.datasets.delete_dataset(self.user_a, 999))
        self.assertEqual(self.ids(self.user_a), [self.dataset_a])


if __name__ == "__main__":
    unittest.main()

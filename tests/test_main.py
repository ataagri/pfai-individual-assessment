"""Tests for main.py: the local dataset and the wiring of the objects."""

import unittest

from main import build_services, find_local_dataset
from src.account_service import LOCAL_USER_SUB
from tests.postgres_test_case import PostgresTestCase

CONFIG = {
    "raw_csv": "raw.csv",
    "processed_csv": "processed.csv",
    "charts_dir": "charts",
    "exports_dir": "exports",
    "log_file": "activity.log",
    "log_level": "INFO",
    "top_n": 10,
}


class TestFindLocalDataset(PostgresTestCase):
    """The command-line app always opens the local user's first dataset."""

    def test_first_run_creates_local_user_and_sample_dataset(self):
        dataset_id = find_local_dataset(self.database)
        row = self.connection.execute(
            """SELECT u.cognito_sub, d.source FROM datasets d
               JOIN users u ON u.user_id = d.user_id
               WHERE d.dataset_id = %s""",
            (dataset_id,),
        ).fetchone()
        self.assertEqual(row, (LOCAL_USER_SUB, "sample"))

    def test_later_runs_reuse_the_same_dataset(self):
        first = find_local_dataset(self.database)
        second = find_local_dataset(self.database)
        self.assertEqual(first, second)
        self.assertEqual(self.count("SELECT COUNT(*) FROM users"), 1)
        self.assertEqual(self.count("SELECT COUNT(*) FROM datasets"), 1)

    def test_other_users_datasets_are_not_used(self):
        other_dataset = self.make_dataset("someone-else")
        self.assertNotEqual(find_local_dataset(self.database), other_dataset)


class TestBuildServices(PostgresTestCase):
    """build_services passes the right objects and paths into each class."""

    def setUp(self):
        super().setUp()
        self.dataset_id = self.make_dataset()
        self.services = build_services(CONFIG, self.database, self.dataset_id)

    def test_has_every_service_the_menu_needs(self):
        self.assertEqual(
            sorted(self.services),
            ["analytics", "charts", "cleaner", "database", "exporter", "loader", "repository",
             "visualiser"],
        )

    def test_one_shared_connection(self):
        self.assertIs(self.services["repository"].connection, self.database.connection)

    def test_repository_uses_the_dataset(self):
        self.assertEqual(self.services["repository"].dataset_id, self.dataset_id)

    def test_charts_and_analytics_share_one_object(self):
        self.assertIs(self.services["visualiser"].analytics, self.services["analytics"])
        self.assertIs(self.services["charts"].analytics, self.services["analytics"])
        self.assertIs(self.services["analytics"].repository, self.services["repository"])

    def test_paths_come_from_config(self):
        self.assertEqual(self.services["loader"].csv_path, "raw.csv")
        self.assertEqual(self.services["cleaner"].processed_csv, "processed.csv")
        self.assertEqual(self.services["visualiser"].charts_dir, "charts")
        self.assertEqual(self.services["exporter"].exports_dir, "exports")


if __name__ == "__main__":
    unittest.main()

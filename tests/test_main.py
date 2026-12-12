"""Tests for main.build_services, the wiring of the objects."""

import unittest

from main import build_services
from src.database_manager import DatabaseManager

CONFIG = {
    "raw_csv": "raw.csv",
    "processed_csv": "processed.csv",
    "database": ":memory:",
    "charts_dir": "charts",
    "exports_dir": "exports",
    "log_file": "activity.log",
    "log_level": "INFO",
    "top_n": 10,
}


class TestBuildServices(unittest.TestCase):
    """build_services passes the right objects and paths into each class."""

    def setUp(self):
        self.database = DatabaseManager(":memory:")
        self.database.connect()
        self.database.create_tables()
        self.services = build_services(CONFIG, self.database)

    def tearDown(self):
        self.database.close()

    def test_has_every_service_the_menu_needs(self):
        self.assertEqual(
            sorted(self.services),
            ["analytics", "cleaner", "database", "exporter", "loader", "repository", "visualiser"],
        )

    def test_one_shared_connection(self):
        self.assertIs(self.services["repository"].connection, self.database.connection)

    def test_charts_and_analytics_share_one_object(self):
        self.assertIs(self.services["visualiser"].analytics, self.services["analytics"])
        self.assertIs(self.services["analytics"].repository, self.services["repository"])

    def test_paths_come_from_config(self):
        self.assertEqual(self.services["loader"].csv_path, "raw.csv")
        self.assertEqual(self.services["cleaner"].processed_csv, "processed.csv")
        self.assertEqual(self.services["visualiser"].charts_dir, "charts")
        self.assertEqual(self.services["exporter"].exports_dir, "exports")


if __name__ == "__main__":
    unittest.main()

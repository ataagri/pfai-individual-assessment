"""Tests for load_config."""

import json
import os
import tempfile
import unittest

from src.config_loader import REQUIRED_KEYS, load_config


class TestLoadConfig(unittest.TestCase):
    """Check that settings load and that broken files fail with the right error."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.config_path = os.path.join(self.temp_dir.name, "config.json")
        self.valid_config = {
            "raw_csv": "data/raw/test.csv",
            "processed_csv": "data/processed/test.csv",
            "charts_dir": "outputs/charts",
            "exports_dir": "outputs/exports",
            "log_file": "outputs/logs/test.log",
            "log_level": "INFO",
            "top_n": 10,
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_config(self, content):
        """Write raw text to the temporary config file."""
        with open(self.config_path, "w", encoding="utf-8") as config_file:
            config_file.write(content)

    def test_valid_file_returns_all_settings(self):
        self.write_config(json.dumps(self.valid_config))
        config = load_config(self.config_path)
        self.assertEqual(config, self.valid_config)

    def test_missing_file_raises_file_not_found(self):
        with self.assertRaises(FileNotFoundError):
            load_config(self.config_path)

    def test_invalid_json_raises_value_error(self):
        self.write_config("{ this is not json")
        with self.assertRaises(ValueError):
            load_config(self.config_path)

    def test_missing_key_raises_value_error_naming_it(self):
        del self.valid_config["exports_dir"]
        self.write_config(json.dumps(self.valid_config))
        with self.assertRaises(ValueError) as context:
            load_config(self.config_path)
        self.assertIn("exports_dir", str(context.exception))

    def test_json_list_instead_of_object_raises_value_error(self):
        self.write_config(json.dumps(["raw_csv", "exports_dir"]))
        with self.assertRaises(ValueError):
            load_config(self.config_path)

    def test_project_config_file_has_every_required_key(self):
        # Guards the real config.json, which main.py reads at start-up.
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        config = load_config(os.path.join(project_root, "config.json"))
        for key in REQUIRED_KEYS:
            self.assertIn(key, config)

    def test_project_config_file_holds_no_database_address(self):
        # The database URL carries a password, so it must come from DATABASE_URL.
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        config = load_config(os.path.join(project_root, "config.json"))
        self.assertNotIn("database", config)


if __name__ == "__main__":
    unittest.main()

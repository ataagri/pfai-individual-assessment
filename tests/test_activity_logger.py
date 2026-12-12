"""Tests for ActivityLogger."""

import logging
import os
import tempfile
import unittest

from src.activity_logger import ActivityLogger


class TestActivityLogger(unittest.TestCase):
    """Check that messages from any module reach the log file exactly once."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        # A sub-folder that does not exist yet, to test that setup() creates it.
        self.log_file = os.path.join(self.temp_dir.name, "logs", "activity.log")
        self.activity_logger = ActivityLogger(self.log_file, "INFO")

    def tearDown(self):
        self.activity_logger.shutdown()
        self.temp_dir.cleanup()

    def read_log(self):
        """Return the log file's lines."""
        with open(self.log_file, encoding="utf-8") as log:
            return log.readlines()

    def test_setup_creates_missing_folder_and_file(self):
        self.activity_logger.setup()
        self.assertTrue(os.path.isfile(self.log_file))

    def test_message_from_a_module_logger_is_written(self):
        self.activity_logger.setup()
        logging.getLogger("src.data_loader").info("Loaded 5 rows")
        lines = self.read_log()
        self.assertEqual(len(lines), 1)
        self.assertIn("INFO", lines[0])
        self.assertIn("src.data_loader", lines[0])
        self.assertIn("Loaded 5 rows", lines[0])

    def test_errors_are_written(self):
        self.activity_logger.setup()
        logging.getLogger("src.user_interface").error("Invalid menu choice")
        self.assertIn("ERROR", self.read_log()[0])

    def test_messages_below_level_are_not_written(self):
        self.activity_logger.setup()
        logging.getLogger("src.data_loader").debug("Hidden detail")
        self.assertEqual(self.read_log(), [])

    def test_calling_setup_twice_does_not_duplicate_messages(self):
        self.activity_logger.setup()
        self.activity_logger.setup()
        logging.getLogger("src.data_loader").info("Once only")
        self.assertEqual(len(self.read_log()), 1)

    def test_invalid_level_raises_value_error(self):
        bad_logger = ActivityLogger(self.log_file, "LOUD")
        with self.assertRaises(ValueError):
            bad_logger.setup()

    def test_shutdown_without_setup_does_not_fail(self):
        ActivityLogger(self.log_file).shutdown()

    def test_shutdown_stops_writing(self):
        self.activity_logger.setup()
        self.activity_logger.shutdown()
        logging.getLogger("src.data_loader").info("After shutdown")
        self.assertEqual(self.read_log(), [])


if __name__ == "__main__":
    unittest.main()

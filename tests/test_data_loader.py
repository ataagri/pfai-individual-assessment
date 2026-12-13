"""Tests for DataLoader."""

import io
import os
import tempfile
import unittest

from src.data_loader import DataLoader

HEADER = "Member_number,Date,itemDescription\n"


class TestDataLoader(unittest.TestCase):
    """Check that a good file loads and that bad files fail with a clear error."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.csv_path = os.path.join(self.temp_dir.name, "baskets.csv")
        self.loader = DataLoader(self.csv_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_csv(self, content):
        """Write raw text to the temporary CSV file."""
        with open(self.csv_path, "w", encoding="utf-8") as csv_file:
            csv_file.write(content)

    def assert_error_logged(self):
        """Check the failure is written to the log as an ERROR."""
        return self.assertLogs("src.data_loader", level="ERROR")

    def test_valid_file_returns_every_row(self):
        self.write_csv(
            HEADER
            + "1808,21-07-2015,tropical fruit\n"
            + "2552,05-01-2015,whole milk\n"
            + "2552,05-01-2015,whole milk\n"
        )
        data = self.loader.load()
        self.assertEqual(len(data), 3)
        self.assertEqual(list(data.columns), ["Member_number", "Date", "itemDescription"])

    def test_duplicate_rows_are_kept_for_the_cleaner(self):
        self.write_csv(HEADER + "2552,05-01-2015,whole milk\n" * 2)
        data = self.loader.load()
        self.assertEqual(len(data), 2)

    def test_date_is_left_as_text(self):
        # DataCleaner converts dates with an explicit format; the loader must not guess.
        self.write_csv(HEADER + "1808,21-07-2015,tropical fruit\n")
        data = self.loader.load()
        self.assertEqual(data.loc[0, "Date"], "21-07-2015")

    def test_single_row_file_loads(self):
        self.write_csv(HEADER + "1808,21-07-2015,tropical fruit\n")
        data = self.loader.load()
        self.assertEqual(len(data), 1)
        self.assertEqual(data.loc[0, "Member_number"], 1808)

    def test_extra_column_is_allowed(self):
        self.write_csv(
            "Member_number,Date,itemDescription,store\n"
            + "1808,21-07-2015,tropical fruit,north\n"
        )
        data = self.loader.load()
        self.assertIn("store", data.columns)

    def test_missing_file_raises_file_not_found(self):
        with self.assertRaises(FileNotFoundError), self.assert_error_logged():
            self.loader.load()

    def test_empty_file_raises_value_error(self):
        self.write_csv("")
        with self.assertRaises(ValueError), self.assert_error_logged():
            self.loader.load()

    def test_header_only_raises_value_error(self):
        self.write_csv(HEADER)
        with self.assertRaises(ValueError), self.assert_error_logged():
            self.loader.load()

    def test_missing_column_raises_value_error_naming_it(self):
        self.write_csv("Member_number,itemDescription\n1808,tropical fruit\n")
        with self.assertRaises(ValueError) as context, self.assert_error_logged():
            self.loader.load()
        self.assertIn("Date", str(context.exception))

    def test_uploaded_file_object_loads(self):
        # An upload arrives as bytes in memory, not as a path (M47).
        upload = io.BytesIO((HEADER + "1808,21-07-2015,tropical fruit\n").encode("utf-8"))
        data = DataLoader(upload).load()
        self.assertEqual(data.loc[0, "itemDescription"], "tropical fruit")

    def test_number_item_names_are_read_as_text(self):
        # Otherwise DataCleaner's text cleaning fails on a number column.
        self.write_csv(HEADER + "1808,21-07-2015,42\n")
        data = self.loader.load()
        self.assertEqual(data.loc[0, "itemDescription"], "42")

    def test_file_that_is_not_text_raises_value_error(self):
        upload = io.BytesIO(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\xff\xfe\xfd")
        with self.assertRaises(ValueError) as context, self.assert_error_logged():
            DataLoader(upload).load()
        self.assertEqual(str(context.exception), "The file is not a readable CSV file.")

    def test_badly_formed_csv_raises_value_error(self):
        self.write_csv(HEADER + '1808,21-07-2015,"tropical fruit\n')
        with self.assertRaises(ValueError) as context, self.assert_error_logged():
            self.loader.load()
        self.assertEqual(str(context.exception), "The file is not a readable CSV file.")

    def test_wrong_column_name_case_is_reported_missing(self):
        self.write_csv("member_number,Date,itemDescription\n1808,21-07-2015,tropical fruit\n")
        with self.assertRaises(ValueError) as context, self.assert_error_logged():
            self.loader.load()
        self.assertIn("Member_number", str(context.exception))


if __name__ == "__main__":
    unittest.main()

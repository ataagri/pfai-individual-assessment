"""Tests for ReportExporter."""

import csv
import os
import tempfile
import unittest
from datetime import date

from src.basket_repository import RECORD_COLUMNS, BasketRepository
from src.report_exporter import (
    DATE_RANGE_EXPORT_FILE,
    ITEM_EXPORT_FILE,
    MEMBER_EXPORT_FILE,
    ReportExporter,
)

# Only the data is imported: importing a TestCase class would run its tests twice.
from tests.postgres_test_case import PostgresTestCase
from tests.test_basket_analytics import SAMPLE_ROWS, make_cleaned

HEADER = list(RECORD_COLUMNS)

# Two records in RECORD_COLUMNS order, as a search returns them.
RECORDS = [
    (1, 1000, date(2015, 3, 15), "whole milk", 2),
    (1, 1000, date(2015, 3, 15), "bread", 1),
]


def read_csv(path):
    """Return every row of a CSV file as a list of lists of text."""
    with open(path, newline="", encoding="utf-8") as csv_file:
        return list(csv.reader(csv_file))


class ExporterTestCase(unittest.TestCase):
    """Give each test an exporter on a temporary exports folder."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        # A folder that does not exist yet, to check the exporter creates it.
        self.exports_dir = os.path.join(self.temp_dir.name, "exports")
        self.exporter = ReportExporter(self.exports_dir)

    def tearDown(self):
        self.temp_dir.cleanup()


class TestExportRecords(ExporterTestCase):
    """Exporting a list of records."""

    def test_creates_folder_and_returns_path(self):
        path = self.exporter.export_records(RECORDS, MEMBER_EXPORT_FILE)
        self.assertEqual(path, os.path.join(self.exports_dir, MEMBER_EXPORT_FILE))
        self.assertTrue(os.path.isfile(path))

    def test_first_row_is_the_header(self):
        path = self.exporter.export_records(RECORDS, MEMBER_EXPORT_FILE)
        self.assertEqual(read_csv(path)[0], HEADER)

    def test_rows_match_the_records(self):
        path = self.exporter.export_records(RECORDS, MEMBER_EXPORT_FILE)
        self.assertEqual(
            read_csv(path)[1:],
            [
                ["1", "1000", "2015-03-15", "whole milk", "2"],
                ["1", "1000", "2015-03-15", "bread", "1"],
            ],
        )

    def test_one_record(self):
        path = self.exporter.export_records(RECORDS[:1], ITEM_EXPORT_FILE)
        self.assertEqual(len(read_csv(path)), 2)

    def test_name_with_comma_and_quote_stays_one_value(self):
        records = [(5, 2000, date(2015, 4, 2), 'salt, "sea"', 1)]
        path = self.exporter.export_records(records, ITEM_EXPORT_FILE)
        self.assertEqual(read_csv(path)[1][3], 'salt, "sea"')

    def test_no_blank_lines_between_rows(self):
        path = self.exporter.export_records(RECORDS, MEMBER_EXPORT_FILE)
        with open(path, encoding="utf-8") as csv_file:
            lines = csv_file.read().splitlines()
        self.assertEqual(len(lines), 3)

    def test_exporting_again_replaces_the_file(self):
        self.exporter.export_records(RECORDS, MEMBER_EXPORT_FILE)
        path = self.exporter.export_records(RECORDS[:1], MEMBER_EXPORT_FILE)
        self.assertEqual(len(read_csv(path)), 2)
        self.assertEqual(os.listdir(self.exports_dir), [MEMBER_EXPORT_FILE])

    def test_each_filter_has_its_own_file(self):
        for file_name in (MEMBER_EXPORT_FILE, ITEM_EXPORT_FILE, DATE_RANGE_EXPORT_FILE):
            self.exporter.export_records(RECORDS, file_name)
        self.assertEqual(len(os.listdir(self.exports_dir)), 3)

    def test_export_is_logged(self):
        with self.assertLogs("src.report_exporter", level="INFO") as captured:
            self.exporter.export_records(RECORDS, MEMBER_EXPORT_FILE)
        self.assertIn("Exported 2 rows", captured.output[0])
        self.assertIn(MEMBER_EXPORT_FILE, captured.output[0])


class TestEmptyExport(ExporterTestCase):
    """An empty search is refused, and no file is written or replaced."""

    def test_empty_records_refused(self):
        with self.assertRaises(ValueError):
            self.exporter.export_records([], MEMBER_EXPORT_FILE)

    def test_no_folder_created(self):
        with self.assertRaises(ValueError):
            self.exporter.export_records([], MEMBER_EXPORT_FILE)
        self.assertFalse(os.path.exists(self.exports_dir))

    def test_earlier_export_kept(self):
        path = self.exporter.export_records(RECORDS, MEMBER_EXPORT_FILE)
        with self.assertRaises(ValueError):
            self.exporter.export_records([], MEMBER_EXPORT_FILE)
        self.assertEqual(len(read_csv(path)), 3)


class TestWriteCsv(ExporterTestCase):
    """The general CSV writer, with any header."""

    def test_writes_given_header_and_rows(self):
        path = self.exporter.write_csv("items.csv", ("item_name", "purchases"), [("soda", 1)])
        self.assertEqual(read_csv(path), [["item_name", "purchases"], ["soda", "1"]])

    def test_header_only_when_no_rows(self):
        path = self.exporter.write_csv("items.csv", ("item_name", "purchases"), [])
        self.assertEqual(read_csv(path), [["item_name", "purchases"]])


class TestExportSearchResults(PostgresTestCase):
    """Export the real repository searches, so the two classes are tested together."""

    def setUp(self):
        super().setUp()
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.exporter = ReportExporter(os.path.join(temp_dir.name, "exports"))
        dataset_id = self.make_dataset()
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS), dataset_id)
        self.repository = BasketRepository(self.connection, dataset_id)

    def test_member_search(self):
        records = self.repository.find_by_member(1000)
        path = self.exporter.export_records(records, MEMBER_EXPORT_FILE)
        rows = read_csv(path)
        # Member 1000 has 5 records in SAMPLE_ROWS, oldest basket first.
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[1], ["1", "1000", "2015-03-15", "bread", "1"])

    def test_item_search(self):
        records = self.repository.find_by_item("Whole Milk")
        path = self.exporter.export_records(records, ITEM_EXPORT_FILE)
        items = [row[3] for row in read_csv(path)[1:]]
        # The stored name is exported, not the spelling typed by the user.
        self.assertEqual(items, ["whole milk", "whole milk", "whole milk"])

    def test_date_range_search(self):
        records = self.repository.find_by_date_range(date(2015, 4, 1), date(2015, 4, 30))
        path = self.exporter.export_records(records, DATE_RANGE_EXPORT_FILE)
        dates = {row[2] for row in read_csv(path)[1:]}
        self.assertEqual(dates, {"2015-04-02"})

    def test_unknown_member_refused(self):
        records = self.repository.find_by_member(9999)
        with self.assertRaises(ValueError):
            self.exporter.export_records(records, MEMBER_EXPORT_FILE)


if __name__ == "__main__":
    unittest.main()

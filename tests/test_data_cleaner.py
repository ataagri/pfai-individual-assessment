"""Tests for DataCleaner."""

import os
import tempfile
import unittest

import pandas as pd

from src.data_cleaner import LARGEST_MEMBER_NUMBER, DataCleaner


def make_data(rows):
    """Build a raw DataFrame shaped like the CSV from (member, date, item) tuples."""
    return pd.DataFrame(rows, columns=["Member_number", "Date", "itemDescription"])


class TestCheckQuality(unittest.TestCase):
    """check_quality() counts each kind of problem and changes nothing."""

    def setUp(self):
        self.cleaner = DataCleaner("unused.csv")

    def test_clean_data_reports_no_problems(self):
        data = make_data([(1808, "21-07-2015", "tropical fruit"), (2552, "05-01-2015", "whole milk")])
        report = self.cleaner.check_quality(data)
        self.assertEqual(report["rows"], 2)
        self.assertEqual(report["missing_value_rows"], 0)
        self.assertEqual(report["duplicate_rows"], 0)
        self.assertEqual(report["invalid_dates"], 0)
        self.assertEqual(report["inconsistent_item_names"], 0)
        self.assertEqual(report["unique_items_after_standardising"], 2)

    def test_counts_missing_values(self):
        data = make_data([(1808, "21-07-2015", None), (2552, None, "whole milk")])
        self.assertEqual(self.cleaner.check_quality(data)["missing_value_rows"], 2)

    def test_counts_duplicate_rows(self):
        data = make_data([(2552, "05-01-2015", "whole milk")] * 3)
        self.assertEqual(self.cleaner.check_quality(data)["duplicate_rows"], 2)

    def test_counts_invalid_dates_but_not_missing_ones(self):
        data = make_data(
            [
                (1, "31-02-2015", "soda"),  # no 31 February
                (2, "2015-07-21", "soda"),  # wrong format
                (3, None, "soda"),  # missing, counted elsewhere
            ]
        )
        self.assertEqual(self.cleaner.check_quality(data)["invalid_dates"], 2)

    def test_counts_inconsistent_item_names(self):
        data = make_data(
            [(1, "01-01-2015", "whole milk"), (2, "01-01-2015", "Whole Milk "), (3, "01-01-2015", "UHT-milk")]
        )
        report = self.cleaner.check_quality(data)
        self.assertEqual(report["inconsistent_item_names"], 2)
        self.assertEqual(report["unique_items_after_standardising"], 2)

    def test_input_is_not_changed(self):
        data = make_data([(1808, "21-07-2015", " Soda ")])
        self.cleaner.check_quality(data)
        self.assertEqual(data.loc[0, "Date"], "21-07-2015")
        self.assertEqual(data.loc[0, "itemDescription"], " Soda ")


class TestClean(unittest.TestCase):
    """clean() returns one row per basket item with a quantity and a basket id."""

    def setUp(self):
        self.cleaner = DataCleaner("unused.csv")

    def test_output_columns(self):
        cleaned = self.cleaner.clean(make_data([(1808, "21-07-2015", "soda")]))
        self.assertEqual(
            list(cleaned.columns), ["basket_id", "member_id", "basket_date", "item_name", "quantity"]
        )

    def test_single_row(self):
        cleaned = self.cleaner.clean(make_data([(1808, "21-07-2015", "soda")]))
        self.assertEqual(len(cleaned), 1)
        self.assertEqual(cleaned.loc[0, "basket_id"], 1)
        self.assertEqual(cleaned.loc[0, "quantity"], 1)

    def test_date_is_read_day_first(self):
        cleaned = self.cleaner.clean(make_data([(2552, "05-01-2015", "whole milk")]))
        self.assertEqual(cleaned.loc[0, "basket_date"], pd.Timestamp(2015, 1, 5))

    def test_duplicate_rows_become_quantity(self):
        data = make_data([(2552, "05-01-2015", "whole milk")] * 3 + [(2552, "05-01-2015", "soda")])
        cleaned = self.cleaner.clean(data)
        milk = cleaned[cleaned["item_name"] == "whole milk"]
        self.assertEqual(len(cleaned), 2)
        self.assertEqual(milk["quantity"].tolist(), [3])
        # Every original purchase is still accounted for.
        self.assertEqual(cleaned["quantity"].sum(), len(data))

    def test_inconsistent_names_are_merged(self):
        data = make_data([(1, "01-01-2015", "whole milk"), (1, "01-01-2015", " Whole Milk")])
        cleaned = self.cleaner.clean(data)
        self.assertEqual(cleaned["item_name"].tolist(), ["whole milk"])
        self.assertEqual(cleaned["quantity"].tolist(), [2])

    def test_same_member_and_date_share_a_basket_id(self):
        data = make_data(
            [
                (1808, "21-07-2015", "soda"),
                (1808, "21-07-2015", "rolls/buns"),
                (1808, "22-07-2015", "soda"),
                (1000, "21-07-2015", "soda"),
            ]
        )
        cleaned = self.cleaner.clean(data)
        same_basket = cleaned[(cleaned["member_id"] == 1808) & (cleaned["basket_date"] == pd.Timestamp(2015, 7, 21))]
        self.assertEqual(same_basket["basket_id"].nunique(), 1)
        self.assertEqual(sorted(cleaned["basket_id"].unique()), [1, 2, 3])

    def test_rows_with_missing_values_are_dropped_and_logged(self):
        data = make_data([(1808, "21-07-2015", "soda"), (None, "21-07-2015", "soda")])
        with self.assertLogs("src.data_cleaner", level="WARNING"):
            cleaned = self.cleaner.clean(data)
        self.assertEqual(len(cleaned), 1)
        # The empty cell must not leave member ids as decimals such as 1808.0.
        self.assertTrue(pd.api.types.is_integer_dtype(cleaned["member_id"]))

    def test_rows_with_invalid_dates_are_dropped_and_logged(self):
        data = make_data([(1808, "21-07-2015", "soda"), (1808, "31-02-2015", "soda")])
        with self.assertLogs("src.data_cleaner", level="WARNING"):
            cleaned = self.cleaner.clean(data)
        self.assertEqual(len(cleaned), 1)

    def test_input_is_not_changed(self):
        data = make_data([(1808, "21-07-2015", " Soda ")] * 2)
        self.cleaner.clean(data)
        self.assertEqual(len(data), 2)
        self.assertEqual(data.loc[0, "Date"], "21-07-2015")
        self.assertEqual(data.loc[0, "itemDescription"], " Soda ")

    def test_no_valid_rows_raises_value_error(self):
        data = make_data([(1808, "not a date", "soda"), (None, "21-07-2015", "soda")])
        with self.assertRaises(ValueError), self.assertLogs("src.data_cleaner", level="ERROR"):
            self.cleaner.clean(data)

    def test_empty_data_raises_value_error(self):
        with self.assertRaises(ValueError), self.assertLogs("src.data_cleaner", level="ERROR"):
            self.cleaner.clean(make_data([]))

    def test_member_numbers_read_as_text_are_accepted(self):
        cleaned = self.cleaner.clean(make_data([("1808", "21-07-2015", "soda")]))
        self.assertEqual(cleaned.loc[0, "member_id"], 1808)

    def test_largest_member_number_is_accepted(self):
        cleaned = self.cleaner.clean(make_data([(LARGEST_MEMBER_NUMBER, "21-07-2015", "soda")]))
        self.assertEqual(cleaned.loc[0, "member_id"], LARGEST_MEMBER_NUMBER)

    def test_invalid_member_numbers_refuse_the_data(self):
        # An uploaded file (M47): each would be lost, cut to a wrong member or fail later.
        for member in (1.5, "abc", 0, -3, LARGEST_MEMBER_NUMBER + 1):
            data = make_data([(1808, "21-07-2015", "soda"), (member, "22-07-2015", "eggs")])
            with self.subTest(member=member), self.assertRaises(ValueError) as context, \
                    self.assertLogs("src.data_cleaner", level="ERROR"):
                self.cleaner.clean(data)
            self.assertIn("1 rows have a member number", str(context.exception))


class TestSave(unittest.TestCase):
    """save() writes the cleaned data where config.json says."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        # A folder that does not exist yet, to check save() creates it.
        self.csv_path = os.path.join(self.temp_dir.name, "processed", "cleaned.csv")
        self.cleaner = DataCleaner(self.csv_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_save_writes_file_with_iso_dates(self):
        cleaned = self.cleaner.clean(make_data([(1808, "21-07-2015", "soda")] * 2))
        saved_path = self.cleaner.save(cleaned)
        self.assertEqual(saved_path, self.csv_path)

        saved = pd.read_csv(self.csv_path)
        self.assertEqual(list(saved.columns), list(cleaned.columns))
        self.assertEqual(saved.loc[0, "basket_date"], "2015-07-21")
        self.assertEqual(saved.loc[0, "quantity"], 2)


if __name__ == "__main__":
    unittest.main()

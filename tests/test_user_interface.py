"""Tests for UserInterface."""

import os
import tempfile
import unittest
from datetime import date

from src.basket_analytics import BasketAnalytics
from src.basket_repository import BasketRepository
from src.data_cleaner import DataCleaner
from src.data_loader import DataLoader
from src.item_graph import ItemGraph
from src.report_exporter import COMBINED_EXPORT_FILE, MEMBER_EXPORT_FILE, ReportExporter
from src.user_interface import UserInterface
from src.visualisation_service import VisualisationService

# Only the data is imported: importing a TestCase class would run its tests twice.
from tests.postgres_test_case import PostgresTestCase
from tests.test_basket_analytics import SAMPLE_ROWS, make_cleaned

# A raw CSV in the dataset's own format, for the load tests. Two members, three
# baskets; the repeated bread row becomes quantity 2.
RAW_CSV = """Member_number,Date,itemDescription
1000,15-03-2015,whole milk
1000,15-03-2015,bread
1000,15-03-2015,bread
1808,02-04-2015,whole milk
1808,02-04-2015,eggs
1000,20-03-2015,soda
"""


class FakeConsole:
    """Stand in for the keyboard and screen: prepared answers in, printed lines out."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.lines = []

    def input(self, prompt):
        """Return the next prepared answer; like the real input(), EOFError when none."""
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)

    def print(self, text):
        self.lines.append(text)

    def output(self):
        """Return everything printed, as one text, for assertIn checks."""
        return "\n".join(self.lines)


class InterfaceTestCase(PostgresTestCase):
    """Load SAMPLE_ROWS into a new dataset and wire up every service.

    Sample baskets: 1 = member 1000 on 15-03-2015 (whole milk x2, bread, butter),
    2 = 1000 on 20-03-2015 (whole milk, bread), 3 = 1808 on 02-04-2015 (whole milk,
    eggs), 4 = 2000 on 02-04-2015 (soda).
    """

    def setUp(self):
        super().setUp()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.csv_path = os.path.join(self.temp_dir.name, "raw.csv")
        self.processed_path = os.path.join(self.temp_dir.name, "processed", "clean.csv")
        self.charts_dir = os.path.join(self.temp_dir.name, "charts")
        self.exports_dir = os.path.join(self.temp_dir.name, "exports")

        self.dataset_id = self.make_dataset()
        self.load_sample_rows()
        self.repository = BasketRepository(self.connection, self.dataset_id)
        self.analytics = BasketAnalytics(self.repository, ItemGraph())

    def load_sample_rows(self):
        """Fill the database; EmptyInterfaceTestCase leaves it empty instead."""
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS), self.dataset_id)

    def tearDown(self):
        self.temp_dir.cleanup()

    def make_ui(self, answers):
        """Return a UserInterface that reads the given answers, and its console."""
        console = FakeConsole(answers)
        services = {
            "loader": DataLoader(self.csv_path),
            "cleaner": DataCleaner(self.processed_path),
            "database": self.database,
            "repository": self.repository,
            "analytics": self.analytics,
            "visualiser": VisualisationService(self.analytics, self.charts_dir),
            "exporter": ReportExporter(self.exports_dir),
        }
        ui = UserInterface(services, 3, console.input, console.print)
        return ui, console

    def write_raw_csv(self):
        with open(self.csv_path, "w", encoding="utf-8") as csv_file:
            csv_file.write(RAW_CSV)


class EmptyInterfaceTestCase(InterfaceTestCase):
    """The same services on an empty dataset."""

    def load_sample_rows(self):
        pass


class TestInputChecks(InterfaceTestCase):
    """M25: a value in the wrong format is asked for again, never a crash."""

    def test_choose_option_asks_again_until_valid(self):
        ui, console = self.make_ui(["9", "abc", "", "1"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            choice = ui.choose_option("Menu", {"1": ("One", None), "0": ("Back", None)})
        self.assertEqual(choice, "1")
        self.assertEqual(console.lines.count("Please type one of the numbers shown."), 3)

    def test_choose_option_shows_every_label(self):
        ui, console = self.make_ui(["0"])
        ui.choose_option("Menu", {"1": ("One", None), "0": ("Back", None)})
        self.assertIn("  1. One", console.lines)
        self.assertIn("  0. Back", console.lines)

    def test_ask_int_refuses_text_and_decimals(self):
        ui, console = self.make_ui(["abc", "2.5", "7"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            self.assertEqual(ui.ask_int("Number: ", 1), 7)
        self.assertEqual(console.lines.count("Please type a whole number, for example 12."), 2)

    def test_optional_int_empty_answer_skips(self):
        ui, _console = self.make_ui([""])
        self.assertIsNone(ui.ask_optional_int("Number: ", 1))

    def test_optional_int_still_checks_typed_numbers(self):
        ui, console = self.make_ui(["abc", "0", "5"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            self.assertEqual(ui.ask_optional_int("Number: ", 1, 10), 5)
        self.assertIn("Please type a whole number, for example 12.", console.lines)
        self.assertIn("Please type a number from 1 to 10.", console.lines)

    def test_optional_date_empty_answer_skips(self):
        ui, console = self.make_ui(["31-02-2015", ""])
        with self.assertLogs("src.user_interface", level="WARNING"):
            self.assertIsNone(ui.ask_optional_date("Date: "))
        self.assertIn("Please type a real date as DD-MM-YYYY, for example 21-07-2015.",
                      console.lines)

    def test_optional_limits_ask_again_when_largest_is_below_smallest(self):
        ui, console = self.make_ui(["3", "2", "4"])
        self.assertEqual(ui.ask_optional_limits("basket size", 100), (3, 4))
        self.assertIn("The largest basket size must not be below the smallest.", console.lines)

    def test_optional_limits_can_skip_both(self):
        ui, _console = self.make_ui(["", ""])
        self.assertEqual(ui.ask_optional_limits("basket size", 100), (None, None))

    def test_ask_int_refuses_below_minimum(self):
        ui, console = self.make_ui(["0", "-3", "1"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            self.assertEqual(ui.ask_int("Number: ", 1), 1)
        self.assertEqual(console.lines.count("Please type a number of at least 1."), 2)

    def test_ask_int_refuses_above_maximum(self):
        ui, console = self.make_ui(["101", "100"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            self.assertEqual(ui.ask_int("Number: ", 1, 100), 100)
        self.assertIn("Please type a number from 1 to 100.", console.lines)

    def test_member_number_too_large_for_database_asked_again(self):
        # 2147483648 does not fit PostgreSQL's INTEGER: adding a basket for it raised
        # NumericValueOutOfRange, which is not a ValueError, so the menu crashed.
        answers = ["2147483648", "3000", "01-05-2015", "eggs", "1", ""]
        ui, console = self.make_ui(answers)
        with self.assertLogs("src.user_interface", level="WARNING"):
            ui.add_basket()
        self.assertIn("Please type a number from 1 to 2147483647.", console.lines)
        self.assertIn("Added basket 5:", console.lines)

    def test_huge_quantity_asked_again(self):
        ui, console = self.make_ui(["1", "eggs", "1001", "2"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            ui.add_item_to_basket()
        self.assertIn("Please type a number from 1 to 1000.", console.lines)
        self.assertIn("Added 2 x eggs to basket 1.", console.lines)

    def test_ask_date_refuses_wrong_format_and_impossible_date(self):
        ui, console = self.make_ui(["2015-07-21", "31-02-2015", "today", "21-07-2015"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            self.assertEqual(ui.ask_date("Date: "), date(2015, 7, 21))
        self.assertEqual(len([line for line in console.lines if "DD-MM-YYYY" in line]), 3)

    def test_ask_date_reads_day_first(self):
        ui, _console = self.make_ui(["05-01-2015"])
        self.assertEqual(ui.ask_date("Date: "), date(2015, 1, 5))

    def test_ask_text_refuses_empty_line(self):
        ui, console = self.make_ui(["", "bread"])
        self.assertEqual(ui.ask_text("Item: "), "bread")
        self.assertIn("Please type a value.", console.lines)

    def test_ask_yes_no(self):
        ui, console = self.make_ui(["maybe", "Y", "n"])
        self.assertTrue(ui.ask_yes_no("Sure? "))
        self.assertFalse(ui.ask_yes_no("Sure? "))
        self.assertIn("Please type y or n.", console.lines)



class TestMainLoop(InterfaceTestCase):
    """Starting, choosing, refused values and ending the program."""

    def test_exit_says_goodbye(self):
        ui, console = self.make_ui(["0"])
        ui.run()
        self.assertEqual(console.lines[-1], "Goodbye.")

    def test_end_of_input_ends_cleanly(self):
        ui, console = self.make_ui([])
        ui.run()
        self.assertEqual(console.lines[-1], "Goodbye.")

    def test_ctrl_c_ends_cleanly(self):
        ui, console = self.make_ui([])

        def press_ctrl_c(prompt):
            raise KeyboardInterrupt

        ui.input_function = press_ctrl_c
        ui.run()
        self.assertEqual(console.lines[-1], "Goodbye.")

    def test_invalid_choice_then_exit(self):
        ui, console = self.make_ui(["12", "0"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            ui.run()
        self.assertIn("Please type one of the numbers shown.", console.lines)

    def test_refused_value_is_reported_and_menu_continues(self):
        # Main menu 6 (item graph), 2 (also bought), an unknown item, then exit.
        ui, console = self.make_ui(["6", "2", "caviar", "0"])
        with self.assertLogs("src.user_interface", level="WARNING") as logs:
            ui.run()
        self.assertIn("Not done: Unknown item: caviar", console.lines)
        self.assertEqual(console.lines[-1], "Goodbye.")
        self.assertIn("refused", logs.output[0])

    def test_menu_choice_is_logged(self):
        ui, _console = self.make_ui(["5", "1", "0"])
        with self.assertLogs("src.user_interface", level="INFO") as logs:
            ui.run()
        self.assertTrue(any("Menu choice: Statistics" in line for line in logs.output))
        self.assertTrue(any("Menu choice: Dataset totals" in line for line in logs.output))

    def test_submenu_back_returns_to_main_menu(self):
        ui, console = self.make_ui(["4", "0", "0"])
        ui.run()
        self.assertEqual(console.lines.count("Main menu"), 2)


class TestLoadData(EmptyInterfaceTestCase):
    """Menu option 1, and the automatic load on an empty database."""

    def test_empty_database_is_loaded_at_start(self):
        self.write_raw_csv()
        ui, console = self.make_ui(["0"])
        ui.run()
        self.assertIn("The database is empty, so the dataset is loaded first.", console.lines)
        self.assertEqual(self.repository.get_totals()["baskets"], 3)

    def test_load_shows_quality_report_and_counts(self):
        self.write_raw_csv()
        ui, console = self.make_ui([])
        ui.load_data()
        self.assertIn("Data quality check of 6 rows:", console.lines)
        self.assertIn("  Repeated rows:             1 (kept as quantity)", console.lines)
        self.assertIn(
            "Database loaded: 2 members, 4 items, 3 baskets, 5 basket items.", console.lines
        )

    def test_load_saves_cleaned_csv(self):
        self.write_raw_csv()
        ui, _console = self.make_ui([])
        ui.load_data()
        self.assertTrue(os.path.isfile(self.processed_path))

    def test_load_rebuilds_graph(self):
        self.write_raw_csv()
        ui, _console = self.make_ui([])
        ui.load_data()
        related = self.analytics.also_bought("eggs", 3)
        self.assertEqual([row[:3] for row in related], [("whole milk", 1, 100.0)])

    def test_missing_csv_is_reported(self):
        ui, console = self.make_ui([])
        with self.assertLogs("src.data_loader", level="ERROR"):
            ui.load_data()
        self.assertIn(
            "The dataset file was not found. Check 'raw_csv' in config.json.", console.lines
        )
        self.assertEqual(self.repository.get_totals()["baskets"], 0)


class TestReload(InterfaceTestCase):
    """Reloading asks first, because it replaces every change."""

    def test_answer_no_keeps_the_database(self):
        ui, console = self.make_ui(["n"])
        ui.confirm_and_load_data()
        self.assertIn("Nothing was changed.", console.lines)
        self.assertEqual(self.repository.get_totals()["baskets"], 4)

    def test_answer_yes_replaces_the_database(self):
        self.write_raw_csv()
        ui, _console = self.make_ui(["y"])
        ui.confirm_and_load_data()
        self.assertEqual(self.repository.get_totals()["baskets"], 3)

    def test_missing_csv_keeps_old_data(self):
        ui, _console = self.make_ui(["y"])
        with self.assertLogs("src.data_loader", level="ERROR"):
            ui.confirm_and_load_data()
        self.assertEqual(self.repository.get_totals()["baskets"], 4)


class TestViewAndSearch(InterfaceTestCase):
    """Menu options 2 and 3: viewing, searching and filtering records."""

    def test_view_records_shows_the_number_asked_for(self):
        ui, console = self.make_ui(["101", "3"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            ui.view_records()
        self.assertIn("Please type a number from 1 to 100.", console.lines)
        # Header plus three rows, after the re-ask message.
        self.assertEqual(len(console.lines), 5)
        self.assertIn("basket_id", console.lines[1])

    def test_search_by_member_shows_records_and_summary(self):
        ui, console = self.make_ui(["1", "1000"])
        ui.search_records()
        self.assertIn(
            "Found 5 records. Baskets: 2, members: 1, different items: 3, purchases: 6.",
            console.lines,
        )

    def test_search_by_item_ignores_case(self):
        ui, console = self.make_ui(["2", "BREAD"])
        ui.search_records()
        self.assertIn("Found 2 records. Baskets: 2,", console.output())

    def test_search_by_date(self):
        ui, console = self.make_ui(["3", "02-04-2015"])
        ui.search_records()
        self.assertIn("Found 3 records. Baskets: 2, members: 2,", console.output())

    def test_date_range_asks_again_when_end_is_before_start(self):
        ui, console = self.make_ui(["4", "20-03-2015", "15-03-2015", "31-03-2015"])
        ui.search_records()
        self.assertIn("The end date must not be before the start date.", console.lines)
        # 20 to 31 March holds only basket 2.
        self.assertIn("Found 2 records. Baskets: 1,", console.output())

    def test_unknown_member_finds_nothing(self):
        ui, console = self.make_ui(["1", "9999"])
        ui.search_records()
        self.assertIn("No records found.", console.lines)

    def test_sql_injection_text_is_an_ordinary_name(self):
        ui, console = self.make_ui(["2", "x' OR '1'='1"])
        ui.search_records()
        self.assertIn("No records found.", console.lines)

    def test_back_runs_no_search(self):
        ui, console = self.make_ui(["0"])
        ui.search_records()
        self.assertNotIn("No records found.", console.lines)

    def test_long_result_is_cut_and_says_how_many_are_left(self):
        ui, console = self.make_ui([])
        records = [(1, 1000, date(2015, 3, 15), "bread", 1)] * 25
        ui.show_records(records, 20)
        # Header, 20 rows and the "more" line.
        self.assertEqual(len(console.lines), 22)
        self.assertIn("... and 5 more.", console.lines[-1])


class TestCombinedFilter(InterfaceTestCase):
    """M42, filter option 5: ten optional filters, Enter skips one.

    Answers in order: member, item, start date, end date, month, year, smallest and
    largest basket size, smallest and largest number of purchases of the item.
    Basket sizes: 1 holds 4, 2 and 3 hold 2, 4 holds 1. Whole milk is bought 4 times.
    """

    def search(self, answers):
        ui, console = self.make_ui(["5"] + answers)
        ui.search_records()
        return console

    def test_skipping_every_filter_finds_everything(self):
        console = self.search([""] * 10)
        self.assertIn("Press Enter to skip a filter.", console.lines)
        self.assertIn("Found 8 records. Baskets: 4,", console.output())

    def test_member_month_and_basket_size(self):
        console = self.search(["1000", "", "", "", "3", "", "3", "", "", ""])
        self.assertIn("Found 3 records. Baskets: 1, members: 1,", console.output())

    def test_item_and_item_purchases(self):
        console = self.search(["", "Whole Milk", "", "", "", "2015", "", "", "4", ""])
        self.assertIn("Found 3 records. Baskets: 3,", console.output())

    def test_wrong_values_are_asked_again(self):
        answers = ["", "", "", "", "13", "4", "abc", "", "", "", "", ""]
        ui, console = self.make_ui(["5"] + answers)
        with self.assertLogs("src.user_interface", level="WARNING"):
            ui.search_records()
        self.assertIn("Please type a number from 1 to 12.", console.lines)
        self.assertIn("Please type a whole number, for example 12.", console.lines)
        # April holds baskets 3 and 4.
        self.assertIn("Found 3 records. Baskets: 2,", console.output())

    def test_end_date_before_start_is_asked_again(self):
        console = self.search(["", "", "02-04-2015", "01-04-2015", ""] + [""] * 6)
        self.assertIn("The end date must not be before the start date.", console.lines)
        self.assertIn("Found 3 records. Baskets: 2,", console.output())

    def test_filters_that_match_nothing(self):
        console = self.search(["1808", "soda"] + [""] * 8)
        self.assertIn("No records found.", console.lines)

    def test_export_writes_its_own_file(self):
        ui, console = self.make_ui(["5", "1000"] + [""] * 9)
        ui.export_records()
        export_path = os.path.join(self.exports_dir, COMBINED_EXPORT_FILE)
        self.assertTrue(os.path.isfile(export_path))
        self.assertIn(f"Exported 5 records to {export_path}", console.lines)


class TestExport(InterfaceTestCase):
    """Menu option 7: export filtered records to CSV."""

    def test_export_member_writes_file(self):
        ui, console = self.make_ui(["1", "1000"])
        ui.export_records()
        export_path = os.path.join(self.exports_dir, MEMBER_EXPORT_FILE)
        self.assertTrue(os.path.isfile(export_path))
        self.assertIn(f"Exported 5 records to {export_path}", console.lines)

    def test_empty_result_is_refused_through_the_menu(self):
        ui, console = self.make_ui(["7", "1", "9999", "0"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            ui.run()
        self.assertIn("Not done: There are no records to export.", console.lines)
        self.assertFalse(os.path.exists(self.exports_dir))


class TestBaskets(InterfaceTestCase):
    """Menu option 4: view, add, change and delete baskets."""

    def test_view_basket(self):
        ui, console = self.make_ui(["3"])
        ui.view_basket()
        self.assertIn("eggs", console.output())

    def test_view_missing_basket(self):
        ui, console = self.make_ui(["99"])
        ui.view_basket()
        self.assertIn("Basket 99 was not found.", console.lines)

    def test_add_basket_adds_repeated_item_quantities(self):
        answers = ["3000", "01-05-2015", "bread", "2", "Bread", "1", "eggs", "1", ""]
        ui, console = self.make_ui(answers)
        ui.add_basket()
        self.assertIn("Added basket 5:", console.lines)
        # Header and two rows: bread typed twice is one stored item.
        self.assertEqual(len(console.lines) - console.lines.index("Added basket 5:"), 4)
        self.assertEqual(
            self.repository.get_basket(5),
            [(5, 3000, date(2015, 5, 1), "bread", 3), (5, 3000, date(2015, 5, 1), "eggs", 1)],
        )

    def test_add_basket_skips_unknown_item(self):
        answers = ["3000", "01-05-2015", "caviar", "soda", "1", ""]
        ui, console = self.make_ui(answers)
        with self.assertLogs("src.user_interface", level="WARNING"):
            ui.add_basket()
        self.assertIn("There is no item called 'caviar'. Check the spelling.", console.lines)
        self.assertEqual(len(self.repository.get_basket(5)), 1)

    def test_add_basket_with_no_items_cancels(self):
        # A user who cannot find an item's name can always leave with an empty line.
        ui, console = self.make_ui(["3000", "01-05-2015", "caviar", ""])
        with self.assertLogs("src.user_interface", level="WARNING"):
            ui.add_basket()
        self.assertIn("No items were typed, so no basket was added.", console.lines)
        self.assertEqual(self.repository.get_totals()["baskets"], 4)

    def test_second_basket_on_a_day_is_refused_through_the_menu(self):
        answers = ["4", "2", "1000", "15-03-2015", "soda", "1", "", "0"]
        ui, console = self.make_ui(answers)
        with self.assertLogs("src", level="WARNING"):
            ui.run()
        self.assertIn("Not done: Member 1000 already has a basket", console.output())
        self.assertEqual(self.repository.get_totals()["baskets"], 4)

    def test_add_item_refreshes_graph(self):
        # Soda was only ever bought alone, so it has no "also bought" until bread joins it.
        self.assertEqual(self.analytics.also_bought("soda", 3), [])
        ui, console = self.make_ui(["4", "bread", "1"])
        ui.add_item_to_basket()
        self.assertIn("Added 1 x bread to basket 4.", console.lines)
        related = self.analytics.also_bought("soda", 3)
        self.assertEqual([row[:3] for row in related], [("bread", 1, 100.0)])

    def test_unknown_item_returns_to_the_menu(self):
        # Basket menu 3 (add an item), basket 4, unknown item, quantity, then exit.
        ui, console = self.make_ui(["4", "3", "4", "caviar", "1", "0"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            ui.run()
        self.assertIn("Not done: Unknown item: caviar", console.lines)
        self.assertEqual(console.lines[-1], "Goodbye.")

    def test_add_item_to_missing_basket(self):
        ui, console = self.make_ui(["99", "bread", "1"])
        ui.add_item_to_basket()
        self.assertIn("Basket 99 was not found.", console.lines)

    def test_change_basket_date(self):
        ui, console = self.make_ui(["4", "10-04-2015"])
        ui.change_basket_date()
        self.assertIn("Basket 4 moved to 10-04-2015.", console.lines)
        self.assertEqual(self.repository.get_basket(4)[0][2], date(2015, 4, 10))

    def test_change_quantity_of_item_not_in_basket(self):
        ui, console = self.make_ui(["4", "bread", "2"])
        ui.change_item_quantity()
        self.assertIn("Basket 4 does not contain bread.", console.lines)

    def test_change_quantity(self):
        ui, _console = self.make_ui(["4", "soda", "5"])
        ui.change_item_quantity()
        self.assertEqual(self.repository.get_basket(4)[0][4], 5)

    def test_remove_item(self):
        ui, console = self.make_ui(["1", "butter"])
        ui.remove_item_from_basket()
        self.assertIn("Removed butter from basket 1.", console.lines)
        self.assertEqual(len(self.repository.get_basket(1)), 2)

    def test_remove_last_item_is_refused_through_the_menu(self):
        ui, console = self.make_ui(["4", "6", "4", "soda", "0"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            ui.run()
        self.assertIn("Not done: This is the basket's last item.", console.output())
        self.assertEqual(len(self.repository.get_basket(4)), 1)

    def test_delete_basket_answer_no_keeps_it(self):
        ui, console = self.make_ui(["4", "n"])
        ui.delete_basket()
        self.assertIn("Nothing was deleted.", console.lines)
        self.assertTrue(self.repository.basket_exists(4))

    def test_delete_basket_answer_yes(self):
        ui, console = self.make_ui(["3", "y"])
        ui.delete_basket()
        self.assertIn("Deleted basket 3.", console.lines)
        self.assertFalse(self.repository.basket_exists(3))
        # The graph was rebuilt, so eggs (only in basket 3) has no neighbours left.
        self.assertEqual(self.analytics.also_bought("eggs", 3), [])

    def test_delete_missing_basket(self):
        ui, console = self.make_ui(["99"])
        ui.delete_basket()
        self.assertIn("Basket 99 was not found.", console.lines)


class TestStatisticsAndGraph(InterfaceTestCase):
    """Menu options 5 and 6: statistics and the item graph (M39, M40 included)."""

    def test_totals(self):
        ui, console = self.make_ui([])
        ui.show_totals()
        self.assertIn("Purchases (rows in the CSV):    9", console.lines)
        self.assertIn("Baskets:                        4", console.lines)
        self.assertIn("Basket lines (repeats merged):  8", console.lines)

    def test_most_and_least_items_use_top_n(self):
        ui, console = self.make_ui([])
        ui.show_items()
        self.assertIn("Top 3 most purchased items:", console.lines)
        self.assertIn("  whole milk                         4        3", console.lines)
        # Two headings, two table headers and three rows each.
        self.assertEqual(len(console.lines), 10)

    def test_members(self):
        ui, console = self.make_ui([])
        ui.show_members()
        self.assertIn("    1000        2          6", console.lines)
        self.assertIn("Per member: mean 1.3 baskets", console.output())

    def test_monthly_activity(self):
        ui, console = self.make_ui([])
        ui.show_monthly_activity()
        self.assertEqual(console.lines, ["  Mar 2015      2", "  Apr 2015      2"])

    def test_basket_sizes(self):
        ui, console = self.make_ui([])
        ui.show_basket_sizes()
        self.assertIn("4 baskets: mean 2.25 items, median 2, smallest 1, largest 4.", console.lines)
        self.assertIn("   2 items:      2 baskets", console.lines)

    def test_common_combinations(self):
        ui, console = self.make_ui([])
        ui.show_common_combinations()
        self.assertIn("  bread + whole milk: 2 baskets (50.00% of all), lift 1.33", console.lines)
        self.assertIn("Lift: 1 = no link", console.lines[-1])

    def test_also_bought(self):
        ui, console = self.make_ui(["Bread"])
        ui.show_also_bought()
        self.assertIn(
            "  whole milk: 2 baskets (100.0% of baskets with it), lift 1.33", console.lines
        )

    def test_item_bought_alone(self):
        ui, console = self.make_ui(["soda"])
        ui.show_also_bought()
        self.assertIn("soda was never bought with another item.", console.lines)

    def test_items_within_steps(self):
        ui, console = self.make_ui(["Eggs", "2", "1"])
        ui.show_items_within_steps()
        self.assertIn("Found 3 item(s) within 2 step(s) of Eggs:", console.lines)
        self.assertIn("      1  whole milk                 eggs", console.lines)
        self.assertIn("      2  bread                      whole milk", console.lines)

    def test_items_within_steps_rechecks_numbers(self):
        # "0" steps and "two" are refused and asked again; the search still runs.
        ui, console = self.make_ui(["eggs", "0", "two", "1", "1"])
        ui.show_items_within_steps()
        self.assertIn("Found 1 item(s) within 1 step(s) of eggs:", console.lines)

    def test_items_within_steps_none_found(self):
        ui, console = self.make_ui(["eggs", "2", "5"])
        ui.show_items_within_steps()
        self.assertIn("No item is linked to eggs by 5 or more shared baskets.", console.lines)

    def test_items_within_steps_unknown_item_does_not_crash(self):
        ui, console = self.make_ui(["caviar", "2", "1"])
        ui.run_action("Linked items", ui.show_items_within_steps)
        self.assertIn("Not done: Unknown item: caviar", console.lines)

    def test_most_connected(self):
        ui, console = self.make_ui([])
        ui.show_most_connected()
        self.assertIn("  whole milk                            3               4", console.lines)
        self.assertIn("Top 3 items by shared baskets over all their links:", console.lines)
        # Two headings, two table headers and three rows each.
        self.assertEqual(len(console.lines), 10)


class TestTimePatterns(InterfaceTestCase):
    """M43, statistics options 6 and 7."""

    def test_weekday_month_table(self):
        ui, console = self.make_ui([])
        ui.show_weekday_month_activity()
        self.assertIn("Jan   Feb   Mar", console.lines[1])
        # Sunday 15-03-2015 is the only Sunday with a basket.
        self.assertIn(
            "  Sun     -     -   1.0     -     -     -     -     -     -     -     -     -",
            console.lines,
        )

    def test_item_trends(self):
        # 2014 gets one basket, soda only; 2015 has the 4 sample baskets.
        self.repository.add_basket(1000, date(2014, 6, 1), {"soda": 1})
        ui, console = self.make_ui(["2014", "2015"])
        ui.show_item_trends()
        self.assertIn("  item                          2014     2015    change", console.lines)
        self.assertIn("  whole milk                   0.00%   75.00%  +75.00 pt", console.lines)
        self.assertIn("  soda                       100.00%   25.00%  -75.00 pt", console.lines)

    def test_item_trends_nothing_changed(self):
        self.repository.add_basket(1000, date(2014, 6, 1), {"soda": 1})
        for basket_id in (1, 2, 3):
            self.repository.delete_basket(basket_id)
        ui, console = self.make_ui(["2014", "2015"])
        ui.show_item_trends()
        self.assertEqual(console.lines.count("  (none)"), 2)

    def test_year_without_baskets_reported_through_the_menu(self):
        ui, console = self.make_ui(["5", "7", "2013", "2015", "0"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            ui.run()
        self.assertIn("Not done: There are no baskets in 2013.", console.lines)


class TestSegmentsAndRepeats(InterfaceTestCase):
    """M50 and M51, statistics options 8, 9 and 10.

    Last basket date 02-04-2015. All three sample members are Occasional: 1000 (13 days
    back, 2 baskets, 3.00 items per basket), 1808 (0, 1, 2.00), 2000 (0, 1, 1.00).
    """

    def test_segment_table(self):
        ui, console = self.make_ui([])
        ui.show_member_segments()
        self.assertIn("days counted back from 02-04-2015", console.lines[0])
        # Means: 13/3 days, 4/3 baskets, 6/3 items per basket.
        self.assertIn(
            "  Occasional          3  100.0%                4      1.3          2.00",
            console.lines,
        )
        self.assertIn("  Lapsed              0    0.0%", console.lines)
        self.assertIn("  Big basket: 3.5+ items per basket on average", console.lines)

    def test_segment_members(self):
        ui, console = self.make_ui(["5"])
        ui.show_segment_members()
        self.assertIn("Occasional: 3 member(s)", console.lines)
        self.assertIn("    1000               13        2          3.00", console.lines)

    def test_segment_number_asked_again(self):
        ui, console = self.make_ui(["8", "one", "1"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            ui.show_segment_members()
        self.assertIn("No member is in the Lapsed segment.", console.lines)

    def test_member_without_baskets_shown_with_dashes(self):
        self.repository.delete_basket(4)
        ui, console = self.make_ui(["7"])
        ui.show_segment_members()
        self.assertIn("    2000                -        0             -", console.lines)

    def test_long_segment_cut_at_display_limit(self):
        for member_id in range(3000, 3020):
            self.repository.add_basket(member_id, date(2015, 4, 2), {"soda": 1})
        ui, console = self.make_ui(["5"])
        ui.show_segment_members()
        self.assertIn("Occasional: 23 member(s)", console.lines)
        self.assertEqual(console.lines[-1], "... and 3 more.")

    def test_repeat_purchases(self):
        ui, console = self.make_ui([])
        ui.show_repeat_purchases()
        self.assertEqual(
            console.lines[0], "Top 3 items bought again by the same member on another day:"
        )
        self.assertIn(
            "  bread                           1             1  100.0%                    5",
            console.lines,
        )
        self.assertIn(
            "  whole milk                      2             1   50.0%                    5",
            console.lines,
        )

    def test_no_repeat_purchases(self):
        self.repository.delete_basket(2)
        ui, console = self.make_ui([])
        ui.show_repeat_purchases()
        self.assertEqual(
            console.lines, ["No member has bought the same item on two different days."]
        )

    def test_two_digit_option_through_the_menu(self):
        ui, console = self.make_ui(["5", "10", "0"])
        ui.run()
        self.assertIn("  10. Items bought again by the same member", console.output())
        self.assertIn("Top 3 items bought again by the same member on another day:",
                      console.lines)


class TestLift(InterfaceTestCase):
    """M41, item graph options 5 and 6."""

    def test_strongest_pairs(self):
        ui, console = self.make_ui(["1"])
        ui.show_strongest_pairs()
        self.assertEqual(console.lines[1], "  bread + butter: lift 2.00 (1 baskets)")
        self.assertIn("Lift: 1 = no link", console.lines[-1])

    def test_strongest_pairs_none_shared_enough(self):
        ui, console = self.make_ui(["3"])
        ui.show_strongest_pairs()
        self.assertEqual(console.lines, ["No pair of items is shared by 3 or more baskets."])

    def test_min_shared_asked_again(self):
        ui, console = self.make_ui(["0", "2"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            ui.show_strongest_pairs()
        self.assertIn("Please type a number of at least 1.", console.lines)
        self.assertIn("  bread + whole milk: lift 1.33 (2 baskets)", console.lines)

    def test_also_bought_by_lift(self):
        ui, console = self.make_ui(["Bread", "1"])
        ui.show_also_bought_by_lift()
        self.assertEqual(console.lines[0], "Bought with Bread, highest lift first:")
        self.assertEqual(
            console.lines[1], "  butter: 1 baskets (50.0% of baskets with it), lift 2.00"
        )

    def test_also_bought_by_lift_none_found(self):
        ui, console = self.make_ui(["soda", "1"])
        ui.show_also_bought_by_lift()
        self.assertEqual(console.lines, ["No item shares 1 or more baskets with soda."])

    def test_unknown_item_reported_through_the_menu(self):
        ui, console = self.make_ui(["6", "6", "caviar", "1", "0"])
        with self.assertLogs("src.user_interface", level="WARNING"):
            ui.run()
        self.assertIn("Not done: Unknown item: caviar", console.lines)


class TestEmptyDatabaseStatistics(EmptyInterfaceTestCase):
    """Statistics on an empty database are reported, not crashed on."""

    def test_monthly_activity_says_no_baskets(self):
        ui, console = self.make_ui([])
        ui.show_monthly_activity()
        self.assertEqual(console.lines, ["There are no baskets yet."])

    def test_weekday_month_says_no_baskets(self):
        ui, console = self.make_ui([])
        ui.show_weekday_month_activity()
        self.assertEqual(console.lines, ["There are no baskets yet."])

    def test_basket_sizes_refused_through_the_menu(self):
        # The empty database triggers a load first; the missing CSV is reported.
        ui, console = self.make_ui(["5", "5", "0"])
        with self.assertLogs("src", level="WARNING"):
            ui.run()
        self.assertIn("Not done: There are no baskets to analyse.", console.lines)

    def test_segments_refused_through_the_menu(self):
        ui, console = self.make_ui(["5", "8", "0"])
        with self.assertLogs("src", level="WARNING"):
            ui.run()
        self.assertIn("Not done: There are no baskets to analyse.", console.lines)


class TestCharts(InterfaceTestCase):
    """Menu option 8: save the charts."""

    def test_save_charts_lists_four_files(self):
        ui, console = self.make_ui([])
        ui.save_charts()
        self.assertEqual(len(os.listdir(self.charts_dir)), 4)
        self.assertIn(f"  {os.path.join(self.charts_dir, 'top_items.png')}", console.lines)


if __name__ == "__main__":
    unittest.main()

"""Tests for WebInterface: the table helpers, and every page driven through AppTest."""

import os
import tempfile
import unittest
from datetime import date

import pandas as pd
from streamlit.testing.v1 import AppTest

from main import build_services
from src.basket_repository import BasketRepository
from src.web_interface import (
    ACTIVITY_TABS,
    BASKETS_TABS,
    CHARTS_TABS,
    DATASET_PAGE,
    DESCENDING,
    FALLING,
    GRAPH_TABS,
    HOME_PAGE,
    ITEMS_TABS,
    LIFT,
    MEMBERS_TABS,
    RECORD_LABELS,
    WebInterface,
)

# Only the data is imported: importing a TestCase class would run its tests twice.
from tests.postgres_test_case import PostgresTestCase
from tests.test_basket_analytics import SAMPLE_ROWS, make_cleaned
from tests.test_user_interface import RAW_CSV

# URL path and title of every page, as the navigation shows them.
PAGES = {
    HOME_PAGE: "Overview",
    "records": "Records",
    "charts": "Charts",
    "items": "Items",
    "members": "Members",
    "activity": "Activity",
    "item-graph": "Item graph",
    "baskets": "Baskets",
    DATASET_PAGE: "Dataset",
}

# The tabs on each page: (key of the tab group, tab labels).
TABS = {
    "items": (ITEMS_TABS, ("Most purchased", "Least purchased", "Rising and falling",
                           "Bought again")),
    "members": (MEMBERS_TABS, ("Most active", "Segments", "Members in a segment")),
    "activity": (ACTIVITY_TABS, ("Baskets per month", "Weekday and month", "Basket sizes")),
    "item-graph": (GRAPH_TABS, ("Item pairs", "Also bought", "Within N steps",
                                "Most connected")),
    "charts": (CHARTS_TABS, ("Most purchased items", "Baskets per month", "Basket sizes",
                             "Weekday and month")),
    "baskets": (BASKETS_TABS, ("Find and change", "Add a basket")),
}


def web_app(services, start_page):
    """The script AppTest runs: the web interface on the test's services, top_n 3."""
    from src.web_interface import WebInterface

    WebInterface(services, 3).run(start_page)


class TestMakeFrame(unittest.TestCase):
    """Result rows become a labelled table."""

    def test_labels_and_rows(self):
        frame = WebInterface.make_frame([("bread", 5, 4)], ("Item", "Purchases", "Baskets"))
        self.assertEqual(list(frame.columns), ["Item", "Purchases", "Baskets"])
        self.assertEqual(frame.iloc[0].tolist(), ["bread", 5, 4])

    def test_decimals_rounded_to_two_places(self):
        frame = WebInterface.make_frame([("bread", 1.23456)], ("Item", "Lift"))
        self.assertEqual(frame.iloc[0, 1], 1.23)

    def test_no_rows_keeps_the_labels(self):
        frame = WebInterface.make_frame([], RECORD_LABELS)
        self.assertTrue(frame.empty)
        self.assertEqual(list(frame.columns), list(RECORD_LABELS))


class TestSortTable(unittest.TestCase):
    """pandas sorts the whole result by any column, in either direction."""

    def setUp(self):
        self.frame = pd.DataFrame({
            "Item": ["soda", "bread", "whole milk", "butter"],
            "Baskets": [2, 5, 2, None],
            "Date": [date(2015, 3, 1), date(2014, 1, 1), date(2015, 12, 30), date(2014, 6, 1)],
        })

    def column(self, frame, name):
        return frame[name].tolist()

    def test_no_column_keeps_the_original_order(self):
        result = WebInterface.sort_table(self.frame, None, True)
        self.assertEqual(self.column(result, "Item"), ["soda", "bread", "whole milk", "butter"])

    def test_text_a_to_z(self):
        result = WebInterface.sort_table(self.frame, "Item", False)
        self.assertEqual(self.column(result, "Item"), ["bread", "butter", "soda", "whole milk"])

    def test_text_z_to_a(self):
        result = WebInterface.sort_table(self.frame, "Item", True)
        self.assertEqual(self.column(result, "Item"), ["whole milk", "soda", "butter", "bread"])

    def test_dates_oldest_first(self):
        result = WebInterface.sort_table(self.frame, "Date", False)
        self.assertEqual(self.column(result, "Item"), ["bread", "butter", "soda", "whole milk"])

    def test_numbers_largest_first_ties_keep_order_missing_last(self):
        result = WebInterface.sort_table(self.frame, "Baskets", True)
        self.assertEqual(self.column(result, "Item"), ["bread", "soda", "whole milk", "butter"])

    def test_missing_values_last_when_ascending_too(self):
        result = WebInterface.sort_table(self.frame, "Baskets", False)
        self.assertEqual(self.column(result, "Item")[-1], "butter")

    def test_original_frame_unchanged(self):
        WebInterface.sort_table(self.frame, "Item", False)
        self.assertEqual(self.column(self.frame, "Item")[0], "soda")


class TestPaging(unittest.TestCase):
    """A page is a slice of rows of the sorted result."""

    def setUp(self):
        self.frame = pd.DataFrame({"Number": range(1, 61)})

    def test_page_count(self):
        self.assertEqual(WebInterface.page_count(60, 25), 3)
        self.assertEqual(WebInterface.page_count(50, 25), 2)
        self.assertEqual(WebInterface.page_count(1, 25), 1)

    def test_no_rows_is_one_page(self):
        self.assertEqual(WebInterface.page_count(0, 25), 1)

    def test_first_page(self):
        page = WebInterface.page_rows(self.frame, 1, 25)
        self.assertEqual(page["Number"].tolist(), list(range(1, 26)))

    def test_last_page_is_shorter(self):
        page = WebInterface.page_rows(self.frame, 3, 25)
        self.assertEqual(page["Number"].tolist(), list(range(51, 61)))

    def test_page_after_the_last_is_empty(self):
        self.assertTrue(WebInterface.page_rows(self.frame, 4, 25).empty)


class TestCsvBytes(unittest.TestCase):
    """The download holds the whole table, with a header row."""

    def test_header_and_rows(self):
        frame = pd.DataFrame({"Item": ["bread"], "Baskets": [4]})
        self.assertEqual(WebInterface.csv_bytes(frame), b"Item,Baskets\nbread,4\n")

    def test_comma_in_a_value_is_quoted(self):
        frame = pd.DataFrame({"Item": ["fruit, tropical"]})
        self.assertEqual(WebInterface.csv_bytes(frame), b'Item\n"fruit, tropical"\n')

    def test_month_name(self):
        self.assertEqual(WebInterface.month_name(1), "Jan")
        self.assertEqual(WebInterface.month_name(12), "Dec")


class TestColumnConfig(unittest.TestCase):
    """Each column is shown in the format that suits it (M52)."""

    def setUp(self):
        frame = pd.DataFrame({
            "Date": [date(2015, 3, 1)],
            "Month": [date(2015, 3, 1)],
            "Member": [1808],
            "Baskets": [14963],
            "Share %": [12.5],
            "Change (points)": [-2.5],
            "Lift": [1.5],
            "Item": ["soda"],
        })
        self.config = WebInterface.column_config(frame)

    def shown_as(self, label):
        """Return (column type, format) for one column."""
        type_config = self.config[label]["type_config"]
        return type_config["type"], type_config["format"]

    def test_dates_day_month_year(self):
        self.assertEqual(self.shown_as("Date"), ("date", "DD-MM-YYYY"))

    def test_month_column_as_month_and_year(self):
        self.assertEqual(self.shown_as("Month"), ("date", "MMM YYYY"))

    def test_ids_without_thousands_separator(self):
        self.assertEqual(self.shown_as("Member"), ("number", "%d"))

    def test_counts_with_thousands_separator(self):
        self.assertEqual(self.shown_as("Baskets"), ("number", "%,d"))

    def test_percentages(self):
        self.assertEqual(self.shown_as("Share %"), ("number", "%.2f%%"))

    def test_change_shows_its_sign(self):
        self.assertEqual(self.shown_as("Change (points)"), ("number", "%+.2f"))

    def test_other_decimals_two_places(self):
        self.assertEqual(self.shown_as("Lift"), ("number", "%.2f"))

    def test_text_left_as_it_is(self):
        self.assertNotIn("Item", self.config)


class WebTestCase(PostgresTestCase):
    """Run the web app on SAMPLE_ROWS in a new dataset, through Streamlit's AppTest.

    Sample baskets: 1 = member 1000 on 15-03-2015 (whole milk x2, bread, butter),
    2 = 1000 on 20-03-2015 (whole milk, bread), 3 = 1808 on 02-04-2015 (whole milk,
    eggs), 4 = 2000 on 02-04-2015 (soda).
    """

    rows = SAMPLE_ROWS

    def setUp(self):
        super().setUp()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        raw_csv = os.path.join(self.temp_dir.name, "raw.csv")
        with open(raw_csv, "w", encoding="utf-8") as csv_file:
            csv_file.write(RAW_CSV)
        config = {
            "raw_csv": raw_csv,
            "processed_csv": os.path.join(self.temp_dir.name, "processed.csv"),
            "charts_dir": os.path.join(self.temp_dir.name, "charts"),
            "exports_dir": os.path.join(self.temp_dir.name, "exports"),
        }
        self.dataset_id = self.make_dataset()
        if self.rows:
            self.database.insert_cleaned_data(make_cleaned(self.rows), self.dataset_id)
        self.services = build_services(config, self.database, self.dataset_id)
        self.repository = self.services["repository"]
        self.open_page(HOME_PAGE)

    # ----- Helpers -----

    def open_page(self, page):
        """Start the app on a page, as a user following a link to it would."""
        self.app = AppTest.from_function(web_app, args=(self.services, page),
                                         default_timeout=30)
        self.app.run()
        self.assert_no_exception()

    def open_tab(self, page, label):
        """Open one tab of the page that is showing."""
        key, _labels = TABS[page]
        self.app.session_state[key] = label
        self.app.run()
        self.assert_no_exception()

    def choose(self, label, option):
        """Pick an option in the drop-down with this label."""
        self.widget(self.app.selectbox, label).set_value(option).run()
        self.assert_no_exception()

    def segment(self, label, option):
        """Pick an option in the segmented control with this label."""
        self.widget(self.app.segmented_control, label).set_value(option).run()
        self.assert_no_exception()

    def widget(self, widgets, label):
        """Return the widget with this label."""
        for widget in widgets:
            if widget.label == label:
                return widget
        self.fail(f"No widget labelled {label!r}")

    def click(self, label):
        self.widget(self.app.button, label).click().run()
        self.assert_no_exception()

    def table(self):
        """Return the table the page shows."""
        self.assertEqual(len(self.app.dataframe), 1, "expected exactly one table")
        return self.app.dataframe[0].value

    def metrics(self):
        return {metric.label: metric.value for metric in self.app.metric}

    def title(self):
        return self.app.title[0].value

    def texts(self, elements):
        return [element.value for element in elements]

    def assert_no_exception(self):
        self.assertEqual(len(self.app.exception), 0, self.texts(self.app.exception))


class TestNavigation(WebTestCase):
    """Every page and every tab draws without an error."""

    def test_every_page_opens_with_its_title(self):
        for page, title in PAGES.items():
            with self.subTest(page=page):
                self.open_page(page)
                self.assertEqual(self.title(), title)
                self.assertEqual(self.texts(self.app.error), [])

    def test_every_tab_opens(self):
        for page, (_key, labels) in TABS.items():
            self.open_page(page)
            for label in labels:
                with self.subTest(page=page, tab=label):
                    self.open_tab(page, label)
                    self.assertEqual(self.texts(self.app.error), [])

    def test_only_the_open_tab_runs(self):
        self.open_page("items")
        self.assertEqual(len(self.app.dataframe), 1)
        self.assertEqual(self.table()["Item"].tolist(), ["whole milk", "bread", "butter"])

    def test_overview_shows_the_key_figures(self):
        self.assertEqual(self.title(), "Overview")
        self.assertEqual(self.metrics()["Baskets"], "4")
        self.assertEqual(self.metrics()["Purchases"], "9")
        # The segment table and the pairs table.
        self.assertEqual(len(self.app.dataframe), 2)


class TestEmptyDataset(WebTestCase):
    """A new dataset: only the Dataset page is offered, and it loads the sample data."""

    rows = []

    def test_only_the_dataset_page_is_offered(self):
        self.open_page("items")
        self.assertEqual(self.title(), "Dataset")
        self.assertIn("This dataset is empty", self.texts(self.app.info)[0])

    def test_load_the_sample_data(self):
        self.assertFalse(self.widget(self.app.button, "Load the sample data").disabled)
        self.click("Load the sample data")
        self.assertIn("Loaded 6 rows", self.texts(self.app.success)[0])
        self.assertEqual(self.repository.get_totals()["baskets"], 3)
        self.assertEqual(self.metrics()["Baskets"], "3")

    def test_missing_csv_is_reported(self):
        os.remove(self.services["loader"].csv_path)
        self.click("Load the sample data")
        self.assertIn("was not found", self.texts(self.app.error)[0])


class TestDatasetPage(WebTestCase):
    """The Dataset page of a loaded dataset."""

    def setUp(self):
        super().setUp()
        self.open_page(DATASET_PAGE)

    def test_shows_totals(self):
        self.assertEqual(self.metrics()["Baskets"], "4")
        self.assertEqual(self.metrics()["Purchases (CSV rows)"], "9")

    def test_reload_needs_confirmation(self):
        self.assertTrue(self.widget(self.app.button, "Load the sample data").disabled)
        self.widget(self.app.checkbox, "I understand that my changes will be lost").check().run()
        self.assertFalse(self.widget(self.app.button, "Load the sample data").disabled)


class TestRecordsPage(WebTestCase):
    """Combined filters, sorting and the stored result."""

    def setUp(self):
        super().setUp()
        self.open_page("records")

    def search(self):
        self.click("Search")

    def test_nothing_shown_before_searching(self):
        self.assertEqual(len(self.app.dataframe), 0)

    def test_no_filters_shows_every_record(self):
        self.search()
        self.assertEqual(len(self.table()), 8)
        self.assertEqual(self.metrics()["Records found"], "8")
        self.assertEqual(self.metrics()["Baskets"], "4")

    def test_member_filter(self):
        self.widget(self.app.number_input, "Member number").set_value(1808)
        self.search()
        self.assertEqual(self.table()["Member"].tolist(), [1808, 1808])

    def test_item_and_date_filters_combined(self):
        self.widget(self.app.selectbox, "Item").set_value("whole milk")
        self.widget(self.app.date_input, "From date").set_value(date(2015, 3, 16))
        self.search()
        self.assertEqual(self.table()["Basket"].tolist(), [2, 3])

    def test_start_after_end_is_refused(self):
        self.widget(self.app.date_input, "From date").set_value(date(2015, 4, 1))
        self.widget(self.app.date_input, "To date").set_value(date(2015, 3, 1))
        self.search()
        self.assertIn("start date must not be after", self.texts(self.app.error)[0])

    def test_no_match_says_so(self):
        self.widget(self.app.number_input, "Year").set_value(2014)
        self.search()
        self.assertIn("No rows match.", self.texts(self.app.info))

    def test_sort_whole_result(self):
        self.search()
        self.choose("Sort by", "Quantity")
        self.segment("Direction", DESCENDING)
        self.assertEqual(self.table()["Quantity"].tolist()[0], 2)

    def test_result_kept_while_sorting(self):
        self.widget(self.app.number_input, "Member number").set_value(1808)
        self.search()
        self.choose("Sort by", "Item")
        self.assertEqual(self.table()["Item"].tolist(), ["eggs", "whole milk"])

    def test_paging(self):
        self.search()
        self.choose("Rows per page", 25)
        # 8 rows fit on one page, so no page control is shown.
        self.assertEqual(len(self.app.pagination), 0)
        self.assertIn("Rows 1 to 8 of 8", self.texts(self.app.caption))


class TestBasketsPage(WebTestCase):
    """Basket forms change the database, and the change is shown."""

    def setUp(self):
        super().setUp()
        self.open_page("baskets")

    def find(self, basket_id, change=None):
        """Type a basket id, then pick a change if one is given."""
        self.widget(self.app.number_input, "Basket id").set_value(basket_id).run()
        self.assert_no_exception()
        if change is not None:
            self.segment("Change", change)

    def test_view_basket(self):
        self.find(1)
        self.assertEqual(self.table()["Item"].tolist(), ["bread", "butter", "whole milk"])
        self.assertIn("member 1000, 15-03-2015", self.texts(self.app.markdown)[0])

    def test_unknown_basket(self):
        self.find(99)
        self.assertIn("Basket 99 was not found.", self.texts(self.app.warning))

    def test_add_basket(self):
        self.open_tab("baskets", "Add a basket")
        self.widget(self.app.number_input, "Member number").set_value(3000)
        self.widget(self.app.date_input, "Date").set_value(date(2015, 5, 1))
        self.widget(self.app.multiselect, "Items").set_value(["soda", "eggs"]).run()
        self.widget(self.app.number_input, "Quantity of soda").set_value(3)
        self.click("Add basket")
        self.assertIn("Added basket 5", self.texts(self.app.success)[0])
        self.assertIn((5, 3000, date(2015, 5, 1), "soda", 3), self.repository.get_basket(5))

    def test_add_basket_needs_items(self):
        self.open_tab("baskets", "Add a basket")
        self.widget(self.app.number_input, "Member number").set_value(3000)
        self.widget(self.app.date_input, "Date").set_value(date(2015, 5, 1))
        self.click("Add basket")
        self.assertIn("at least one item", self.texts(self.app.warning)[0])

    def test_second_basket_same_day_refused(self):
        self.open_tab("baskets", "Add a basket")
        self.widget(self.app.number_input, "Member number").set_value(1000)
        self.widget(self.app.date_input, "Date").set_value(date(2015, 3, 15))
        self.widget(self.app.multiselect, "Items").set_value(["soda"]).run()
        self.click("Add basket")
        self.assertIn("already has a basket", self.texts(self.app.error)[0])

    def test_add_item(self):
        self.find(4, "Add an item")
        self.widget(self.app.selectbox, "Item").set_value("eggs")
        self.click("Add item")
        self.assertIn("eggs", [record[3] for record in self.repository.get_basket(4)])

    def test_add_item_needs_an_item(self):
        self.find(4, "Add an item")
        self.click("Add item")
        self.assertIn("Choose an item to add.", self.texts(self.app.warning))

    def test_change_date(self):
        self.find(4, "Change the date")
        self.widget(self.app.date_input, "New date").set_value(date(2015, 6, 1))
        self.click("Change date")
        self.assertIn("moved to 01-06-2015", self.texts(self.app.success)[0])
        self.assertEqual(self.repository.get_basket(4)[0][2], date(2015, 6, 1))

    def test_change_quantity(self):
        self.find(1, "Change a quantity")
        self.widget(self.app.selectbox, "Item in the basket").set_value("bread")
        self.widget(self.app.number_input, "New quantity").set_value(4)
        self.click("Change quantity")
        self.assertIn((1, 1000, date(2015, 3, 15), "bread", 4), self.repository.get_basket(1))

    def test_remove_item(self):
        self.find(1, "Remove an item")
        self.widget(self.app.selectbox, "Item in the basket").set_value("butter")
        self.click("Remove item")
        self.assertNotIn("butter", [record[3] for record in self.repository.get_basket(1)])

    def test_remove_last_item_refused(self):
        self.find(4, "Remove an item")
        self.click("Remove item")
        self.assertIn("last item", self.texts(self.app.error)[0])
        self.assertEqual(len(self.repository.get_basket(4)), 1)

    def test_delete_needs_the_tick(self):
        self.find(4, "Delete the basket")
        self.click("Delete basket")
        self.assertIn("Tick the box to confirm the delete.", self.texts(self.app.warning))
        self.assertEqual(len(self.repository.get_basket(4)), 1)
        self.widget(self.app.checkbox, "Yes, delete basket 4").check()
        self.click("Delete basket")
        self.assertEqual(self.repository.get_basket(4), [])

    def test_change_updates_item_graph(self):
        self.find(4, "Add an item")
        self.widget(self.app.selectbox, "Item").set_value("eggs")
        self.click("Add item")
        self.assertEqual(self.services["analytics"].graph.weight("soda", "eggs"), 1)


class TestStatisticsAndGraph(WebTestCase):
    """A few results checked against the sample data."""

    def test_trends_need_two_years(self):
        self.open_page("items")
        self.open_tab("items", "Rising and falling")
        self.assertIn("two different years", self.texts(self.app.info)[0])

    def test_trends_rising_and_falling(self):
        self.repository.add_basket(1000, date(2014, 5, 1), {"soda": 1})
        self.open_page("items")
        self.open_tab("items", "Rising and falling")
        # soda: 1 of 1 baskets in 2014, 1 of 4 in 2015, so it falls by 75 points.
        self.segment("Show", FALLING)
        self.assertEqual(self.table().iloc[0].tolist(), ["soda", 100.0, 25.0, -75.0])

    def test_how_many_rows(self):
        self.open_page("items")
        self.widget(self.app.number_input, "How many rows").set_value(10).run()
        self.assertEqual(len(self.table()), 5)

    def test_basket_size_figures(self):
        self.open_page("activity")
        self.open_tab("activity", "Basket sizes")
        # Basket 1: whole milk x2, bread and butter; sizes count the quantity.
        self.assertEqual(self.metrics()["Largest"], "4")

    def test_also_bought(self):
        self.open_page("item-graph")
        self.open_tab("item-graph", "Also bought")
        self.assertEqual(len(self.app.dataframe), 0)
        self.choose("Item", "bread")
        self.assertEqual(self.table()["Item"].tolist()[0], "whole milk")

    def test_also_bought_by_lift(self):
        self.open_page("item-graph")
        self.open_tab("item-graph", "Also bought")
        self.choose("Item", "bread")
        self.segment("Rank by", LIFT)
        self.widget(self.app.number_input, "Fewest shared baskets per pair").set_value(1).run()
        self.assertEqual(self.table()["Item"].tolist()[0], "butter")

    def test_pairs_by_lift_show_the_lift_columns(self):
        self.open_page("item-graph")
        self.segment("Rank by", LIFT)
        self.widget(self.app.number_input, "Fewest shared baskets per pair").set_value(1).run()
        self.assertEqual(list(self.table().columns),
                         ["First item", "Second item", "Shared baskets", "Lift"])


class TestWebIsolation(WebTestCase):
    """M48: the web app shows and changes only its own dataset."""

    def setUp(self):
        super().setUp()
        other_id = self.make_dataset("other-user")
        self.database.insert_cleaned_data(
            make_cleaned([(1, 3000, "2014-01-01", "flour", 2)]), other_id
        )
        self.other = BasketRepository(self.connection, other_id)

    def test_item_list_has_only_own_items(self):
        self.open_page("records")
        self.assertNotIn("flour", self.widget(self.app.selectbox, "Item").options)

    def test_other_users_basket_not_found(self):
        other_basket = self.other.get_records(1)[0][0]
        self.open_page("baskets")
        self.widget(self.app.number_input, "Basket id").set_value(other_basket).run()
        self.assertIn(f"Basket {other_basket} was not found.", self.texts(self.app.warning))
        self.assertEqual(len(self.other.get_basket(other_basket)), 1)

    def test_search_returns_only_own_records(self):
        self.open_page("records")
        self.click("Search")
        self.assertNotIn(3000, self.table()["Member"].tolist())

    def test_overview_counts_only_own_data(self):
        self.open_page(HOME_PAGE)
        self.assertEqual(self.metrics()["Members"], "3")


if __name__ == "__main__":
    unittest.main()

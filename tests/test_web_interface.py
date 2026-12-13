"""Tests for WebInterface: the table helpers, and every page driven through AppTest."""

import os
import tempfile
import unittest
from datetime import date
from functools import partial

import pandas as pd
from streamlit.testing.v1 import AppTest

from main import build_services
from src.basket_repository import BasketRepository
from src.web_interface import (
    ACTIVITY_TABS,
    BASKETS_TABS,
    CHARTS_TABS,
    DATASETS_PAGE,
    DATASETS_TABS,
    DESCENDING,
    FALLING,
    GRAPH_TABS,
    HOME_PAGE,
    ITEMS_TABS,
    LIFT,
    MEMBERS_TABS,
    RECORD_LABELS,
    DATASET_KEY,
    NEXT_DATASET_KEY,
    SERVICES_KEY,
    WebInterface,
)
from streamlit_app import build_user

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
    DATASETS_PAGE: "Datasets",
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
    DATASETS_PAGE: (DATASETS_TABS, ("This dataset", "Your datasets", "Add a dataset")),
}

# The person the web tests log in as; make_dataset() creates datasets for the same sub.
TEST_IDENTITY = ("test-user", "test@warwick.ac.uk", False)


def web_app(user, make_services, start_page):
    """The script AppTest runs: the web interface for the test's user, top_n 3."""
    from src.web_interface import WebInterface

    WebInterface(user, make_services, 3).run(start_page)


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

    With has_dataset False the user has no dataset yet, and has not been onboarded.
    """

    rows = SAMPLE_ROWS
    has_dataset = True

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
        if self.has_dataset:
            self.dataset_id = self.make_dataset()
            if self.rows:
                self.database.insert_cleaned_data(make_cleaned(self.rows), self.dataset_id)
            self.repository = BasketRepository(self.connection, self.dataset_id)
        self.user = build_user(config, self.database, TEST_IDENTITY)
        self.make_services = partial(build_services, config, self.database)
        self.open_page(HOME_PAGE)

    # ----- Helpers -----

    def open_page(self, page):
        """Start the app on a page, as a user following a link to it would."""
        self.app = AppTest.from_function(web_app, args=(self.user, self.make_services, page),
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

    def test_overview_charts_are_interactive(self):
        titles = [chart.spec["title"]["text"] for chart in self.app.echarts_chart]
        self.assertEqual(titles, ["Baskets per month", "Top 5 most purchased items"])

    def test_each_chart_tab_shows_a_chart_and_a_png_download(self):
        self.open_page("charts")
        for label in TABS["charts"][1]:
            with self.subTest(tab=label):
                self.open_tab("charts", label)
                self.assertEqual(len(self.app.echarts_chart), 1)
                downloads = self.app.get("download_button")
                self.assertEqual(len(downloads), 1)
                self.assertEqual(downloads[0].proto.label, "Download PNG")


class TestEmptyDataset(WebTestCase):
    """An empty sample copy: only the Datasets page is offered, and it loads the sample data."""

    rows = []

    def test_only_the_dataset_page_is_offered(self):
        self.open_page("items")
        self.assertEqual(self.title(), "Datasets")
        self.assertIn("This dataset is empty", self.texts(self.app.info)[0])

    def test_load_the_sample_data(self):
        self.assertFalse(self.widget(self.app.button, "Load the sample data").disabled)
        self.click("Load the sample data")
        self.assertIn("Loaded 6 rows", self.texts(self.app.success)[0])
        self.assertEqual(self.repository.get_totals()["baskets"], 3)
        self.assertEqual(self.metrics()["Baskets"], "3")

    def test_missing_csv_is_reported(self):
        os.remove(self.user["loader"].csv_path)
        self.click("Load the sample data")
        self.assertIn("was not found", self.texts(self.app.error)[0])


class TestDatasetPage(WebTestCase):
    """The This dataset tab of a loaded dataset."""

    def setUp(self):
        super().setUp()
        self.open_page(DATASETS_PAGE)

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
        analytics = self.app.session_state[SERVICES_KEY]["analytics"]
        self.assertEqual(analytics.graph.weight("soda", "eggs"), 1)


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



# A small upload: 2 members, 3 baskets, one repeated row (quantity 2).
UPLOAD_CSV = b"""Member_number,Date,itemDescription
5000,01-02-2016,flour
5000,01-02-2016,flour
5000,01-02-2016,sugar
5000,08-02-2016,flour
6000,01-02-2016,yogurt
"""


class TestWelcome(WebTestCase):
    """M46: a new user chooses, once, to start with the sample or their own file."""

    has_dataset = False

    def choose_own_file(self, content, file_name="shop.csv", name="My shop"):
        """Pick the upload, attach the file and name the dataset."""
        self.segment("How do you want to start?", "Start with your own dataset")
        if content is not None:
            self.app.file_uploader[0].upload(file_name, content).run()
        self.widget(self.app.text_input, "Dataset name").set_value(name)

    def assert_still_welcome(self):
        self.assertEqual(self.title(), "Welcome")
        self.assertEqual(self.user["datasets"].list_datasets(self.user["user_id"]), [])
        self.assertTrue(self.user["accounts"].needs_onboarding(self.user["user_id"]))

    def test_welcome_is_all_a_new_user_sees(self):
        self.assertEqual(self.title(), "Welcome")
        choice = self.widget(self.app.segmented_control, "How do you want to start?")
        self.assertEqual(choice.options, ["Start with the sample dataset",
                                          "Start with your own dataset"])
        self.assertEqual(len(self.app.metric), 0)

    def test_start_with_the_sample(self):
        self.click("Create dataset")
        self.assertIn("Created Sample dataset. Loaded 6 rows", self.texts(self.app.success)[0])
        self.assertEqual(self.title(), "Overview")
        self.assertEqual(self.metrics()["Baskets"], "3")
        [dataset] = self.user["datasets"].list_datasets(self.user["user_id"])
        self.assertEqual(dataset[1:3], ("Sample dataset", "sample"))
        self.assertFalse(self.user["accounts"].needs_onboarding(self.user["user_id"]))

    def test_start_with_own_file(self):
        self.choose_own_file(UPLOAD_CSV)
        self.click("Create dataset")
        self.assertIn("Created My shop. Loaded 5 rows", self.texts(self.app.success)[0])
        self.assertIn("1 repeated rows", self.texts(self.app.success)[0])
        self.assertEqual(self.metrics()["Baskets"], "3")
        self.assertEqual(self.metrics()["Members"], "2")
        [dataset] = self.user["datasets"].list_datasets(self.user["user_id"])
        self.assertEqual(dataset[1:3], ("My shop", "upload"))

    def test_welcome_not_shown_again(self):
        self.click("Create dataset")
        self.open_page(HOME_PAGE)
        self.assertEqual(self.title(), "Overview")

    def test_own_file_needs_a_file(self):
        self.choose_own_file(None)
        self.click("Create dataset")
        self.assertIn("Choose a CSV file to upload.", self.texts(self.app.warning))
        self.assert_still_welcome()

    def test_dataset_needs_a_name(self):
        self.widget(self.app.text_input, "Dataset name").set_value("")
        self.click("Create dataset")
        self.assertIn("Give the dataset a name.", self.texts(self.app.warning))
        self.assert_still_welcome()

    def test_file_without_the_columns_refused(self):
        self.choose_own_file(b"Member_number,itemDescription\n5000,flour\n")
        with self.assertLogs("src.data_loader", level="ERROR"):
            self.click("Create dataset")
        self.assertIn("The file was not added: The dataset is missing required columns",
                      self.texts(self.app.error)[0])
        self.assert_still_welcome()

    def test_file_that_is_not_a_csv_refused(self):
        self.choose_own_file(b"\x89PNG\r\n\x1a\n\x00\xff\xfe")
        with self.assertLogs("src.data_loader", level="ERROR"):
            self.click("Create dataset")
        self.assertIn("not a readable CSV file", self.texts(self.app.error)[0])
        self.assert_still_welcome()

    def test_file_with_bad_member_numbers_refused(self):
        self.choose_own_file(b"Member_number,Date,itemDescription\n50.5,01-02-2016,flour\n")
        with self.assertLogs("src.data_cleaner", level="ERROR"):
            self.click("Create dataset")
        self.assertIn("1 rows have a member number", self.texts(self.app.error)[0])
        self.assert_still_welcome()

    def test_file_with_no_valid_dates_refused(self):
        self.choose_own_file(b"Member_number,Date,itemDescription\n5000,2016-02-01,flour\n")
        with self.assertLogs("src.data_cleaner", level="ERROR"):
            self.click("Create dataset")
        self.assertIn("No valid rows remain", self.texts(self.app.error)[0])
        self.assert_still_welcome()


class DatasetsTestCase(WebTestCase):
    """The test user has two datasets: "Test data" (SAMPLE_ROWS) and "Second shop"
    (one basket of flour). Another user has a dataset of their own."""

    def setUp(self):
        super().setUp()
        self.datasets = self.user["datasets"]
        self.user_id = self.user["user_id"]
        self.second_id, _counts = self.datasets.add_dataset(
            self.user_id, "Second shop", "upload",
            make_cleaned([(1, 3000, "2014-01-01", "flour", 2)]),
        )
        self.other_id = self.make_dataset("other-user")
        self.database.insert_cleaned_data(
            make_cleaned([(1, 4000, "2014-01-01", "rice", 1)]), self.other_id
        )
        self.open_page(HOME_PAGE)

    def switch_to(self, dataset_id):
        self.widget(self.app.selectbox, "Dataset").set_value(dataset_id).run()
        self.assert_no_exception()

    def open_dataset(self):
        """Return the dataset_id the sidebar has open."""
        return self.widget(self.app.selectbox, "Dataset").value

    def own_ids(self):
        return [row[0] for row in self.datasets.list_datasets(self.user_id)]


class TestSwitchDataset(DatasetsTestCase):
    """M53: the user switches between their own datasets in the sidebar."""

    def test_sidebar_offers_only_own_datasets(self):
        self.assertEqual(self.widget(self.app.selectbox, "Dataset").options,
                         ["Test data", "Second shop"])

    def test_oldest_dataset_opens_first(self):
        self.assertEqual(self.open_dataset(), self.dataset_id)
        self.assertEqual(self.metrics()["Baskets"], "4")

    def test_switch_shows_the_other_dataset(self):
        self.switch_to(self.second_id)
        self.assertEqual(self.metrics()["Baskets"], "1")
        self.assertEqual(self.metrics()["Items"], "1")

    def test_switch_forgets_the_stored_search(self):
        self.open_page("records")
        self.click("Search")
        self.assertEqual(len(self.table()), 8)
        self.switch_to(self.second_id)
        self.assertEqual(len(self.app.dataframe), 0)

    def test_switch_rebuilds_the_item_graph(self):
        self.switch_to(self.second_id)
        analytics = self.app.session_state[SERVICES_KEY]["analytics"]
        self.assertEqual(analytics.repository.dataset_id, self.second_id)

    def test_other_users_dataset_cannot_be_opened(self):
        # M48: a forged choice falls back to the user's own oldest dataset. Set before
        # the first run, because AppTest itself refuses a value that is not an option.
        for key in (DATASET_KEY, NEXT_DATASET_KEY):
            with self.subTest(key=key):
                self.app = AppTest.from_function(
                    web_app, args=(self.user, self.make_services, HOME_PAGE),
                    default_timeout=30,
                )
                self.app.session_state[key] = self.other_id
                self.app.run()
                self.assert_no_exception()
                self.assertEqual(self.open_dataset(), self.dataset_id)
                self.assertEqual(self.metrics()["Members"], "3")

    def test_shows_who_is_logged_in(self):
        self.assertIn("Logged in as test@warwick.ac.uk", self.texts(self.app.caption))
        self.assertNotIn("Log out", [button.label for button in self.app.button])


class TestAddDatasetTab(DatasetsTestCase):
    """M53: more datasets, up to MAX_DATASETS, from the Datasets page."""

    def setUp(self):
        super().setUp()
        self.open_page(DATASETS_PAGE)
        self.open_tab(DATASETS_PAGE, "Add a dataset")

    def test_add_a_copy_of_the_sample_and_open_it(self):
        self.widget(self.app.text_input, "Dataset name").set_value("Copy two")
        self.click("Create dataset")
        self.assertIn("Created Copy two. Loaded 6 rows", self.texts(self.app.success)[0])
        new_id = self.own_ids()[-1]
        self.assertEqual(self.open_dataset(), new_id)
        self.assertEqual(len(self.own_ids()), 3)

    def test_add_an_upload(self):
        self.segment("New dataset from", "Upload your own CSV file")
        self.app.file_uploader[0].upload("shop.csv", UPLOAD_CSV).run()
        self.widget(self.app.text_input, "Dataset name").set_value("Third shop")
        self.click("Create dataset")
        self.assertEqual(self.datasets.list_datasets(self.user_id)[-1][1:3],
                         ("Third shop", "upload"))

    def test_at_the_limit_a_warning_replaces_the_form(self):
        for name in ("Third", "Fourth", "Fifth"):
            self.datasets.create_dataset(self.user_id, name, "sample")
        self.open_page(DATASETS_PAGE)
        self.open_tab(DATASETS_PAGE, "Add a dataset")
        self.assertIn("You have 5 datasets", self.texts(self.app.warning)[0])
        self.assertNotIn("Create dataset", [button.label for button in self.app.button])


class TestYourDatasetsTab(DatasetsTestCase):
    """M53: the list of datasets, and deleting one after a confirmation."""

    def setUp(self):
        super().setUp()
        self.open_page(DATASETS_PAGE)
        self.open_tab(DATASETS_PAGE, "Your datasets")

    def delete(self, dataset_id, confirm=True):
        self.widget(self.app.selectbox, "Dataset to delete").set_value(dataset_id)
        if confirm:
            self.widget(self.app.checkbox,
                        "Yes, delete this dataset and all its baskets").check()
        self.click("Delete dataset")

    def test_lists_only_own_datasets(self):
        self.assertEqual(self.table()["Name"].tolist(), ["Test data", "Second shop"])
        self.assertEqual(self.table()["Source"].tolist(),
                         ["Copy of the sample", "Uploaded CSV"])
        self.assertEqual(self.widget(self.app.selectbox, "Dataset to delete").options,
                         ["Test data", "Second shop"])

    def test_delete_needs_the_tick(self):
        self.delete(self.second_id, confirm=False)
        self.assertIn("Tick the box to confirm the delete.", self.texts(self.app.warning))
        self.assertEqual(self.own_ids(), [self.dataset_id, self.second_id])

    def test_delete_a_dataset(self):
        self.delete(self.second_id)
        self.assertIn("Deleted the dataset Second shop.", self.texts(self.app.success))
        self.assertEqual(self.own_ids(), [self.dataset_id])
        self.assertEqual(self.open_dataset(), self.dataset_id)

    def test_deleting_the_open_dataset_opens_another(self):
        self.switch_to(self.second_id)
        self.delete(self.second_id)
        self.assertEqual(self.open_dataset(), self.dataset_id)

    def test_deleting_every_dataset_offers_to_add_one(self):
        self.delete(self.second_id)
        self.open_tab(DATASETS_PAGE, "Your datasets")
        self.delete(self.dataset_id)
        self.assertEqual(self.title(), "Datasets")
        self.assertIn("You have no datasets", self.texts(self.app.info)[0])
        self.assertIn("Create dataset", [button.label for button in self.app.button])
        # The other user's dataset is untouched.
        self.assertEqual(self.count("SELECT COUNT(*) FROM datasets"), 1)


class TestLogOut(WebTestCase):
    """With a real login the sidebar has a log-out button."""

    def setUp(self):
        super().setUp()
        self.user["can_log_out"] = True
        self.open_page(HOME_PAGE)

    def test_log_out(self):
        self.app.user = {"is_logged_in": True, "sub": "test-user",
                         "email": "test@warwick.ac.uk"}
        self.click("Log out")
        self.assertFalse(self.app.user["is_logged_in"])


if __name__ == "__main__":
    unittest.main()

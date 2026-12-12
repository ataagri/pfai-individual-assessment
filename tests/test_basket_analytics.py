"""Tests for BasketAnalytics."""

import unittest
from datetime import date

import pandas as pd

from src.basket_analytics import BasketAnalytics
from src.basket_repository import BasketRepository
from src.database_manager import DatabaseManager
from src.item_graph import ItemGraph


def make_cleaned(rows):
    """Build a cleaned DataFrame from (basket_id, member, ISO date, item, quantity) tuples."""
    data = pd.DataFrame(
        rows, columns=["basket_id", "member_id", "basket_date", "item_name", "quantity"]
    )
    return data.assign(basket_date=pd.to_datetime(data["basket_date"]))


# The ItemGraph test baskets, with members and dates. Worked out by hand:
# sizes 4, 2, 2, 1; whole milk in 3 baskets (4 bought); milk-bread in 2 baskets.
# Members: 1000 has 2 baskets and 6 purchases, 1808 has 1 and 2, 2000 has 1 and 1.
SAMPLE_ROWS = [
    (1, 1000, "2015-03-15", "whole milk", 2),
    (1, 1000, "2015-03-15", "bread", 1),
    (1, 1000, "2015-03-15", "butter", 1),
    (2, 1000, "2015-03-20", "whole milk", 1),
    (2, 1000, "2015-03-20", "bread", 1),
    (3, 1808, "2015-04-02", "whole milk", 1),
    (3, 1808, "2015-04-02", "eggs", 1),
    (4, 2000, "2015-04-02", "soda", 1),
]


class AnalyticsTestCase(unittest.TestCase):
    """Load SAMPLE_ROWS into an in-memory database and give each test an analytics object."""

    def setUp(self):
        self.database = DatabaseManager(":memory:")
        connection = self.database.connect()
        self.database.create_tables()
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS))
        self.repository = BasketRepository(connection)
        self.analytics = BasketAnalytics(self.repository, ItemGraph())

    def tearDown(self):
        self.database.close()


class EmptyAnalyticsTestCase(unittest.TestCase):
    """Give each test an analytics object on a database with tables but no rows."""

    def setUp(self):
        self.database = DatabaseManager(":memory:")
        connection = self.database.connect()
        self.database.create_tables()
        self.analytics = BasketAnalytics(BasketRepository(connection), ItemGraph())

    def tearDown(self):
        self.database.close()


class TestTotalsItemsMembers(AnalyticsTestCase):
    """M13, M14, M15: totals, most and least purchased items, member activity."""

    def test_totals(self):
        self.assertEqual(
            self.analytics.get_totals(),
            {"members": 3, "items": 5, "baskets": 4, "basket_items": 8, "purchases": 9},
        )

    def test_most_purchased_items(self):
        self.assertEqual(
            self.analytics.most_purchased_items(2),
            [("whole milk", 4, 3), ("bread", 2, 2)],
        )

    def test_least_purchased_items(self):
        self.assertEqual(
            self.analytics.least_purchased_items(2),
            [("butter", 1, 1), ("eggs", 1, 1)],
        )

    def test_most_active_members(self):
        self.assertEqual(self.analytics.most_active_members(1), [(1000, 2, 6)])

    def test_member_activity_summary(self):
        summary = self.analytics.member_activity_summary()
        self.assertEqual(summary["members"], 3)
        self.assertAlmostEqual(summary["mean_baskets"], 4 / 3)
        self.assertEqual(summary["median_baskets"], 1)
        self.assertEqual(summary["mean_purchases"], 3)
        self.assertEqual(summary["median_purchases"], 2)
        self.assertEqual(summary["min_purchases"], 1)
        self.assertEqual(summary["max_purchases"], 6)


class TestActivityOverTime(AnalyticsTestCase):
    """M16: daily and monthly basket counts."""

    def test_daily_activity_gives_dates(self):
        self.assertEqual(
            self.analytics.daily_activity(),
            [(date(2015, 3, 15), 1), (date(2015, 3, 20), 1), (date(2015, 4, 2), 2)],
        )

    def test_monthly_activity(self):
        self.assertEqual(
            self.analytics.monthly_activity(),
            [(date(2015, 3, 1), 2), (date(2015, 4, 1), 2)],
        )

    def test_monthly_activity_in_order_across_years(self):
        self.repository.add_basket(2000, date(2014, 12, 31), {"soda": 1})
        self.assertEqual(self.analytics.monthly_activity()[0], (date(2014, 12, 1), 1))


class TestBasketSize(AnalyticsTestCase):
    """M17: basket sizes count repeated items."""

    def test_basket_sizes(self):
        self.assertEqual(self.analytics.basket_sizes(), [4, 2, 2, 1])

    def test_basket_size_summary(self):
        self.assertEqual(
            self.analytics.basket_size_summary(),
            {
                "baskets": 4,
                "mean": 2.25,
                "median": 2,
                "min": 1,
                "max": 4,
                "distribution": {1: 1, 2: 2, 4: 1},
            },
        )


class TestCombinations(AnalyticsTestCase):
    """M18: common pairs with their share of all baskets."""

    def test_common_combinations(self):
        pairs = self.analytics.common_combinations(2)
        self.assertEqual(pairs[0], ("bread", "whole milk", 2, 50.0))
        self.assertEqual(pairs[1], ("bread", "butter", 1, 25.0))

    def test_zero_k_refused(self):
        with self.assertRaises(ValueError):
            self.analytics.common_combinations(0)


class TestAlsoBought(AnalyticsTestCase):
    """M19: "customers who bought this also bought..."."""

    def test_also_bought_with_percent(self):
        related = self.analytics.also_bought("whole milk", 3)
        self.assertEqual([row[:2] for row in related], [("bread", 2), ("butter", 1), ("eggs", 1)])
        # Whole milk is in 3 baskets; bread is in 2 of them.
        self.assertAlmostEqual(related[0][2], 200 / 3)
        self.assertAlmostEqual(related[1][2], 100 / 3)

    def test_name_case_ignored(self):
        self.assertEqual(self.analytics.also_bought("Whole Milk", 1)[0][0], "bread")

    def test_item_bought_alone(self):
        self.assertEqual(self.analytics.also_bought("soda", 3), [])

    def test_item_in_no_basket(self):
        self.repository.delete_basket(4)
        self.assertEqual(self.analytics.also_bought("soda", 3), [])

    def test_unknown_item_refused(self):
        with self.assertRaises(ValueError):
            self.analytics.also_bought("caviar", 3)

    def test_zero_k_refused(self):
        with self.assertRaises(ValueError):
            self.analytics.also_bought("whole milk", 0)

    def test_refresh_graph_sees_new_basket(self):
        self.repository.add_basket(3000, date(2015, 5, 1), {"soda": 1, "eggs": 1})
        self.assertEqual(self.analytics.also_bought("soda", 1), [])
        self.analytics.refresh_graph()
        self.assertEqual(self.analytics.also_bought("soda", 1), [("eggs", 1, 50.0)])

    def test_also_bought_is_logged(self):
        with self.assertLogs("src.basket_analytics", level="INFO") as logs:
            self.analytics.also_bought("whole milk", 2)
        self.assertIn("Also bought with whole milk: 2 items", logs.output[0])


class TestSummariseRecords(AnalyticsTestCase):
    """M20: summary of a filtered search."""

    def test_summarise_member_search(self):
        records = self.repository.find_by_member(1000)
        self.assertEqual(
            BasketAnalytics.summarise_records(records),
            {"records": 5, "baskets": 2, "members": 1, "items": 3, "purchases": 6},
        )

    def test_summarise_item_search(self):
        records = self.repository.find_by_item("whole milk")
        summary = BasketAnalytics.summarise_records(records)
        self.assertEqual(summary["members"], 2)
        self.assertEqual(summary["purchases"], 4)

    def test_summarise_empty_search(self):
        self.assertEqual(
            BasketAnalytics.summarise_records([]),
            {"records": 0, "baskets": 0, "members": 0, "items": 0, "purchases": 0},
        )


class TestEmptyDatabase(EmptyAnalyticsTestCase):
    """With no data, lists are empty and summaries refuse with a clear message."""

    def test_lists_are_empty(self):
        self.assertEqual(self.analytics.daily_activity(), [])
        self.assertEqual(self.analytics.monthly_activity(), [])
        self.assertEqual(self.analytics.common_combinations(5), [])

    def test_member_summary_refused(self):
        with self.assertRaises(ValueError):
            self.analytics.member_activity_summary()

    def test_basket_size_summary_refused(self):
        with self.assertRaises(ValueError):
            self.analytics.basket_size_summary()


if __name__ == "__main__":
    unittest.main()

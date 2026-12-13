"""Tests for InteractiveCharts (S6). No database or Streamlit is needed."""

import unittest
from datetime import date

from src.interactive_charts import InteractiveCharts


class FixedAnalytics:
    """Stands in for BasketAnalytics, returning the same small numbers every time.

    The numbers match the shapes BasketAnalytics returns. An empty instance has no
    baskets at all.
    """

    def __init__(self, empty=False):
        self.empty = empty

    def most_purchased_items(self, limit):
        if limit < 1:
            raise ValueError("The number of items must be at least 1.")
        rows = [("whole milk", 2513, 2363), ("other vegetables", 1903, 1827),
                ("rolls/buns", 1809, 1646)]
        return [] if self.empty else rows[:limit]

    def monthly_activity(self):
        return [] if self.empty else [(date(2015, 3, 1), 2), (date(2015, 4, 1), 1500)]

    def basket_sizes(self):
        # Sizes 2, 2, 2, 4: no basket of 3.
        return [] if self.empty else [2, 4, 2, 2]

    def weekday_month_activity(self):
        if self.empty:
            return []
        grid = [[None] * 12 for _weekday in range(7)]
        grid[0][0] = 20.04  # Monday in January
        grid[6][11] = 25.0  # Sunday in December
        return grid


def source(option):
    """Return the DataFrame a chart draws."""
    return option["dataset"]["source"]


class TestTopItems(unittest.TestCase):
    """Horizontal bars of the most purchased items."""

    def setUp(self):
        self.option = InteractiveCharts(FixedAnalytics()).top_items(2)

    def test_one_row_per_item_most_first(self):
        self.assertEqual(source(self.option)["Item"].tolist(), ["whole milk", "other vegetables"])
        self.assertEqual(source(self.option)["Purchases"].tolist(), [2513, 1903])

    def test_first_item_drawn_at_the_top(self):
        self.assertTrue(self.option["yAxis"]["inverse"])

    def test_hover_shows_purchases_and_baskets(self):
        encode = self.option["series"][0]["encode"]
        self.assertEqual(encode["tooltip"], ["Purchases", "Baskets"])

    def test_title_counts_the_items_shown(self):
        option = InteractiveCharts(FixedAnalytics()).top_items(50)
        self.assertEqual(option["title"]["text"], "Top 3 most purchased items")

    def test_zero_limit_refused(self):
        with self.assertRaises(ValueError):
            InteractiveCharts(FixedAnalytics()).top_items(0)

    def test_no_purchases_refused(self):
        with self.assertRaises(ValueError):
            InteractiveCharts(FixedAnalytics(empty=True)).top_items(5)


class TestMonthlyBaskets(unittest.TestCase):
    """Line of baskets per month, on a time axis, with a zoom slider."""

    def setUp(self):
        self.option = InteractiveCharts(FixedAnalytics()).monthly_baskets()

    def test_one_point_per_month(self):
        self.assertEqual(source(self.option)["Month"].tolist(), [date(2015, 3, 1), date(2015, 4, 1)])
        self.assertEqual(source(self.option)["Baskets"].tolist(), [2, 1500])

    def test_months_on_a_time_axis(self):
        self.assertEqual(self.option["xAxis"]["type"], "time")

    def test_value_axis_not_told_to_skip_zero(self):
        # ECharts starts a value axis at 0 unless "scale" is set.
        self.assertNotIn("scale", self.option["yAxis"])

    def test_has_a_zoom_slider(self):
        self.assertEqual(self.option["dataZoom"][0]["type"], "slider")

    def test_no_baskets_refused(self):
        with self.assertRaises(ValueError):
            InteractiveCharts(FixedAnalytics(empty=True)).monthly_baskets()


class TestBasketSizes(unittest.TestCase):
    """One bar per whole basket size."""

    def setUp(self):
        self.option = InteractiveCharts(FixedAnalytics()).basket_sizes()

    def test_every_size_has_a_bar_even_with_no_basket(self):
        self.assertEqual(source(self.option)["Items in basket"].tolist(), ["2", "3", "4"])
        self.assertEqual(source(self.option)["Baskets"].tolist(), [3, 0, 1])

    def test_title_gives_number_of_baskets(self):
        self.assertEqual(self.option["title"]["text"], "Basket sizes (4 baskets)")

    def test_has_a_zoom_slider(self):
        self.assertEqual(self.option["dataZoom"][0]["type"], "slider")

    def test_no_baskets_refused(self):
        with self.assertRaises(ValueError):
            InteractiveCharts(FixedAnalytics(empty=True)).basket_sizes()


class TestWeekdayMonthHeatmap(unittest.TestCase):
    """Average baskets per day: one cell per weekday and month that has baskets."""

    def setUp(self):
        self.option = InteractiveCharts(FixedAnalytics()).weekday_month_heatmap()

    def test_only_cells_with_baskets_are_drawn(self):
        rows = source(self.option).values.tolist()
        self.assertEqual(rows, [["Jan", "Mon", 20.0], ["Dec", "Sun", 25.0]])

    def test_axes_list_every_month_and_weekday_in_order(self):
        self.assertEqual(len(self.option["xAxis"]["data"]), 12)
        self.assertEqual(self.option["xAxis"]["data"][0], "Jan")
        self.assertEqual(self.option["yAxis"]["data"],
                         ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])

    def test_colour_scale_runs_from_smallest_to_largest_value(self):
        self.assertEqual(self.option["visualMap"]["min"], 20.0)
        self.assertEqual(self.option["visualMap"]["max"], 25.0)

    def test_no_baskets_refused(self):
        with self.assertRaises(ValueError):
            InteractiveCharts(FixedAnalytics(empty=True)).weekday_month_heatmap()


if __name__ == "__main__":
    unittest.main()

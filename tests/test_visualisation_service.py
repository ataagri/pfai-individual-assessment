"""Tests for VisualisationService."""

import os
import tempfile
import unittest
from datetime import date

from matplotlib.dates import num2date

from src.basket_analytics import BasketAnalytics
from src.basket_repository import BasketRepository
from src.item_graph import ItemGraph
from src.visualisation_service import (
    BASKET_SIZES_FILE,
    MONTHLY_BASKETS_FILE,
    CELL_TEXT_COLOUR,
    TOP_ITEMS_FILE,
    WEEKDAY_MONTH_FILE,
    VisualisationService,
)

# Only the data is imported: importing a TestCase class would run its tests twice.
from tests.postgres_test_case import PostgresTestCase
from tests.test_basket_analytics import SAMPLE_ROWS, make_cleaned

# What SAMPLE_ROWS gives, worked out by hand:
# purchases: whole milk 4, bread 2, butter 1, eggs 1, soda 1
# baskets per month: March 2015 2, April 2015 2
# basket sizes: 4, 2, 2, 1

PNG_SIGNATURE = b"\x89PNG"


class ChartTestCase(PostgresTestCase):
    """Give each test a service on a new dataset and a temporary charts folder."""

    rows = SAMPLE_ROWS

    def setUp(self):
        super().setUp()
        dataset_id = self.make_dataset()
        if self.rows:
            self.database.insert_cleaned_data(make_cleaned(self.rows), dataset_id)
        analytics = BasketAnalytics(BasketRepository(self.connection, dataset_id), ItemGraph())

        self.temp_dir = tempfile.TemporaryDirectory()
        # A folder that does not exist yet, to check save_chart() creates it.
        self.charts_dir = os.path.join(self.temp_dir.name, "charts")
        self.service = VisualisationService(analytics, self.charts_dir)

    def tearDown(self):
        self.temp_dir.cleanup()


class TestTopItemsChart(ChartTestCase):
    """Bar chart of the most purchased items."""

    def test_bars_show_purchases_most_first(self):
        axes = self.service.draw_top_items(3).axes[0]
        widths = [bar.get_width() for bar in axes.patches]
        self.assertEqual(widths, [4, 2, 1])

    def test_bars_are_labelled_with_item_names(self):
        axes = self.service.draw_top_items(2).axes[0]
        names = [label.get_text() for label in axes.get_yticklabels()]
        self.assertEqual(names, ["whole milk", "bread"])

    def test_top_item_is_drawn_at_the_top(self):
        axes = self.service.draw_top_items(2).axes[0]
        bottom, top = axes.get_ylim()
        # An inverted y-axis puts the first bar (position 0) at the top.
        self.assertGreater(bottom, top)

    def test_limit_larger_than_items(self):
        axes = self.service.draw_top_items(50).axes[0]
        self.assertEqual(len(axes.patches), 5)

    def test_zero_limit_refused(self):
        with self.assertRaises(ValueError):
            self.service.draw_top_items(0)


class TestMonthlyBasketsChart(ChartTestCase):
    """Line chart of baskets per month."""

    def test_line_shows_baskets_per_month(self):
        line = self.service.draw_monthly_baskets().axes[0].lines[0]
        self.assertEqual(list(line.get_ydata()), [2, 2])

    def test_line_uses_first_day_of_each_month(self):
        line = self.service.draw_monthly_baskets().axes[0].lines[0]
        self.assertEqual(list(line.get_xdata()), [date(2015, 3, 1), date(2015, 4, 1)])

    def test_y_axis_starts_at_zero(self):
        axes = self.service.draw_monthly_baskets().axes[0]
        self.assertEqual(axes.get_ylim()[0], 0)

    def test_x_axis_reads_as_dates(self):
        axes = self.service.draw_monthly_baskets().axes[0]
        left, right = axes.get_xlim()
        self.assertLessEqual(num2date(left).date(), date(2015, 3, 1))
        self.assertGreaterEqual(num2date(right).date(), date(2015, 4, 1))


class TestBasketSizesChart(ChartTestCase):
    """Histogram of basket sizes."""

    def test_one_bar_per_whole_size(self):
        axes = self.service.draw_basket_sizes().axes[0]
        heights = [bar.get_height() for bar in axes.patches]
        # Sizes 1, 2, 3, 4: one basket of 1, two of 2, none of 3, one of 4.
        self.assertEqual(heights, [1, 2, 0, 1])

    def test_each_bar_shows_its_count(self):
        axes = self.service.draw_basket_sizes().axes[0]
        labels = [text.get_text() for text in axes.texts]
        self.assertEqual(labels, ["1", "2", "0", "1"])

    def test_ticks_on_each_size(self):
        axes = self.service.draw_basket_sizes().axes[0]
        self.assertEqual(list(axes.get_xticks()), [1, 2, 3, 4])

    def test_title_gives_number_of_baskets(self):
        axes = self.service.draw_basket_sizes().axes[0]
        self.assertEqual(axes.get_title(), "Basket sizes (4 baskets)")


class TestWeekdayMonthHeatmap(ChartTestCase):
    """M43: average baskets per day, weekdays down, months across.

    Sample days: Sun 15-03-2015 (1 basket), Fri 20-03-2015 (1), Thu 02-04-2015 (2).
    """

    def setUp(self):
        super().setUp()
        self.axes = self.service.draw_weekday_month_heatmap().axes[0]

    def test_cells_hold_the_averages(self):
        cells = self.axes.images[0].get_array()
        self.assertEqual(cells.shape, (7, 12))
        self.assertEqual(cells[6, 2], 1.0)
        self.assertEqual(cells[3, 3], 2.0)

    def test_cells_without_baskets_are_blank(self):
        cells = self.axes.images[0].get_array()
        self.assertTrue(cells.mask[0, 0])

    def test_one_number_per_filled_cell(self):
        self.assertEqual(sorted(text.get_text() for text in self.axes.texts),
                         ["1.0", "1.0", "2.0"])

    def test_axes_are_labelled(self):
        months = [label.get_text() for label in self.axes.get_xticklabels()]
        weekdays = [label.get_text() for label in self.axes.get_yticklabels()]
        self.assertEqual(months[0], "Jan")
        self.assertEqual(len(months), 12)
        self.assertEqual(weekdays, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])

    def test_text_colour_follows_cell_darkness(self):
        self.assertEqual(VisualisationService.cell_text_colour(10, 0, 10), "white")
        self.assertEqual(VisualisationService.cell_text_colour(1, 0, 10), CELL_TEXT_COLOUR)
        self.assertEqual(VisualisationService.cell_text_colour(5, 5, 5), CELL_TEXT_COLOUR)


class TestSaveCharts(ChartTestCase):
    """Saving charts to the folder from config.json."""

    def test_save_chart_creates_folder_and_png(self):
        path = self.service.save_chart(self.service.draw_basket_sizes(), BASKET_SIZES_FILE)
        self.assertEqual(path, os.path.join(self.charts_dir, BASKET_SIZES_FILE))
        with open(path, "rb") as chart_file:
            self.assertEqual(chart_file.read(4), PNG_SIGNATURE)

    def test_save_all_charts_writes_four_files(self):
        paths = self.service.save_all_charts(5)
        self.assertEqual(
            sorted(os.listdir(self.charts_dir)),
            sorted([TOP_ITEMS_FILE, MONTHLY_BASKETS_FILE, BASKET_SIZES_FILE,
                    WEEKDAY_MONTH_FILE]),
        )
        self.assertEqual(len(paths), 4)

    def test_saving_again_replaces_the_file(self):
        self.service.save_all_charts(5)
        self.service.save_all_charts(2)
        self.assertEqual(len(os.listdir(self.charts_dir)), 4)

    def test_png_bytes_is_a_png_and_writes_no_file(self):
        image = VisualisationService.png_bytes(self.service.draw_basket_sizes())
        self.assertEqual(image[:4], PNG_SIGNATURE)
        self.assertFalse(os.path.exists(self.charts_dir))

    def test_saved_chart_is_logged(self):
        with self.assertLogs("src.visualisation_service", level="INFO") as captured:
            self.service.save_chart(self.service.draw_basket_sizes(), BASKET_SIZES_FILE)
        self.assertIn(BASKET_SIZES_FILE, captured.output[0])


class TestEmptyDatabase(ChartTestCase):
    """No data: every chart is refused with a message, and no file is written."""

    rows = []

    def test_top_items_refused(self):
        with self.assertRaises(ValueError):
            self.service.draw_top_items(10)

    def test_monthly_baskets_refused(self):
        with self.assertRaises(ValueError):
            self.service.draw_monthly_baskets()

    def test_basket_sizes_refused(self):
        with self.assertRaises(ValueError):
            self.service.draw_basket_sizes()

    def test_weekday_month_heatmap_refused(self):
        with self.assertRaises(ValueError):
            self.service.draw_weekday_month_heatmap()

    def test_save_all_writes_nothing(self):
        with self.assertRaises(ValueError):
            self.service.save_all_charts(10)
        self.assertFalse(os.path.exists(self.charts_dir))


if __name__ == "__main__":
    unittest.main()

"""Draw the analytics as charts and save them as PNG files."""

import logging
import os

from matplotlib.dates import DateFormatter
from matplotlib.figure import Figure

logger = logging.getLogger(__name__)

# File names inside the charts folder from config.json. Fixed names mean a new run
# replaces the old chart instead of filling the folder with copies.
TOP_ITEMS_FILE = "top_items.png"
MONTHLY_BASKETS_FILE = "monthly_baskets.png"
BASKET_SIZES_FILE = "basket_sizes.png"

# Every chart shows one series, so one colour is enough and no legend is needed.
# Text and gridlines are grey so the data stands out.
BAR_COLOUR = "#257de0"
TEXT_COLOUR = "#666666"
GRID_COLOUR = "#e7e7e7"

FIGURE_SIZE = (9, 5.5)
DPI = 150


class VisualisationService:
    """Turn the numbers from BasketAnalytics into charts saved in the charts folder.

    Each chart has a draw method, which returns a matplotlib Figure, and save_chart()
    writes any figure to a PNG file. Drawing and saving are separate so the tests can
    check what a chart shows without opening an image.
    """

    def __init__(self, analytics, charts_dir):
        """Keep the analytics object and the folder the charts are saved in.

        Args:
            analytics: a BasketAnalytics on the loaded database.
            charts_dir: folder for the PNG files, from config.json.
        """
        self.analytics = analytics
        self.charts_dir = charts_dir

    def draw_top_items(self, limit):
        """Draw a horizontal bar chart of the most purchased items.

        Horizontal bars leave room for long item names such as
        "other vegetables". The most purchased item is at the top.

        Args:
            limit: how many items to show (at least 1).

        Returns:
            matplotlib.figure.Figure

        Raises:
            ValueError: if limit is less than 1 or no item has been purchased.
        """
        top_items = self.analytics.most_purchased_items(limit)
        if not top_items:
            raise ValueError("There are no purchases to chart.")

        names = [row[0] for row in top_items]
        purchases = [row[1] for row in top_items]

        figure = Figure(figsize=FIGURE_SIZE)
        axes = figure.subplots()
        bars = axes.barh(names, purchases, color=BAR_COLOUR, height=0.6)
        # The bars are drawn bottom to top, so flip the axis to put the top item first.
        axes.invert_yaxis()
        # A number on each bar, so staff can read exact counts, not estimate them.
        axes.bar_label(bars, fmt="{:,.0f}", padding=3, color=TEXT_COLOUR)
        axes.set_title(f"Top {len(top_items)} most purchased items")
        axes.set_xlabel("Purchases (repeat purchases included)")
        self.style_axes(axes, "x")
        figure.tight_layout()
        return figure

    def draw_monthly_baskets(self):
        """Draw a line chart of the number of baskets in each month.

        The y-axis starts at 0, so a small change between months is not drawn
        as a steep rise or fall.

        Returns:
            matplotlib.figure.Figure

        Raises:
            ValueError: if there are no baskets.
        """
        monthly = self.analytics.monthly_activity()
        if not monthly:
            raise ValueError("There are no baskets to chart.")

        months = [row[0] for row in monthly]
        baskets = [row[1] for row in monthly]

        figure = Figure(figsize=FIGURE_SIZE)
        axes = figure.subplots()
        axes.plot(months, baskets, color=BAR_COLOUR, linewidth=2, marker="o", markersize=4)
        axes.set_ylim(bottom=0)
        axes.xaxis.set_major_formatter(DateFormatter("%b %Y"))
        figure.autofmt_xdate()
        axes.set_title("Baskets per month")
        axes.set_ylabel("Baskets")
        self.style_axes(axes, "y")
        figure.tight_layout()
        return figure

    def draw_basket_sizes(self):
        """Draw a histogram of basket sizes (items bought per basket).

        Each bar is one whole size (2 items, 3 items, ...), because a basket
        cannot hold 2.5 items.

        Returns:
            matplotlib.figure.Figure

        Raises:
            ValueError: if there are no baskets.
        """
        sizes = self.analytics.basket_sizes()
        if not sizes:
            raise ValueError("There are no baskets to chart.")

        smallest = min(sizes)
        largest = max(sizes)
        # One bin per whole size; the last edge is largest + 1 so the largest size
        # gets its own bin. align="left" centres each bar on its size.
        size_bins = range(smallest, largest + 2)

        figure = Figure(figsize=FIGURE_SIZE)
        axes = figure.subplots()
        _counts, _edges, bars = axes.hist(
            sizes, bins=size_bins, align="left", rwidth=0.8, color=BAR_COLOUR
        )
        # Two thirds of baskets hold 2 items, so the large sizes are too short to see;
        # the counts on top show them, including sizes with no basket at all.
        axes.bar_label(bars, fmt="{:,.0f}", padding=3, color=TEXT_COLOUR)
        axes.set_xticks(range(smallest, largest + 1))
        axes.set_title(f"Basket sizes ({len(sizes):,} baskets)")
        axes.set_xlabel("Items in the basket (repeat purchases included)")
        axes.set_ylabel("Number of baskets")
        self.style_axes(axes, "y")
        figure.tight_layout()
        return figure

    @staticmethod
    def style_axes(axes, grid_axis):
        """Give a chart the same quiet look as the others.

        Args:
            axes: the matplotlib Axes to style.
            grid_axis: "x" or "y", the axis that carries the values; light gridlines
                are drawn across it to help read the values.
        """
        axes.spines["top"].set_visible(False)
        axes.spines["right"].set_visible(False)
        axes.tick_params(colors=TEXT_COLOUR)
        axes.grid(axis=grid_axis, color=GRID_COLOUR)
        # Keep the gridlines behind the bars and lines.
        axes.set_axisbelow(True)

    def save_chart(self, figure, file_name):
        """Save a figure as a PNG file in the charts folder.

        Creates the folder if it does not exist yet.

        Args:
            figure: a matplotlib Figure from one of the draw methods.
            file_name: the file name, for example TOP_ITEMS_FILE.

        Returns:
            str: the path of the saved file.
        """
        os.makedirs(self.charts_dir, exist_ok=True)
        chart_path = os.path.join(self.charts_dir, file_name)
        figure.savefig(chart_path, dpi=DPI)
        logger.info("Saved chart %s", chart_path)
        return chart_path

    def save_all_charts(self, limit):
        """Draw and save the three charts.

        Args:
            limit: how many items the top items chart shows (at least 1).

        Returns:
            list of str: the paths of the saved files.

        Raises:
            ValueError: if limit is less than 1 or there is no data to chart.
        """
        return [
            self.save_chart(self.draw_top_items(limit), TOP_ITEMS_FILE),
            self.save_chart(self.draw_monthly_baskets(), MONTHLY_BASKETS_FILE),
            self.save_chart(self.draw_basket_sizes(), BASKET_SIZES_FILE),
        ]

"""Draw the analytics as charts and save them as PNG files."""

import io
import logging
import os

from matplotlib.dates import DateFormatter
from matplotlib.figure import Figure

from src.basket_analytics import MONTH_NAMES, WEEKDAY_NAMES

logger = logging.getLogger(__name__)

# File names inside the charts folder from config.json. Fixed names mean a new run
# replaces the old chart instead of filling the folder with copies.
TOP_ITEMS_FILE = "top_items.png"
MONTHLY_BASKETS_FILE = "monthly_baskets.png"
BASKET_SIZES_FILE = "basket_sizes.png"
WEEKDAY_MONTH_FILE = "weekday_month_heatmap.png"

# Every chart shows one series, so one colour is enough and no legend is needed.
# Text and gridlines are grey so the data stands out. BAR_COLOUR is also the web app's
# primaryColor and chartCategoricalColors in .streamlit/config.toml, so the PNG charts,
# the interactive charts and the buttons match.
BAR_COLOUR = "#1d6fd6"
TEXT_COLOUR = "#666666"
GRID_COLOUR = "#e7e7e7"

# The heatmap shows one quantity, so one hue from light (few baskets) to dark (many).
HEATMAP_COLOURS = "Blues"
# Cells darker than this share of the scale get white text, the others near-black:
# the grey TEXT_COLOUR is too faint on the middle blues.
DARK_CELL_SHARE = 0.6
CELL_TEXT_COLOUR = "#222222"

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

    def draw_weekday_month_heatmap(self):
        """Draw a heatmap of the average baskets per day for each weekday in each month.

        Rows are weekdays, columns months (both years combined). The colour scale
        starts at the smallest value, not 0, because the cells differ by a few
        baskets a day and from 0 they would all look the same; the number in each
        cell gives the exact value.

        Returns:
            matplotlib.figure.Figure

        Raises:
            ValueError: if there are no baskets.
        """
        grid = self.analytics.weekday_month_activity()
        if not grid:
            raise ValueError("There are no baskets to chart.")

        values = []
        cells = []
        for row in grid:
            # imshow needs numbers; NaN leaves a cell with no baskets blank.
            cells.append([float("nan") if value is None else value for value in row])
            values.extend(value for value in row if value is not None)

        figure = Figure(figsize=FIGURE_SIZE)
        axes = figure.subplots()
        image = axes.imshow(cells, cmap=HEATMAP_COLOURS, aspect="auto")
        lowest = min(values)
        highest = max(values)
        for weekday, row in enumerate(grid):
            for month, value in enumerate(row):
                if value is not None:
                    axes.text(month, weekday, f"{value:.1f}", ha="center", va="center",
                              fontsize=8, color=self.cell_text_colour(value, lowest, highest))
        colour_bar = figure.colorbar(image, ax=axes)
        colour_bar.set_label("Average baskets per day", color=TEXT_COLOUR)
        colour_bar.ax.tick_params(colors=TEXT_COLOUR)
        axes.set_xticks(range(len(MONTH_NAMES)), MONTH_NAMES)
        axes.set_yticks(range(len(WEEKDAY_NAMES)), WEEKDAY_NAMES)
        axes.tick_params(colors=TEXT_COLOUR, length=0)
        for spine in axes.spines.values():
            spine.set_visible(False)
        axes.set_title("Average baskets per day, by weekday and month")
        figure.tight_layout()
        return figure

    @staticmethod
    def cell_text_colour(value, lowest, highest):
        """Return white for a dark heatmap cell and near-black for a light one."""
        if highest == lowest:
            return CELL_TEXT_COLOUR
        if (value - lowest) / (highest - lowest) > DARK_CELL_SHARE:
            return "white"
        return CELL_TEXT_COLOUR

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

    @staticmethod
    def png_bytes(figure):
        """Return a figure as PNG file contents, for the web app's download buttons.

        Nothing is written to disk, so web users never fill the server's charts folder.

        Args:
            figure: a matplotlib Figure from one of the draw methods.

        Returns:
            bytes: the PNG image.
        """
        buffer = io.BytesIO()
        figure.savefig(buffer, format="png", dpi=DPI)
        return buffer.getvalue()

    def save_all_charts(self, limit):
        """Draw and save the four charts.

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
            self.save_chart(self.draw_weekday_month_heatmap(), WEEKDAY_MONTH_FILE),
        ]

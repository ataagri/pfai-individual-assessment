"""Describe the analytics as interactive Apache ECharts charts for the web app (S6)."""

from collections import Counter

import pandas as pd

from src.basket_analytics import MONTH_NAMES, WEEKDAY_NAMES

# Number formats that Streamlit applies inside ECharts, as in st.metric: "%,d" shows
# 1234 as 1,234. ECharts itself would need a JavaScript function for this.
COUNT_FORMAT = "%,d"
DAILY_FORMAT = "%.1f"

# A zoom slider under the chart, for the charts along an axis of time or size. Zooming
# with the mouse wheel is left off, because it would stop the page from scrolling.
ZOOM_SLIDER = [{"type": "slider"}]


class InteractiveCharts:
    """Turn the numbers from BasketAnalytics into ECharts option dictionaries.

    Each method returns the option for one chart: a plain dict that the web app passes
    to st.echarts_chart, which adds hover values and the theme's colours. Nothing here
    imports Streamlit, so the tests check a chart's data without a browser. The same
    four charts are drawn as PNG files by VisualisationService.
    """

    def __init__(self, analytics):
        """Keep the analytics object the charts read from.

        Args:
            analytics: a BasketAnalytics on one dataset.
        """
        self.analytics = analytics

    def top_items(self, limit):
        """Return a horizontal bar chart of the most purchased items, the top one first.

        Hovering a bar shows its purchases and the number of baskets it is in.

        Args:
            limit: how many items to show (at least 1).

        Returns:
            dict: the ECharts option.

        Raises:
            ValueError: if limit is less than 1 or no item has been purchased.
        """
        top_items = self.analytics.most_purchased_items(limit)
        if not top_items:
            raise ValueError("There are no purchases to chart.")

        frame = pd.DataFrame(top_items, columns=["Item", "Purchases", "Baskets"])
        return {
            "title": {"text": f"Top {len(frame)} most purchased items"},
            "tooltip": {"trigger": "axis", "valueFormatter": COUNT_FORMAT},
            "dataset": {"source": frame},
            "xAxis": {"type": "value", "name": "Purchases"},
            # inverse puts the first row, the most purchased item, at the top.
            "yAxis": {"type": "category", "inverse": True},
            "series": [{
                "type": "bar",
                "encode": {"x": "Purchases", "y": "Item", "tooltip": ["Purchases", "Baskets"]},
                "label": {"show": True, "position": "right", "formatter": COUNT_FORMAT},
            }],
        }

    def monthly_baskets(self):
        """Return a line chart of the number of baskets in each month, with a zoom slider.

        The value axis starts at 0 (the ECharts default), so a small change between
        months is not drawn as a steep rise or fall.

        Returns:
            dict: the ECharts option.

        Raises:
            ValueError: if there are no baskets.
        """
        monthly = self.analytics.monthly_activity()
        if not monthly:
            raise ValueError("There are no baskets to chart.")

        frame = pd.DataFrame(monthly, columns=["Month", "Baskets"])
        return {
            "title": {"text": "Baskets per month"},
            "tooltip": {"trigger": "axis", "valueFormatter": COUNT_FORMAT},
            "dataset": {"source": frame},
            "xAxis": {"type": "time"},
            "yAxis": {"type": "value", "name": "Baskets"},
            "series": [{"type": "line", "encode": {"x": "Month", "y": "Baskets"}}],
            "dataZoom": ZOOM_SLIDER,
        }

    def basket_sizes(self):
        """Return a bar chart of how many baskets hold each number of items.

        Every size from the smallest to the largest gets a bar, a size with no basket
        included, as in the PNG histogram. The zoom slider lets the user look at the
        large sizes, which are too short to see next to the 2-item baskets.

        Returns:
            dict: the ECharts option.

        Raises:
            ValueError: if there are no baskets.
        """
        sizes = self.analytics.basket_sizes()
        if not sizes:
            raise ValueError("There are no baskets to chart.")

        counts = Counter(sizes)
        rows = [(size, counts[size]) for size in range(min(sizes), max(sizes) + 1)]
        frame = pd.DataFrame(rows, columns=["Items in basket", "Baskets"])
        # A category axis reads a number as a position, so the sizes become labels.
        frame["Items in basket"] = frame["Items in basket"].astype(str)
        return {
            "title": {"text": f"Basket sizes ({len(sizes):,} baskets)"},
            "tooltip": {"trigger": "axis", "valueFormatter": COUNT_FORMAT},
            "dataset": {"source": frame},
            "xAxis": {"type": "category", "name": "Items"},
            "yAxis": {"type": "value", "name": "Baskets"},
            "series": [{
                "type": "bar",
                "encode": {"x": "Items in basket", "y": "Baskets"},
                "label": {"show": True, "position": "top", "formatter": COUNT_FORMAT},
            }],
            "dataZoom": ZOOM_SLIDER,
        }

    def weekday_month_heatmap(self):
        """Return a heatmap of the average baskets per day for each weekday and month.

        As in the PNG, the colour scale runs from the smallest value to the largest,
        not from 0, and a weekday-month with no baskets is left blank. The theme's
        sequential palette colours the cells.

        Returns:
            dict: the ECharts option.

        Raises:
            ValueError: if there are no baskets.
        """
        grid = self.analytics.weekday_month_activity()
        if not grid:
            raise ValueError("There are no baskets to chart.")

        rows = []
        for weekday, row in enumerate(grid):
            for month, value in enumerate(row):
                if value is not None:
                    rows.append((MONTH_NAMES[month], WEEKDAY_NAMES[weekday], round(value, 1)))
        frame = pd.DataFrame(rows, columns=["Month", "Weekday", "Baskets per day"])
        return {
            "title": {"text": "Average baskets per day, by weekday and month"},
            # {@Weekday} and {@[2]} are filled in by Streamlit from the hovered row.
            "tooltip": {"formatter": "{@Weekday} in {@Month}: {@[2]} baskets a day"},
            "dataset": {"source": frame},
            # The axes list every weekday and month, so the grid keeps its order and
            # shape even when a cell is blank.
            "xAxis": {"type": "category", "data": list(MONTH_NAMES)},
            "yAxis": {"type": "category", "data": list(WEEKDAY_NAMES), "inverse": True},
            "visualMap": {
                "min": frame["Baskets per day"].min(),
                "max": frame["Baskets per day"].max(),
                "calculable": True,
                "orient": "horizontal",
                "left": "center",
                "bottom": 0,
            },
            "series": [{
                "type": "heatmap",
                "encode": {"x": "Month", "y": "Weekday", "value": "Baskets per day"},
                "label": {"show": True, "formatter": DAILY_FORMAT},
            }],
        }

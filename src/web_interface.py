"""Streamlit pages that let the user run every feature of the system in a browser."""

import logging
import math
from datetime import date

import pandas as pd
import psycopg
import streamlit as st

from src.basket_analytics import MONTH_NAMES, SEGMENT_NAMES, SEGMENT_RULES, WEEKDAY_NAMES
from src.data_loader import DataLoader
from src.dataset_manager import MAX_DATASETS, SAMPLE_DATASET_NAME
from src.user_interface import LARGEST_ID, LARGEST_QUANTITY, LARGEST_YEAR, UserInterface
from src.visualisation_service import (
    BASKET_SIZES_FILE,
    MONTHLY_BASKETS_FILE,
    TOP_ITEMS_FILE,
    WEEKDAY_MONTH_FILE,
    VisualisationService,
)

logger = logging.getLogger(__name__)

# Column labels shown above each table, used for sorting and as the CSV header.
RECORD_LABELS = ("Basket", "Member", "Date", "Item", "Quantity")
ITEM_LABELS = ("Item", "Purchases", "Baskets")
MEMBER_LABELS = ("Member", "Baskets", "Purchases")
MONTH_LABELS = ("Month", "Baskets")
SIZE_LABELS = ("Items in basket", "Baskets")
WEEKDAY_LABELS = ("Weekday",) + MONTH_NAMES
TREND_LABELS = ("Item", "First year share %", "Second year share %", "Change (points)")
SEGMENT_LABELS = ("Segment", "Members", "Share %", "Mean days since last basket",
                  "Mean baskets", "Mean items per basket")
SEGMENT_MEMBER_LABELS = ("Member", "Days since last basket", "Baskets", "Items per basket")
REPEAT_LABELS = ("Item", "Buyers", "Bought again", "Share %", "Median days between")
PAIR_LABELS = ("First item", "Second item", "Shared baskets", "Share of all baskets %", "Lift")
LIFT_PAIR_LABELS = ("First item", "Second item", "Shared baskets", "Lift")
RELATED_LABELS = ("Item", "Shared baskets", "Share of baskets with the item %", "Lift")
STEP_LABELS = ("Item", "Steps", "Reached from")
CONNECTED_LABELS = ("Item", "Linked items", "Shared baskets")
DATASET_LABELS = ("Name", "Source", "Created")
SOURCE_NAMES = {"sample": "Copy of the sample", "upload": "Uploaded CSV"}

# How table columns are shown (M52). Only the display changes: sorting and the CSV
# download keep the plain values. Columns not listed are formatted by their type.
DATE_FORMATS = {"Date": "DD-MM-YYYY", "Month": "MMM YYYY", "Created": "DD-MM-YYYY"}
PERCENT_FORMAT = "%.2f%%"
NUMBER_FORMATS = {
    # Ids are names, not amounts: member 1808, not 1,808.
    "Basket": "%d",
    "Member": "%d",
    "First year share %": PERCENT_FORMAT,
    "Second year share %": PERCENT_FORMAT,
    "Change (points)": "%+.2f",
    "Share %": PERCENT_FORMAT,
    "Share of all baskets %": PERCENT_FORMAT,
    "Share of baskets with the item %": PERCENT_FORMAT,
}
COUNT_FORMAT = "%,d"
DECIMAL_FORMAT = "%.2f"

PAGE_SIZES = (25, 50, 100, 500)
ASCENDING = ":material/arrow_upward: Ascending"
DESCENDING = ":material/arrow_downward: Descending"
SHARED_BASKETS = "Shared baskets"
LIFT = "Lift"
RISING = "Rising most"
FALLING = "Falling most"

# Pages: the URL path of each page that other code refers to.
HOME_PAGE = "overview"
DATASETS_PAGE = "datasets"

# Keys of the tab groups in st.session_state; the tests use them to open a tab.
ITEMS_TABS = "items_tabs"
MEMBERS_TABS = "members_tabs"
ACTIVITY_TABS = "activity_tabs"
GRAPH_TABS = "graph_tabs"
CHARTS_TABS = "charts_tabs"
BASKETS_TABS = "baskets_tabs"
DATASETS_TABS = "datasets_tabs"

# Other keys in st.session_state, which keeps values between the reruns of one session.
RECORDS_KEY = "records_result"
MESSAGE_KEY = "message"
# The dataset chosen in the sidebar, and the objects built for it (M53).
DATASET_KEY = "dataset_id"
SERVICES_KEY = "dataset_services"
# A dataset to switch to on the next run. DATASET_KEY belongs to the sidebar widget, and
# Streamlit refuses a change to a widget's value after the widget is drawn.
NEXT_DATASET_KEY = "next_dataset_id"

# The one-time choice after the first login (M46), and the same choice on the Datasets page.
WELCOME_CHOICES = ("Start with the sample dataset", "Start with your own dataset")
ADD_CHOICES = ("Copy of the sample dataset", "Upload your own CSV file")
MAX_NAME_LENGTH = 60

# The date picker allows only ten years either side of today unless told otherwise,
# which would hide the 2014 and 2015 data.
EARLIEST_DATE = date(1900, 1, 1)
LATEST_DATE = date(2100, 12, 31)
DATE_FORMAT = "DD-MM-YYYY"

# Rare pairs give a high lift by chance; 30 shared baskets is the example the CLI offers.
DEFAULT_MIN_SHARED = 30
DEFAULT_STEPS = 2
LARGEST_CHART_ITEMS = 50
OVERVIEW_ITEMS = 10
OVERVIEW_PAIRS = 5

# Pixel widths that keep short inputs and full-width charts from filling a wide screen.
INPUT_WIDTH = 220
ITEM_WIDTH = 320
CHART_WIDTH = 900
CHART_HEIGHT = 420
# A horizontal bar chart grows with its bars: the title and axis take CHART_EDGES
# pixels, each bar BAR_SPACE, so 50 item names do not overlap.
CHART_EDGES = 100
BAR_SPACE = 24


class WebInterface:
    """Draw the web pages, read the user's choices and call the other classes.

    Like UserInterface, it holds no data logic: every search, change, statistic and
    chart is a call to an object passed into __init__. Its own job is the page layout,
    and showing every result in a table the user can sort, page through and download.

    Streamlit runs the whole script again after every click, so nothing is kept in
    this object between clicks; values that must survive go in st.session_state.

    The user only ever reaches their own datasets: the sidebar offers only the
    datasets DatasetManager lists for their user_id, and any other value is replaced
    by their oldest dataset (M48).
    """

    def __init__(self, user, make_services, top_n):
        """Keep the logged-in user's objects; the dataset's objects are made in run().

        Args:
            user: dict from streamlit_app.build_user(), with keys "user_id", "email",
                "can_log_out", "database", "accounts", "datasets", "loader" (the
                sample CSV) and "cleaner".
            make_services: function that takes a dataset_id and returns the objects
                for that dataset, as main.build_services() does.
            top_n: how many rows the ranked lists show at first, from config.json.
        """
        self.user_id = user["user_id"]
        self.email = user["email"]
        self.can_log_out = user["can_log_out"]
        self.database = user["database"]
        self.accounts = user["accounts"]
        self.datasets = user["datasets"]
        self.loader = user["loader"]
        self.cleaner = user["cleaner"]
        self.make_services = make_services
        self.top_n = top_n
        # Set by choose_dataset(); None while the user has no dataset.
        self.dataset = None
        self.repository = None
        self.analytics = None
        self.visualiser = None
        self.charts = None

    # ----- Navigation -----

    def run(self, start_page=HOME_PAGE):
        """Draw the navigation and the chosen page; report a refused value instead of crashing.

        A user who has not yet chosen how to start sees only the welcome page (M46).
        Every class raises ValueError for a value it refuses, so this one handler
        covers all pages, as UserInterface.run_action does for the menu.

        Args:
            start_page: URL path of the page shown when the app opens. The tests pass
                other pages, because AppTest cannot click a link in the navigation.
        """
        self.show_account()
        if self.accounts.needs_onboarding(self.user_id):
            self.welcome_page()
            return
        self.choose_dataset()
        page = st.navigation(self.pages(start_page))
        st.title(page.title, icon=page.icon, anchor=False)
        self.show_message()
        try:
            page.run()
        except ValueError as error:
            logger.warning("%s page refused: %s", page.title, error)
            st.error(f"Not done: {error}", icon=":material/error:")

    def pages(self, start_page):
        """Return the navigation menu as {section: [st.Page, ...]}, grouped by task.

        With no dataset, or one without baskets, there is nothing to analyse, so only
        the Datasets page is offered.
        """
        datasets = self.make_page(
            self.datasets_page, "Datasets", ":material/database:", DATASETS_PAGE,
            start_page, "See what your dataset holds; add, switch or delete datasets.",
        )
        if self.dataset is None or self.repository.get_totals()["baskets"] == 0:
            return {"": [datasets]}
        overview = self.make_page(
            self.overview_page, "Overview", ":material/dashboard:", HOME_PAGE, start_page,
            "Key figures, the main charts and the strongest patterns at a glance.",
        )
        records = self.make_page(
            self.records_page, "Records", ":material/search:", "records", start_page,
            "Search the purchase records with up to ten filters and download the result.",
        )
        charts = self.make_page(
            self.charts_page, "Charts", ":material/bar_chart:", "charts", start_page,
            "The four report charts, each downloadable as a PNG file.",
        )
        items = self.make_page(
            self.items_page, "Items", ":material/category:", "items", start_page,
            "Most and least purchased items, items rising or falling, items bought again.",
        )
        members = self.make_page(
            self.members_page, "Members", ":material/group:", "members", start_page,
            "The most active members and the member segments.",
        )
        activity = self.make_page(
            self.activity_page, "Activity", ":material/calendar_month:", "activity",
            start_page, "Baskets per month, by weekday and month, and basket sizes.",
        )
        graph = self.make_page(
            self.item_graph_page, "Item graph", ":material/hub:", "item-graph", start_page,
            "Items bought together: pairs, also bought, linked items and lift.",
        )
        baskets = self.make_page(
            self.baskets_page, "Baskets", ":material/shopping_basket:", "baskets",
            start_page, "Find a basket and change it, or add a new basket.",
        )
        return {
            "": [overview],
            "Explore": [records, charts],
            "Analyse": [items, members, activity, graph],
            "Manage": [baskets, datasets],
        }

    def show_account(self):
        """Show who is logged in, and a log-out button when there is a real login."""
        with st.sidebar:
            st.caption(f"Logged in as {self.email}")
            if self.can_log_out and st.button("Log out", icon=":material/logout:"):
                logger.info("User %s logged out", self.user_id)
                st.logout()

    def choose_dataset(self):
        """Show the user's datasets in the sidebar and open the one chosen (M53).

        The options come only from the user's own datasets, so a dataset_id from
        another account can never be chosen. A dataset that was just deleted falls back
        to the user's oldest dataset.
        """
        datasets = self.datasets.list_datasets(self.user_id)
        if not datasets:
            self.dataset = None
            return
        by_id = {dataset[0]: dataset for dataset in datasets}
        names = {dataset_id: dataset[1] for dataset_id, dataset in by_id.items()}
        requested = st.session_state.pop(NEXT_DATASET_KEY, None)
        if requested in by_id:
            st.session_state[DATASET_KEY] = requested
        if st.session_state.get(DATASET_KEY) not in by_id:
            st.session_state[DATASET_KEY] = datasets[0][0]
        dataset_id = st.sidebar.selectbox("Dataset", list(by_id), format_func=names.get,
                                          key=DATASET_KEY)
        self.use_dataset(by_id[dataset_id])

    def use_dataset(self, dataset):
        """Point the pages at one dataset, building its objects only when it changes.

        The objects are kept in st.session_state, because building the item graph on
        every click would be slow.

        Args:
            dataset: a (dataset_id, name, source, created_at) row from list_datasets().
        """
        self.dataset = dataset
        services = st.session_state.get(SERVICES_KEY)
        if services is None or services["repository"].dataset_id != dataset[0]:
            services = self.make_services(dataset[0])
            st.session_state[SERVICES_KEY] = services
            # A stored search belongs to the dataset it was run on.
            st.session_state.pop(RECORDS_KEY, None)
            logger.info("User %s opened dataset %s", self.user_id, dataset[0])
        self.repository = services["repository"]
        self.analytics = services["analytics"]
        self.visualiser = services["visualiser"]
        self.charts = services["charts"]

    @staticmethod
    def make_page(method, title, icon, url_path, start_page, summary):
        """Return an st.Page for one page method.

        Args:
            method: the WebInterface method that draws the page.
            title: the name in the menu and the browser tab.
            icon: a Material Symbols icon, ":material/name:".
            url_path: the page's address after the app's own.
            start_page: the URL path of the page to open first.
            summary: the tooltip in the menu.

        Returns:
            streamlit.navigation.page.StreamlitPage
        """
        return st.Page(method, title=title, icon=icon, url_path=url_path, help=summary,
                       default=url_path == start_page)

    @staticmethod
    def show_views(views, key):
        """Show a page's views as tabs and run only the open one.

        on_change="rerun" makes each tab report whether it is open; without it the
        hidden tabs would run their queries on every click too.

        Args:
            views: {tab label: method that draws the view}.
            key: the tab group's key in st.session_state.
        """
        tabs = st.tabs(list(views), key=key, on_change="rerun")
        for tab, show_view in zip(tabs, views.values()):
            if tab.open:
                with tab:
                    show_view()

    def show_message(self):
        """Show, once, the message an action left before the page was redrawn."""
        message = st.session_state.pop(MESSAGE_KEY, None)
        if message is not None:
            st.success(message, icon=":material/check_circle:")

    def data_changed(self, message):
        """Rebuild the item graph, forget the stored search and redraw the page.

        The graph and the stored search are copies of the data, so without this they
        would still show the data from before the change. st.rerun() redraws the page
        at once, so the totals and tables show the change; the message survives the
        redraw in st.session_state.
        """
        self.analytics.refresh_graph()
        st.session_state.pop(RECORDS_KEY, None)
        st.session_state[MESSAGE_KEY] = message
        st.rerun()

    # ----- Tables: sorting, paging, formats and download (M44, M52) -----

    @staticmethod
    def make_frame(rows, labels):
        """Turn result rows into a DataFrame with the given column labels.

        Decimals are rounded to 2 places for reading; the CSV download has the same
        rounded values the user sees.

        Args:
            rows: tuples from the repository or analytics, in labels order.
            labels: the column labels.

        Returns:
            pandas.DataFrame
        """
        return pd.DataFrame(rows, columns=list(labels)).round(2)

    @staticmethod
    def sort_table(frame, column, descending):
        """Return the table sorted by one column, or unchanged if column is None.

        The SQL query filters, pandas sorts: a column name cannot be a query
        parameter, so the user's choice never reaches the SQL. The sort is stable,
        so rows with equal values keep their original order. Empty values go last.

        Args:
            frame: the whole result, not one page of it.
            column: one of frame's column labels, or None for the original order.
            descending: True for Z to A, largest or newest first.

        Returns:
            pandas.DataFrame
        """
        if column is None:
            return frame
        return frame.sort_values(column, ascending=not descending, kind="stable",
                                 na_position="last")

    @staticmethod
    def page_count(row_count, page_size):
        """Return the number of pages needed for row_count rows; at least 1."""
        return max(1, math.ceil(row_count / page_size))

    @staticmethod
    def page_rows(frame, page, page_size):
        """Return one page of the table: rows (page - 1) * page_size onwards.

        Args:
            frame: the sorted result.
            page: the page number, from 1.
            page_size: rows per page.

        Returns:
            pandas.DataFrame with at most page_size rows.
        """
        start = (page - 1) * page_size
        return frame.iloc[start:start + page_size]

    @staticmethod
    def csv_bytes(frame):
        """Return the whole table as CSV file contents, with a header row."""
        return frame.to_csv(index=False).encode("utf-8")

    @staticmethod
    def column_config(frame):
        """Return how st.dataframe should show each column of the table.

        Dates as DD-MM-YYYY, ids as plain numbers, percentages with a % sign, other
        whole numbers with thousands separators and other decimals with 2 places.

        Args:
            frame: the table to show.

        Returns:
            dict of {column label: st.column_config column}.
        """
        config = {}
        for label in frame.columns:
            if label in DATE_FORMATS:
                config[label] = st.column_config.DateColumn(format=DATE_FORMATS[label])
            elif label in NUMBER_FORMATS:
                config[label] = st.column_config.NumberColumn(format=NUMBER_FORMATS[label])
            elif pd.api.types.is_integer_dtype(frame[label]):
                config[label] = st.column_config.NumberColumn(format=COUNT_FORMAT)
            elif pd.api.types.is_float_dtype(frame[label]):
                config[label] = st.column_config.NumberColumn(format=DECIMAL_FORMAT)
        return config

    def show_frame(self, frame, description):
        """Show a small table as it is, with formatted columns and no controls.

        Args:
            frame: the table.
            description: what the table shows, read out by screen readers.
        """
        st.dataframe(frame, hide_index=True, column_config=self.column_config(frame),
                     alt=description)

    def show_table(self, frame, file_name, description):
        """Show a result with sort, page and download controls, with no row cap.

        Args:
            frame: the whole result, from make_frame().
            file_name: the download's fixed file name, so user input never becomes
                part of a file name.
            description: what the table shows, read out by screen readers.
        """
        if frame.empty:
            st.info("No rows match.", icon=":material/search_off:")
            return
        with self.input_row():
            column = st.selectbox("Sort by", list(frame.columns), index=None,
                                  placeholder="Original order", width=INPUT_WIDTH)
            direction = st.segmented_control(
                "Direction", (ASCENDING, DESCENDING), default=ASCENDING, required=True,
                help="Ascending: A to Z, smallest or oldest first.",
            )
            page_size = st.selectbox("Rows per page", PAGE_SIZES, width=130)
            pages = self.page_count(len(frame), page_size)
            page = 1
            if pages > 1:
                page = st.pagination(pages)
            sorted_frame = self.sort_table(frame, column, direction == DESCENDING)
            st.download_button("Download CSV", self.csv_bytes(sorted_frame),
                               file_name=file_name, mime="text/csv",
                               icon=":material/download:", on_click="ignore",
                               help="Every row, in the order shown.")
        shown = self.page_rows(sorted_frame, page, page_size)
        self.show_frame(shown, description)
        first_row = (page - 1) * page_size + 1
        st.caption(f"Rows {first_row:,} to {first_row + len(shown) - 1:,} of {len(frame):,}")

    # ----- Shared inputs and layout -----

    @staticmethod
    def input_row():
        """Return a row container that lines up labelled inputs and buttons at the bottom."""
        return st.container(horizontal=True, vertical_alignment="bottom")

    @staticmethod
    def show_metrics(metrics):
        """Show {label: value} as a row of bordered metric cards."""
        with st.container(horizontal=True):
            for label, value in metrics.items():
                st.metric(label, value, border=True)

    def ask_item(self, label="Item", width=ITEM_WIDTH):
        """Return the item chosen from this dataset's items, or None if none is chosen yet.

        A drop-down instead of typing means the user never needs an exact name.
        """
        return st.selectbox(label, self.repository.get_item_names(), index=None,
                            placeholder="Choose an item", width=width)

    def ask_count(self, label="How many rows"):
        """Return how many rows a ranked list should show, starting at top_n."""
        return st.number_input(label, min_value=1, max_value=LARGEST_ID, value=self.top_n,
                               step=1, width=INPUT_WIDTH)

    @staticmethod
    def ask_min_shared(label="Fewest shared baskets per pair"):
        """Return the fewest shared baskets a pair or link needs to count."""
        return st.number_input(
            label, min_value=1, max_value=LARGEST_ID, value=DEFAULT_MIN_SHARED, step=1,
            help="Two rare items that share one basket get a very high lift by chance.",
            width=INPUT_WIDTH,
        )

    @staticmethod
    def ask_rank_by():
        """Return SHARED_BASKETS or LIFT: how a list of related items is ranked."""
        return st.segmented_control(
            "Rank by", (SHARED_BASKETS, LIFT), default=SHARED_BASKETS, required=True,
            help="Lift ranks by how much more often than chance two items are bought "
                 "together, so popular items do not top every list.",
        )

    @staticmethod
    def ask_basket_id():
        """Return the basket id typed, or None while the box is empty."""
        return st.number_input("Basket id", min_value=1, max_value=LARGEST_ID, value=None,
                               step=1, placeholder="Type a basket id", width=INPUT_WIDTH)

    @staticmethod
    def ask_date(label, value=None):
        """Return the date picked, or None while it is empty."""
        return st.date_input(label, value=value, min_value=EARLIEST_DATE,
                             max_value=LATEST_DATE, format=DATE_FORMAT)

    @staticmethod
    def ask_optional_number(label, maximum):
        """Return a whole number of at least 1, or None if the box is left empty."""
        return st.number_input(label, min_value=1, max_value=maximum, value=None, step=1,
                               placeholder="Any")

    @staticmethod
    def draw_chart(option, height=CHART_HEIGHT, width="stretch"):
        """Draw an interactive chart from an InteractiveCharts option (S6).

        No alt text is passed: for ECharts, Streamlit then gives screen readers a
        description built from the chart's own title and data, which says more than
        a fixed sentence could.
        """
        st.echarts_chart(option, height=height, width=width)

    @staticmethod
    def bar_chart_height(option):
        """Return a height that gives every bar of a horizontal bar chart room for its label."""
        bars = len(option["dataset"]["source"])
        return max(CHART_HEIGHT, CHART_EDGES + BAR_SPACE * bars)

    def show_chart(self, option, figure, file_name, height=CHART_HEIGHT):
        """Show an interactive chart and a button to download the PNG version of it.

        Args:
            option: the chart from InteractiveCharts.
            figure: the same chart as a matplotlib Figure from VisualisationService,
                so the download matches the report's figures.
            file_name: the PNG file's fixed name.
            height: the chart's height in pixels.
        """
        self.draw_chart(option, height, CHART_WIDTH)
        st.download_button("Download PNG", VisualisationService.png_bytes(figure),
                           file_name=file_name, mime="image/png",
                           icon=":material/download:", on_click="ignore")

    # ----- Overview page (M52) -----

    def overview_page(self):
        """Show the key figures, two charts and the strongest patterns in one screen."""
        totals = self.analytics.get_totals()
        months = self.analytics.monthly_activity()
        st.caption(f"Baskets from {months[0][0]:%B %Y} to {months[-1][0]:%B %Y}. "
                   "Every page in the menu explores one part in detail.")
        self.show_metrics({
            "Baskets": f"{totals['baskets']:,}",
            "Members": f"{totals['members']:,}",
            "Items": f"{totals['items']:,}",
            "Purchases": f"{totals['purchases']:,}",
            "Mean items per basket": f"{self.analytics.basket_size_summary()['mean']:.2f}",
        })
        left, right = st.columns(2)
        top_items = self.charts.top_items(OVERVIEW_ITEMS)
        height = self.bar_chart_height(top_items)
        # Both charts get the same height, so the two boxes line up.
        with left.container(border=True):
            self.draw_chart(self.charts.monthly_baskets(), height)
        with right.container(border=True):
            self.draw_chart(top_items, height)
        left, right = st.columns(2)
        with left.container(border=True, height="stretch"):
            self.show_segment_overview()
        with right.container(border=True, height="stretch"):
            self.show_pair_overview()

    def show_segment_overview(self):
        """Show how many members are in each segment."""
        st.subheader("Member segments", anchor=False)
        frame = self.make_frame(self.analytics.segment_summary()["segments"], SEGMENT_LABELS)
        self.show_frame(frame[["Segment", "Members", "Share %"]], "Members in each segment")
        st.caption("The rules are on the Members page.")

    def show_pair_overview(self):
        """Show the item pairs bought together most above chance."""
        st.subheader("Bought together more than chance", anchor=False)
        rows = self.analytics.strongest_pairs(OVERVIEW_PAIRS, DEFAULT_MIN_SHARED)
        self.show_frame(self.make_frame(rows, LIFT_PAIR_LABELS), "Item pairs with the highest lift")
        st.caption(f"Pairs in at least {DEFAULT_MIN_SHARED} baskets. "
                   f"{UserInterface.lift_note()}")

    # ----- Records page: view, search, filter and export -----

    def records_page(self):
        """Search with any mix of the ten filters (M42) and show every matching record.

        The result is kept in st.session_state, so sorting or paging it does not run
        the query again.
        """
        st.caption("Leave a filter empty to switch it off. With no filters, every record "
                   "is shown.")
        # enter_to_submit=False: with it on, Streamlit draws "Press Enter to submit form"
        # over the text of a focused number box. The same on every form with one.
        with st.form("record_filters", enter_to_submit=False):
            filters = self.ask_record_filters()
            searched = st.form_submit_button("Search", type="primary",
                                             icon=":material/search:")
        if searched:
            records = self.repository.find_records(**filters)
            st.session_state[RECORDS_KEY] = {
                "frame": self.make_frame(records, RECORD_LABELS),
                "summary": self.analytics.summarise_records(records),
            }

        result = st.session_state.get(RECORDS_KEY)
        if result is None:
            return
        summary = result["summary"]
        self.show_metrics({
            "Records found": f"{summary['records']:,}",
            "Baskets": f"{summary['baskets']:,}",
            "Members": f"{summary['members']:,}",
            "Different items": f"{summary['items']:,}",
            "Purchases": f"{summary['purchases']:,}",
        })
        self.show_table(result["frame"], "records.csv", "Purchase records matching the filters")

    def ask_record_filters(self):
        """Draw the filter inputs and return them as find_records() keyword arguments.

        A grid of four columns keeps related filters side by side, and reflows on a
        narrow screen.
        """
        with st.grid(4):
            member_id = self.ask_optional_number("Member number", LARGEST_ID)
            item_name = self.ask_item(width="stretch")
            start_date = self.ask_date("From date")
            end_date = self.ask_date("To date")
            month = st.selectbox("Month (any year)", range(1, 13), index=None,
                                 format_func=self.month_name, placeholder="Any")
            year = self.ask_optional_number("Year", LARGEST_YEAR)
            min_size = self.ask_optional_number("Smallest basket size", LARGEST_ID)
            max_size = self.ask_optional_number("Largest basket size", LARGEST_ID)
            min_purchases = self.ask_optional_number("Fewest purchases of the item", LARGEST_ID)
            max_purchases = self.ask_optional_number("Most purchases of the item", LARGEST_ID)
        return {
            "member_id": member_id,
            "item_name": item_name,
            "start_date": start_date,
            "end_date": end_date,
            "month": month,
            "year": year,
            "min_basket_size": min_size,
            "max_basket_size": max_size,
            "min_item_purchases": min_purchases,
            "max_item_purchases": max_purchases,
        }

    @staticmethod
    def month_name(month):
        """Return the short name of a month number, 1 = Jan."""
        return MONTH_NAMES[month - 1]

    # ----- Charts page -----

    def charts_page(self):
        """Show the four charts, one per tab, each with a PNG download."""
        st.caption("The charts of the report, drawn from the current data. Hover for "
                   "exact values; drag the slider under a chart to zoom in.")
        self.show_views({
            "Most purchased items": self.chart_top_items,
            "Baskets per month": self.chart_monthly_baskets,
            "Basket sizes": self.chart_basket_sizes,
            "Weekday and month": self.chart_weekday_month,
        }, CHARTS_TABS)

    def chart_top_items(self):
        """Draw the most purchased items chart for a chosen number of items."""
        with self.input_row():
            limit = st.number_input("Items", min_value=1, max_value=LARGEST_CHART_ITEMS,
                                    value=self.top_n, step=1, width=INPUT_WIDTH)
        option = self.charts.top_items(limit)
        self.show_chart(option, self.visualiser.draw_top_items(limit), TOP_ITEMS_FILE,
                        self.bar_chart_height(option))

    def chart_monthly_baskets(self):
        """Draw the baskets per month chart."""
        self.show_chart(self.charts.monthly_baskets(), self.visualiser.draw_monthly_baskets(),
                        MONTHLY_BASKETS_FILE)

    def chart_basket_sizes(self):
        """Draw the basket size chart."""
        self.show_chart(self.charts.basket_sizes(), self.visualiser.draw_basket_sizes(),
                        BASKET_SIZES_FILE)

    def chart_weekday_month(self):
        """Draw the weekday by month heatmap."""
        self.show_chart(self.charts.weekday_month_heatmap(),
                        self.visualiser.draw_weekday_month_heatmap(), WEEKDAY_MONTH_FILE)

    # ----- Items page -----

    def items_page(self):
        """Show the item statistics, one per tab."""
        self.show_views({
            "Most purchased": self.show_most_purchased,
            "Least purchased": self.show_least_purchased,
            "Rising and falling": self.show_item_trends,
            "Bought again": self.show_repeat_purchases,
        }, ITEMS_TABS)

    def show_most_purchased(self):
        """Show the most purchased items."""
        with self.input_row():
            count = self.ask_count()
        rows = self.analytics.most_purchased_items(count)
        self.show_table(self.make_frame(rows, ITEM_LABELS), "most_purchased_items.csv",
                        "Most purchased items")

    def show_least_purchased(self):
        """Show the least purchased items."""
        with self.input_row():
            count = self.ask_count()
        rows = self.analytics.least_purchased_items(count)
        self.show_table(self.make_frame(rows, ITEM_LABELS), "least_purchased_items.csv",
                        "Least purchased items")

    def show_item_trends(self):
        """Show the items whose share of baskets rose or fell most between two years."""
        years = sorted(self.analytics.baskets_per_year())
        if len(years) < 2:
            st.info("This needs baskets in at least two different years.",
                    icon=":material/info:")
            return
        with self.input_row():
            first_year = st.selectbox("First year", years, index=0, width=130)
            second_year = st.selectbox("Second year", years, index=len(years) - 1, width=130)
            direction = st.segmented_control("Show", (RISING, FALLING), default=RISING,
                                             required=True)
            count = self.ask_count()
        trends = self.analytics.item_trends(first_year, second_year, count)
        st.caption(f"Share of baskets containing each item, {first_year} against "
                   f"{second_year}.")
        if direction == RISING:
            rows = trends["rising"]
        else:
            rows = trends["falling"]
        self.show_table(self.make_frame(rows, TREND_LABELS), "item_trends.csv",
                        "Items whose share of baskets changed most between two years")

    def show_repeat_purchases(self):
        """Show the items bought again on another day by the most members."""
        with self.input_row():
            count = self.ask_count()
        rows = self.analytics.most_repeated_items(count)
        st.caption("Share: of the members who bought the item, how many bought it on two "
                   "or more days.")
        self.show_table(self.make_frame(rows, REPEAT_LABELS), "repeat_purchases.csv",
                        "Items bought again by the same member")

    # ----- Members page -----

    def members_page(self):
        """Show the member statistics, one per tab."""
        self.show_views({
            "Most active": self.show_members,
            "Segments": self.show_member_segments,
            "Members in a segment": self.show_segment_members,
        }, MEMBERS_TABS)

    def show_members(self):
        """Show the average activity per member and the most active members."""
        summary = self.analytics.member_activity_summary()
        self.show_metrics({
            "Mean baskets per member": f"{summary['mean_baskets']:.1f}",
            "Median baskets": f"{summary['median_baskets']:g}",
            "Mean purchases per member": f"{summary['mean_purchases']:.1f}",
            "Median purchases": f"{summary['median_purchases']:g}",
            "Purchases range": f"{summary['min_purchases']} to {summary['max_purchases']}",
        })
        with self.input_row():
            count = self.ask_count()
        rows = self.analytics.most_active_members(count)
        self.show_table(self.make_frame(rows, MEMBER_LABELS), "most_active_members.csv",
                        "Most active members")

    def show_member_segments(self):
        """Show the size and average profile of each member segment, and the rules."""
        summary = self.analytics.segment_summary()
        st.caption(f"Days are counted back from {summary['reference_day']:%d-%m-%Y}, the "
                   "last basket date.")
        self.show_table(self.make_frame(summary["segments"], SEGMENT_LABELS),
                        "member_segments.csv", "Size and average profile of each segment")
        with st.container(border=True):
            st.markdown("**Rules**, tried in this order; the first that matches decides")
            st.table(dict(SEGMENT_RULES), border="horizontal", width="content",
                     alt="The rule that puts a member in each segment")

    def show_segment_members(self):
        """Ask for a segment and show all its members."""
        rules = dict(SEGMENT_RULES)
        with self.input_row():
            segment = st.selectbox("Segment", SEGMENT_NAMES, width=ITEM_WIDTH)
        st.caption(f"{segment}: {rules[segment]}.")
        rows = [(member_id, days, baskets, size)
                for member_id, _segment, days, baskets, size
                in self.analytics.members_in_segment(segment)]
        self.show_table(self.make_frame(rows, SEGMENT_MEMBER_LABELS), "segment_members.csv",
                        "Members in the chosen segment")

    # ----- Activity page -----

    def activity_page(self):
        """Show the time and basket size statistics, one per tab."""
        self.show_views({
            "Baskets per month": self.show_monthly_activity,
            "Weekday and month": self.show_weekday_month_activity,
            "Basket sizes": self.show_basket_sizes,
        }, ACTIVITY_TABS)

    def show_monthly_activity(self):
        """Show the number of baskets in each month."""
        rows = self.analytics.monthly_activity()
        self.show_table(self.make_frame(rows, MONTH_LABELS), "baskets_per_month.csv",
                        "Number of baskets in each month")

    def show_weekday_month_activity(self):
        """Show the average baskets per day as a weekday by month table."""
        grid = self.analytics.weekday_month_activity()
        st.caption("Average baskets per day; both years are combined. An empty cell means "
                   "no baskets.")
        rows = [[weekday] + values for weekday, values in zip(WEEKDAY_NAMES, grid)]
        self.show_table(self.make_frame(rows, WEEKDAY_LABELS), "baskets_by_weekday_month.csv",
                        "Average baskets per day for each weekday and month")

    def show_basket_sizes(self):
        """Show basket size statistics and how many baskets have each size."""
        summary = self.analytics.basket_size_summary()
        self.show_metrics({
            "Baskets": f"{summary['baskets']:,}",
            "Mean items": f"{summary['mean']:.2f}",
            "Median items": f"{summary['median']:g}",
            "Smallest": f"{summary['min']}",
            "Largest": f"{summary['max']}",
        })
        rows = list(summary["distribution"].items())
        self.show_table(self.make_frame(rows, SIZE_LABELS), "basket_sizes.csv",
                        "How many baskets have each number of items")

    # ----- Item graph page -----

    def item_graph_page(self):
        """Show the item graph questions, one per tab."""
        self.show_views({
            "Item pairs": self.show_item_pairs,
            "Also bought": self.show_also_bought,
            "Within N steps": self.show_items_within_steps,
            "Most connected": self.show_most_connected,
        }, GRAPH_TABS)

    def show_item_pairs(self):
        """Show the item pairs bought together most, by shared baskets or by lift."""
        with self.input_row():
            rank_by = self.ask_rank_by()
            count = self.ask_count()
            if rank_by == LIFT:
                min_shared = self.ask_min_shared()
        st.caption(UserInterface.lift_note())
        if rank_by == LIFT:
            rows = self.analytics.strongest_pairs(count, min_shared)
            self.show_table(self.make_frame(rows, LIFT_PAIR_LABELS), "strongest_pairs.csv",
                            "Item pairs with the highest lift")
        else:
            rows = self.analytics.common_combinations(count)
            self.show_table(self.make_frame(rows, PAIR_LABELS), "common_combinations.csv",
                            "Item pairs bought together in the most baskets")

    def show_also_bought(self):
        """Show what was bought with the chosen item, by shared baskets or by lift."""
        with self.input_row():
            item_name = self.ask_item()
            rank_by = self.ask_rank_by()
            count = self.ask_count()
            if rank_by == LIFT:
                min_shared = self.ask_min_shared()
        if item_name is None:
            st.caption("Choose an item to see what its buyers also bought.")
            return
        st.caption(UserInterface.lift_note())
        if rank_by == LIFT:
            rows = self.analytics.also_bought_by_lift(item_name, count, min_shared)
            file_name = "also_bought_by_lift.csv"
        else:
            rows = self.analytics.also_bought(item_name, count)
            file_name = "also_bought.csv"
        self.show_table(self.make_frame(rows, RELATED_LABELS), file_name,
                        "Items bought with the chosen item")

    def show_items_within_steps(self):
        """Show the items linked to the chosen item within a number of steps."""
        with self.input_row():
            item_name = self.ask_item("Start from item")
            max_steps = st.number_input("Steps (1 = bought in the same basket)", min_value=1,
                                        max_value=LARGEST_ID, value=DEFAULT_STEPS, step=1,
                                        width=INPUT_WIDTH)
            min_shared = self.ask_min_shared("Only follow links shared by at least")
        if item_name is None:
            st.caption("Choose an item to start from.")
            return
        rows = self.analytics.items_within_steps(item_name, max_steps, min_shared)
        self.show_table(self.make_frame(rows, STEP_LABELS), "items_within_steps.csv",
                        "Items linked to the chosen item")

    def show_most_connected(self):
        """Show the items linked to the most others, by count or by shared baskets."""
        with self.input_row():
            rank_by = st.segmented_control("Rank by", ("Linked items", SHARED_BASKETS),
                                           default="Linked items", required=True)
            count = self.ask_count()
        rows = self.analytics.most_connected_items(count, rank_by == SHARED_BASKETS)
        self.show_table(self.make_frame(rows, CONNECTED_LABELS), "most_connected_items.csv",
                        "Items linked to the most other items")

    # ----- Baskets page: view, add, change, delete -----

    def baskets_page(self):
        """Show the basket forms: change an existing basket, or add a new one."""
        self.show_views({
            "Find and change": self.change_basket,
            "Add a basket": self.add_basket,
        }, BASKETS_TABS)

    def change_basket(self):
        """Find a basket by its id, show it, and run the change the user picks."""
        with self.input_row():
            basket_id = self.ask_basket_id()
        if basket_id is None:
            st.caption("Type a basket id to see its items and change it.")
            return
        records = self.find_basket(basket_id)
        if records is None:
            return
        changes = {
            "Add an item": self.add_item_to_basket,
            "Change the date": self.change_basket_date,
            "Change a quantity": self.change_item_quantity,
            "Remove an item": self.remove_item_from_basket,
            "Delete the basket": self.delete_basket,
        }
        change = st.segmented_control("Change", list(changes), default="Add an item",
                                      required=True)
        changes[change](basket_id, records)

    def find_basket(self, basket_id):
        """Show a basket's member, date and items, or say it was not found.

        Returns:
            list of records in RECORD_LABELS order, or None if the basket is not in
            this dataset.
        """
        records = self.repository.get_basket(basket_id)
        if not records:
            st.warning(f"Basket {basket_id} was not found.", icon=":material/warning:")
            return None
        _basket, member_id, basket_date, _item, _quantity = records[0]
        with st.container(border=True):
            st.markdown(f"**Basket {basket_id}**: member {member_id}, "
                        f"{basket_date:%d-%m-%Y}")
            frame = self.make_frame(records, RECORD_LABELS)
            self.show_frame(frame[["Item", "Quantity"]], "Items in the basket")
        return records

    def add_basket(self):
        """Ask for a member, a date and the items with their quantities; save the basket.

        Not an st.form: a quantity box appears for each item as it is chosen, and a
        form would only show them after it is submitted.
        """
        with st.container(border=True):
            with self.input_row():
                member_id = st.number_input("Member number", min_value=1,
                                            max_value=LARGEST_ID, value=None, step=1,
                                            placeholder="Type a member number",
                                            width=INPUT_WIDTH)
                basket_date = self.ask_date("Date")
            item_names = st.multiselect("Items", self.repository.get_item_names())
            items = {}
            with st.grid(4):
                for item_name in item_names:
                    items[item_name] = st.number_input(
                        f"Quantity of {item_name}", min_value=1,
                        max_value=LARGEST_QUANTITY, value=1, step=1,
                    )
            clicked = st.button("Add basket", type="primary", icon=":material/add:")
        if not clicked:
            return
        if member_id is None or basket_date is None or not items:
            st.warning("Choose a member, a date and at least one item.",
                       icon=":material/warning:")
            return
        basket_id = self.repository.add_basket(member_id, basket_date, items)
        self.data_changed(f"Added basket {basket_id} for member {member_id}.")

    @staticmethod
    def ask_item_in_basket(records):
        """Return an item chosen from the basket's own items."""
        return st.selectbox("Item in the basket", [record[3] for record in records],
                            width=ITEM_WIDTH)

    @staticmethod
    def ask_quantity(label):
        """Return a quantity from 1 to LARGEST_QUANTITY."""
        return st.number_input(label, min_value=1, max_value=LARGEST_QUANTITY, value=1,
                               step=1, width=INPUT_WIDTH)

    def add_item_to_basket(self, basket_id, _records):
        """Add an item to the basket; an item already there gets more quantity."""
        with st.form("add_item", enter_to_submit=False):
            with self.input_row():
                item_name = self.ask_item()
                quantity = self.ask_quantity("Quantity")
            submitted = st.form_submit_button("Add item", type="primary",
                                              icon=":material/add:")
        if not submitted:
            return
        if item_name is None:
            st.warning("Choose an item to add.", icon=":material/warning:")
        elif self.repository.add_item_to_basket(basket_id, item_name, quantity):
            self.data_changed(f"Added {quantity} x {item_name} to basket {basket_id}.")
        else:
            st.warning(f"Basket {basket_id} was not found.", icon=":material/warning:")

    def change_basket_date(self, basket_id, _records):
        """Move the basket to another day."""
        with st.form("change_date"):
            new_date = self.ask_date("New date")
            submitted = st.form_submit_button("Change date", type="primary",
                                              icon=":material/event:")
        if not submitted:
            return
        if new_date is None:
            st.warning("Pick the new date.", icon=":material/warning:")
        elif self.repository.update_basket_date(basket_id, new_date):
            self.data_changed(f"Basket {basket_id} moved to {new_date:%d-%m-%Y}.")
        else:
            st.warning(f"Basket {basket_id} was not found.", icon=":material/warning:")

    def change_item_quantity(self, basket_id, records):
        """Set the quantity of an item already in the basket."""
        with st.form("change_quantity", enter_to_submit=False):
            with self.input_row():
                item_name = self.ask_item_in_basket(records)
                quantity = self.ask_quantity("New quantity")
            submitted = st.form_submit_button("Change quantity", type="primary",
                                              icon=":material/edit:")
        if not submitted:
            return
        if self.repository.update_item_quantity(basket_id, item_name, quantity):
            self.data_changed(f"{item_name} in basket {basket_id} set to {quantity}.")
        else:
            st.warning(f"Basket {basket_id} does not contain {item_name}.",
                       icon=":material/warning:")

    def remove_item_from_basket(self, basket_id, records):
        """Remove one item from the basket; the last item cannot be removed."""
        with st.form("remove_item"):
            item_name = self.ask_item_in_basket(records)
            submitted = st.form_submit_button("Remove item", icon=":material/delete:")
        if not submitted:
            return
        if self.repository.remove_item_from_basket(basket_id, item_name):
            self.data_changed(f"Removed {item_name} from basket {basket_id}.")
        else:
            st.warning(f"Basket {basket_id} does not contain {item_name}.",
                       icon=":material/warning:")

    def delete_basket(self, basket_id, _records):
        """Delete the basket once the user has ticked the confirmation."""
        with st.form("delete_basket"):
            confirmed = st.checkbox(f"Yes, delete basket {basket_id}")
            submitted = st.form_submit_button("Delete basket", icon=":material/delete:")
        if not submitted:
            return
        if not confirmed:
            st.warning("Tick the box to confirm the delete.", icon=":material/warning:")
        elif self.repository.delete_basket(basket_id):
            self.data_changed(f"Deleted basket {basket_id}.")
        else:
            st.warning(f"Basket {basket_id} was not found.", icon=":material/warning:")


    # ----- Welcome page (M46) -----

    def welcome_page(self):
        """Ask a new user, once, whether to start with the sample data or their own file."""
        # No st.navigation on this page, so it names the browser tab itself.
        st.set_page_config(page_title="Welcome")
        st.title("Welcome", icon=":material/waving_hand:", anchor=False)
        st.markdown("Choose the data to start with. You can add more datasets later, up to "
                    f"{MAX_DATASETS}, and switch between them in the sidebar.")
        self.add_dataset_form("How do you want to start?", WELCOME_CHOICES)

    # ----- Datasets page (M47, M53) -----

    def datasets_page(self):
        """Show the open dataset, the user's datasets, and the form to add one."""
        if self.dataset is None:
            st.info("You have no datasets. Add one to start.", icon=":material/info:")
            self.show_add_dataset()
            return
        self.show_views({
            "This dataset": self.show_this_dataset,
            "Your datasets": self.show_your_datasets,
            "Add a dataset": self.show_add_dataset,
        }, DATASETS_TABS)

    def show_this_dataset(self):
        """Show what the open dataset holds; a sample copy can be reloaded from the CSV."""
        _dataset_id, name, source, created_at = self.dataset
        st.caption(f"{name}: {SOURCE_NAMES[source].lower()}, created {created_at:%d-%m-%Y}.")
        totals = self.analytics.get_totals()
        if totals["baskets"] == 0 and source == "sample":
            st.info("This dataset is empty. Load the sample data to start.",
                    icon=":material/info:")
        elif totals["baskets"] == 0:
            st.info("This dataset has no baskets left. Delete it on the Your datasets tab, "
                    "or add another.", icon=":material/info:")
        else:
            self.show_metrics({
                "Purchases (CSV rows)": f"{totals['purchases']:,}",
                "Members": f"{totals['members']:,}",
                "Items": f"{totals['items']:,}",
                "Baskets": f"{totals['baskets']:,}",
                "Basket lines": f"{totals['basket_items']:,}",
            })
            st.caption("Basket lines are the item rows in baskets, with repeated purchases "
                       "of an item on the same day merged into one line with a quantity.")
        if source == "sample":
            self.show_reload(totals["baskets"])

    def show_reload(self, basket_count):
        """Offer to load the coursework CSV into this sample copy, replacing its data."""
        with st.container(border=True):
            st.subheader("Load the sample data", anchor=False)
            st.caption("The coursework CSV is checked and cleaned, then stored as this "
                       "dataset.")
            confirmed = True
            if basket_count > 0:
                st.warning("Reloading replaces this dataset with the CSV file. Baskets "
                           "added, changed or deleted here will be lost.",
                           icon=":material/warning:")
                confirmed = st.checkbox("I understand that my changes will be lost")
            if st.button("Load the sample data", type="primary", disabled=not confirmed,
                         icon=":material/upload_file:"):
                self.load_data()

    def show_your_datasets(self):
        """List the user's datasets and let them delete one, after a confirmation."""
        datasets = self.datasets.list_datasets(self.user_id)
        rows = [(name, SOURCE_NAMES[source], created_at.date())
                for _dataset_id, name, source, created_at in datasets]
        self.show_frame(self.make_frame(rows, DATASET_LABELS),
                        "Your datasets, with where each came from and when it was created")
        st.caption(f"{len(datasets)} of the {MAX_DATASETS} datasets you can keep. "
                   "Switch between them in the sidebar.")
        names = {dataset[0]: dataset[1] for dataset in datasets}
        with st.form("delete_dataset"):
            dataset_id = st.selectbox("Dataset to delete", list(names), format_func=names.get,
                                      width=ITEM_WIDTH)
            confirmed = st.checkbox("Yes, delete this dataset and all its baskets")
            submitted = st.form_submit_button("Delete dataset", icon=":material/delete:")
        if not submitted:
            return
        if not confirmed:
            st.warning("Tick the box to confirm the delete.", icon=":material/warning:")
        elif self.datasets.delete_dataset(self.user_id, dataset_id):
            self.datasets_changed(f"Deleted the dataset {names[dataset_id]}.")
        else:
            st.warning("That dataset was not found.", icon=":material/warning:")

    def show_add_dataset(self):
        """Show the form to add a dataset, or a warning when the user is at the limit."""
        if self.datasets.count_datasets(self.user_id) >= MAX_DATASETS:
            st.warning(f"You have {MAX_DATASETS} datasets, the most you can keep. Delete one "
                       "on the Your datasets tab before adding another.",
                       icon=":material/warning:")
            return
        self.add_dataset_form("New dataset from", ADD_CHOICES)

    def add_dataset_form(self, label, choices):
        """Ask for the sample or an uploaded CSV, and a name; create the dataset.

        Not an st.form: the file box appears only when the upload is chosen, and a
        form would show it only after being submitted.

        Args:
            label: the question above the two choices.
            choices: (sample label, upload label), WELCOME_CHOICES or ADD_CHOICES.
        """
        sample_choice, upload_choice = choices
        upload = None
        with st.container(border=True):
            choice = st.segmented_control(label, choices, default=sample_choice,
                                          required=True)
            if choice == upload_choice:
                upload = st.file_uploader(
                    "CSV file", type="csv",
                    help="Columns Member_number, Date (DD-MM-YYYY) and itemDescription, "
                         "like the coursework file. Other columns are ignored.",
                )
                default_name = ""
            else:
                st.caption("Your own copy of the coursework data: add, change and delete "
                           "baskets freely, nobody else sees them.")
                default_name = SAMPLE_DATASET_NAME
            name = st.text_input("Dataset name", value=default_name,
                                 max_chars=MAX_NAME_LENGTH, width=ITEM_WIDTH,
                                 placeholder="For example: Store A, 2016")
            clicked = st.button("Create dataset", type="primary", icon=":material/add:")
        if not clicked:
            return
        if not name:
            st.warning("Give the dataset a name.", icon=":material/warning:")
        elif choice == upload_choice and upload is None:
            st.warning("Choose a CSV file to upload.", icon=":material/warning:")
        else:
            self.create_dataset(name, upload)

    def create_dataset(self, name, upload):
        """Check, clean and store the sample CSV or an upload as a new dataset; open it.

        The uploaded file is read from memory and not kept. A refused file is
        explained and no dataset is created.

        Args:
            name: the dataset's name.
            upload: the uploaded file, or None for a copy of the sample CSV.
        """
        source = "sample" if upload is None else "upload"
        logger.info("Web: user %s creates a dataset from %s", self.user_id, source)
        try:
            report, cleaned = self.prepare_data(upload)
        except FileNotFoundError:
            st.error("The sample file was not found. Check 'raw_csv' in config.json.",
                     icon=":material/error:")
            return
        except ValueError as error:
            st.error(f"The file was not added: {error}", icon=":material/error:")
            return
        try:
            dataset_id, counts = self.datasets.add_dataset(self.user_id, name, source, cleaned)
        except ValueError as error:
            st.error(f"Not added: {error}", icon=":material/error:")
            return
        except psycopg.IntegrityError:
            st.error("The data could not be stored, so no dataset was added.",
                     icon=":material/error:")
            return
        st.session_state[NEXT_DATASET_KEY] = dataset_id
        self.datasets_changed(f"Created {name}. {self.load_message(report, counts)}")

    def prepare_data(self, upload):
        """Load and clean the sample CSV, or an uploaded file.

        Args:
            upload: the uploaded file, or None for the sample CSV.

        Returns:
            tuple: (quality report, cleaned DataFrame).

        Raises:
            FileNotFoundError: if the sample CSV is missing.
            ValueError: if the file is not a usable basket CSV; the message says why.
        """
        loader = self.loader if upload is None else DataLoader(upload)
        with st.spinner("Checking and cleaning the data..."):
            raw_data = loader.load()
            report = self.cleaner.check_quality(raw_data)
            cleaned = self.cleaner.clean(raw_data)
        return report, cleaned

    @staticmethod
    def load_message(report, counts):
        """Return the message that says what was loaded and what cleaning changed."""
        return (
            f"Loaded {report['rows']:,} rows: {counts['members']:,} members, "
            f"{counts['items']:,} items, {counts['baskets']:,} baskets. Before cleaning: "
            f"{report['duplicate_rows']:,} repeated rows (kept as quantity), "
            f"{report['inconsistent_item_names']:,} item names standardised, "
            f"{report['missing_value_rows']:,} rows with missing values, "
            f"{report['invalid_dates']:,} invalid dates."
        )

    def datasets_changed(self, message):
        """Redraw the app after a dataset was added or deleted, keeping the message.

        choose_dataset() then lists the datasets again, opening the new one or, after a
        delete, falling back to the oldest.
        """
        st.session_state[MESSAGE_KEY] = message
        st.rerun()

    def load_data(self):
        """Load, check, clean, save and store the sample CSV in this dataset, as the CLI does.

        A missing or broken CSV is reported and the dataset keeps its old data,
        because insert_cleaned_data runs only after every earlier step succeeded.
        """
        logger.info("Web: load the sample data")
        try:
            raw_data = self.loader.load()
        except FileNotFoundError:
            st.error("The dataset file was not found. Check 'raw_csv' in config.json.",
                     icon=":material/error:")
            return
        report = self.cleaner.check_quality(raw_data)
        cleaned = self.cleaner.clean(raw_data)
        self.cleaner.save(cleaned)
        try:
            counts = self.database.insert_cleaned_data(cleaned, self.repository.dataset_id)
        except psycopg.IntegrityError:
            st.error("The data could not be stored, so the dataset was not changed.",
                     icon=":material/error:")
            return
        self.data_changed(self.load_message(report, counts))

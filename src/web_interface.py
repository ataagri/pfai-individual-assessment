"""Streamlit pages that let the user run every feature of the system in a browser."""

import logging
import math
from datetime import date

import pandas as pd
import psycopg
import streamlit as st

from src.basket_analytics import MONTH_NAMES, SEGMENT_NAMES, SEGMENT_RULES, WEEKDAY_NAMES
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
MONTH_LABELS = ("Month starting", "Baskets")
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

PAGE_SIZES = (25, 50, 100, 500)
ASCENDING = "Ascending: A to Z, smallest or oldest first"
DESCENDING = "Descending: Z to A, largest or newest first"

# Keys in st.session_state, which keeps values between the reruns of one browser session.
RECORDS_KEY = "records_result"
MESSAGE_KEY = "message"

# The date picker allows only ten years either side of today unless told otherwise,
# which would hide the 2014 and 2015 data.
EARLIEST_DATE = date(1900, 1, 1)
LATEST_DATE = date(2100, 12, 31)
DATE_FORMAT = "DD-MM-YYYY"

# Rare pairs give a high lift by chance; 30 shared baskets is the example the CLI offers.
DEFAULT_MIN_SHARED = 30
DEFAULT_STEPS = 2
LARGEST_CHART_ITEMS = 50


class WebInterface:
    """Draw the web pages, read the user's choices and call the other classes.

    Like UserInterface, it holds no data logic: every search, change, statistic and
    chart is a call to an object passed into __init__. Its own job is the page layout,
    and showing every result in a table the user can sort, page through and download.

    Streamlit runs the whole script again after every click, so nothing is kept in
    this object between clicks; values that must survive go in st.session_state.
    """

    def __init__(self, services, top_n):
        """Keep the objects the pages call.

        Args:
            services: dict from main.build_services(), with keys "loader", "cleaner",
                "database", "repository", "analytics" and "visualiser".
            top_n: how many rows the ranked lists show at first, from config.json.
        """
        self.loader = services["loader"]
        self.cleaner = services["cleaner"]
        self.database = services["database"]
        self.repository = services["repository"]
        self.analytics = services["analytics"]
        self.visualiser = services["visualiser"]
        self.top_n = top_n

    # ----- Page choice -----

    def run(self):
        """Show the chosen page and report a refused value instead of crashing.

        Every class raises ValueError for a value it refuses, so this one handler
        covers all pages, as UserInterface.run_action does for the menu.
        """
        pages = self.pages()
        st.sidebar.title("Supermarket baskets")
        choice = st.sidebar.radio("Page", list(pages))
        self.show_message()
        try:
            if choice != "Data" and self.repository.get_totals()["baskets"] == 0:
                st.info("The dataset is empty. Load the sample data on the Data page first.")
                return
            pages[choice]()
        except ValueError as error:
            logger.warning("%s page refused: %s", choice, error)
            st.error(f"Not done: {error}")

    def pages(self):
        """Return the pages as {sidebar label: method}."""
        return {
            "Data": self.data_page,
            "Records": self.records_page,
            "Baskets": self.baskets_page,
            "Statistics": self.statistics_page,
            "Item graph": self.item_graph_page,
            "Charts": self.charts_page,
        }

    def show_message(self):
        """Show, once, the message an action left before the page was redrawn."""
        message = st.session_state.pop(MESSAGE_KEY, None)
        if message is not None:
            st.success(message)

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

    # ----- Tables: sorting, paging and download (M44) -----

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

    def show_table(self, frame, file_name):
        """Show a result with sort, page and download controls, with no row cap.

        Args:
            frame: the whole result, from make_frame().
            file_name: the download's fixed file name, so user input never becomes
                part of a file name.
        """
        if frame.empty:
            st.info("No rows match.")
            return
        sort_box, direction_box, size_box = st.columns(3)
        column = sort_box.selectbox("Sort by", list(frame.columns), index=None,
                                    placeholder="Original order")
        direction = direction_box.selectbox("Direction", (ASCENDING, DESCENDING))
        page_size = size_box.selectbox("Rows per page", PAGE_SIZES)

        sorted_frame = self.sort_table(frame, column, direction == DESCENDING)
        pages = self.page_count(len(frame), page_size)
        page = 1
        if pages > 1:
            # The label holds the page count, so a result with a different number of
            # pages gets a new input that starts again at page 1.
            page = st.number_input(f"Page (1 to {pages:,})", min_value=1, max_value=pages,
                                   value=1, step=1)
        shown = self.page_rows(sorted_frame, page, page_size)
        st.dataframe(shown, hide_index=True, width="stretch")
        first_row = (page - 1) * page_size + 1
        st.caption(f"Rows {first_row:,} to {first_row + len(shown) - 1:,} of {len(frame):,}")
        st.download_button("Download all rows as CSV", self.csv_bytes(sorted_frame),
                           file_name=file_name, mime="text/csv")

    # ----- Shared inputs -----

    def ask_item(self, label="Item"):
        """Return the item chosen from this dataset's items, or None if none is chosen yet.

        A drop-down instead of typing means the user never needs an exact name.
        """
        return st.selectbox(label, self.repository.get_item_names(), index=None,
                            placeholder="Choose an item")

    def ask_count(self, label="How many rows"):
        """Return how many rows a ranked list should show, starting at top_n."""
        return st.number_input(label, min_value=1, max_value=LARGEST_ID, value=self.top_n,
                               step=1)

    @staticmethod
    def ask_min_shared(label="Fewest shared baskets per pair"):
        """Return the fewest shared baskets a pair or link needs to count."""
        return st.number_input(
            label, min_value=1, max_value=LARGEST_ID, value=DEFAULT_MIN_SHARED, step=1,
            help="Two rare items that share one basket get a very high lift by chance.",
        )

    @staticmethod
    def ask_basket_id():
        """Return the basket id typed, or None while the box is empty."""
        return st.number_input("Basket id", min_value=1, max_value=LARGEST_ID, value=None,
                               step=1, placeholder="Type a basket id")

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

    # ----- Data page -----

    def data_page(self):
        """Show the dataset totals and let the user reload the sample data."""
        st.header("Data")
        totals = self.analytics.get_totals()
        columns = st.columns(5)
        columns[0].metric("Purchases (CSV rows)", f"{totals['purchases']:,}")
        columns[1].metric("Members", f"{totals['members']:,}")
        columns[2].metric("Items", f"{totals['items']:,}")
        columns[3].metric("Baskets", f"{totals['baskets']:,}")
        columns[4].metric("Basket lines", f"{totals['basket_items']:,}",
                          help="Item rows in baskets, with repeated purchases merged.")

        st.subheader("Load the sample data")
        if totals["baskets"] == 0:
            confirmed = True
        else:
            st.write("Reloading replaces this dataset with the CSV file. Baskets added, "
                     "changed or deleted here will be lost.")
            confirmed = st.checkbox("I understand that my changes will be lost")
        if st.button("Load the sample data", disabled=not confirmed):
            self.load_data()

    def load_data(self):
        """Load, check, clean, save and store the sample CSV, as the CLI does.

        A missing or broken CSV is reported and the dataset keeps its old data,
        because insert_cleaned_data runs only after every earlier step succeeded.
        """
        logger.info("Web: load the sample data")
        try:
            raw_data = self.loader.load()
        except FileNotFoundError:
            st.error("The dataset file was not found. Check 'raw_csv' in config.json.")
            return
        report = self.cleaner.check_quality(raw_data)
        cleaned = self.cleaner.clean(raw_data)
        self.cleaner.save(cleaned)
        try:
            counts = self.database.insert_cleaned_data(cleaned, self.repository.dataset_id)
        except psycopg.IntegrityError:
            st.error("The data could not be stored, so the dataset was not changed.")
            return
        self.data_changed(
            f"Loaded {report['rows']:,} rows: {counts['members']:,} members, "
            f"{counts['items']:,} items, {counts['baskets']:,} baskets. Before cleaning: "
            f"{report['duplicate_rows']:,} repeated rows (kept as quantity), "
            f"{report['inconsistent_item_names']:,} item names standardised, "
            f"{report['missing_value_rows']:,} rows with missing values, "
            f"{report['invalid_dates']:,} invalid dates."
        )

    # ----- Records page: view, search, filter and export -----

    def records_page(self):
        """Search with any mix of the ten filters (M42) and show every matching record.

        The result is kept in st.session_state, so sorting or paging it does not run
        the query again.
        """
        st.header("Records")
        st.write("Leave a filter empty to switch it off. With no filters, every record "
                 "is shown.")
        with st.form("record_filters"):
            filters = self.ask_record_filters()
            searched = st.form_submit_button("Search")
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
        st.write(
            f"Found {summary['records']:,} records. Baskets: {summary['baskets']:,}, "
            f"members: {summary['members']:,}, different items: {summary['items']:,}, "
            f"purchases: {summary['purchases']:,}."
        )
        self.show_table(result["frame"], "records.csv")

    def ask_record_filters(self):
        """Draw the filter inputs and return them as find_records() keyword arguments."""
        left, right = st.columns(2)
        with left:
            member_id = self.ask_optional_number("Member number", LARGEST_ID)
            item_name = self.ask_item()
            start_date = self.ask_date("From date")
            end_date = self.ask_date("To date")
            month = st.selectbox("Month (any year)", range(1, 13), index=None,
                                 format_func=self.month_name, placeholder="Any")
        with right:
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

    # ----- Baskets page: view, add, change, delete -----

    def baskets_page(self):
        """Let the user choose a basket action and run it."""
        st.header("Baskets")
        actions = {
            "View a basket": self.view_basket,
            "Add a basket": self.add_basket,
            "Add an item to a basket": self.add_item_to_basket,
            "Change a basket's date": self.change_basket_date,
            "Change an item's quantity": self.change_item_quantity,
            "Remove an item from a basket": self.remove_item_from_basket,
            "Delete a basket": self.delete_basket,
        }
        choice = st.selectbox("Action", list(actions))
        actions[choice]()

    def find_basket(self, basket_id):
        """Show a basket's items, or say it was not found.

        Returns:
            list of records in RECORD_COLUMNS order, or None if the basket is not in
            this dataset.
        """
        records = self.repository.get_basket(basket_id)
        if not records:
            st.warning(f"Basket {basket_id} was not found.")
            return None
        st.dataframe(self.make_frame(records, RECORD_LABELS), hide_index=True)
        return records

    def view_basket(self):
        """Show every item in one basket."""
        basket_id = self.ask_basket_id()
        if basket_id is not None:
            self.find_basket(basket_id)

    def add_basket(self):
        """Ask for a member, a date and the items with their quantities; save the basket."""
        member_id = self.ask_optional_number("Member number", LARGEST_ID)
        basket_date = self.ask_date("Date")
        item_names = st.multiselect("Items", self.repository.get_item_names())
        items = {}
        for item_name in item_names:
            items[item_name] = st.number_input(f"Quantity of {item_name}", min_value=1,
                                               max_value=LARGEST_QUANTITY, value=1, step=1)
        if not st.button("Add basket"):
            return
        if member_id is None or basket_date is None or not items:
            st.warning("Choose a member, a date and at least one item.")
            return
        basket_id = self.repository.add_basket(member_id, basket_date, items)
        self.data_changed(f"Added basket {basket_id} for member {member_id}.")

    def add_item_to_basket(self):
        """Add an item to an existing basket; an item already there gets more quantity."""
        basket_id = self.ask_basket_id()
        if basket_id is None or self.find_basket(basket_id) is None:
            return
        item_name = self.ask_item()
        quantity = st.number_input("Quantity", min_value=1, max_value=LARGEST_QUANTITY,
                                   value=1, step=1)
        if st.button("Add item", disabled=item_name is None):
            if self.repository.add_item_to_basket(basket_id, item_name, quantity):
                self.data_changed(f"Added {quantity} x {item_name} to basket {basket_id}.")
            else:
                st.warning(f"Basket {basket_id} was not found.")

    def change_basket_date(self):
        """Move a basket to another day."""
        basket_id = self.ask_basket_id()
        if basket_id is None or self.find_basket(basket_id) is None:
            return
        new_date = self.ask_date("New date")
        if st.button("Change date", disabled=new_date is None):
            if self.repository.update_basket_date(basket_id, new_date):
                self.data_changed(f"Basket {basket_id} moved to {new_date:%d-%m-%Y}.")
            else:
                st.warning(f"Basket {basket_id} was not found.")

    def ask_item_in_basket(self, records):
        """Return an item chosen from the basket's own items."""
        return st.selectbox("Item in the basket", [record[3] for record in records])

    def change_item_quantity(self):
        """Set the quantity of an item already in a basket."""
        basket_id = self.ask_basket_id()
        if basket_id is None:
            return
        records = self.find_basket(basket_id)
        if records is None:
            return
        item_name = self.ask_item_in_basket(records)
        quantity = st.number_input("New quantity", min_value=1, max_value=LARGEST_QUANTITY,
                                   value=1, step=1)
        if st.button("Change quantity"):
            if self.repository.update_item_quantity(basket_id, item_name, quantity):
                self.data_changed(f"{item_name} in basket {basket_id} set to {quantity}.")
            else:
                st.warning(f"Basket {basket_id} does not contain {item_name}.")

    def remove_item_from_basket(self):
        """Remove one item from a basket; the last item cannot be removed."""
        basket_id = self.ask_basket_id()
        if basket_id is None:
            return
        records = self.find_basket(basket_id)
        if records is None:
            return
        item_name = self.ask_item_in_basket(records)
        if st.button("Remove item"):
            if self.repository.remove_item_from_basket(basket_id, item_name):
                self.data_changed(f"Removed {item_name} from basket {basket_id}.")
            else:
                st.warning(f"Basket {basket_id} does not contain {item_name}.")

    def delete_basket(self):
        """Show a basket and delete it once the user has ticked the confirmation."""
        basket_id = self.ask_basket_id()
        if basket_id is None or self.find_basket(basket_id) is None:
            return
        confirmed = st.checkbox(f"Yes, delete basket {basket_id}")
        if st.button("Delete basket", disabled=not confirmed):
            if self.repository.delete_basket(basket_id):
                self.data_changed(f"Deleted basket {basket_id}.")
            else:
                st.warning(f"Basket {basket_id} was not found.")

    # ----- Statistics page -----

    def statistics_page(self):
        """Let the user choose a statistic and show it."""
        st.header("Statistics")
        views = {
            "Most purchased items": self.show_most_purchased,
            "Least purchased items": self.show_least_purchased,
            "Most active members": self.show_members,
            "Baskets per month": self.show_monthly_activity,
            "Basket sizes": self.show_basket_sizes,
            "Baskets by weekday and month": self.show_weekday_month_activity,
            "Items rising or falling between two years": self.show_item_trends,
            "Member segments": self.show_member_segments,
            "Members in one segment": self.show_segment_members,
            "Items bought again by the same member": self.show_repeat_purchases,
        }
        choice = st.selectbox("Statistic", list(views))
        views[choice]()

    def show_most_purchased(self):
        """Show the most purchased items."""
        rows = self.analytics.most_purchased_items(self.ask_count())
        self.show_table(self.make_frame(rows, ITEM_LABELS), "most_purchased_items.csv")

    def show_least_purchased(self):
        """Show the least purchased items."""
        rows = self.analytics.least_purchased_items(self.ask_count())
        self.show_table(self.make_frame(rows, ITEM_LABELS), "least_purchased_items.csv")

    def show_members(self):
        """Show the average activity per member and the most active members."""
        summary = self.analytics.member_activity_summary()
        st.write(
            f"Per member: mean {summary['mean_baskets']:.1f} baskets "
            f"(median {summary['median_baskets']:g}), mean {summary['mean_purchases']:.1f} "
            f"purchases (median {summary['median_purchases']:g}, "
            f"range {summary['min_purchases']} to {summary['max_purchases']})."
        )
        rows = self.analytics.most_active_members(self.ask_count())
        self.show_table(self.make_frame(rows, MEMBER_LABELS), "most_active_members.csv")

    def show_monthly_activity(self):
        """Show the number of baskets in each month."""
        rows = self.analytics.monthly_activity()
        self.show_table(self.make_frame(rows, MONTH_LABELS), "baskets_per_month.csv")

    def show_basket_sizes(self):
        """Show basket size statistics and how many baskets have each size."""
        summary = self.analytics.basket_size_summary()
        st.write(
            f"{summary['baskets']:,} baskets: mean {summary['mean']:.2f} items, "
            f"median {summary['median']:g}, smallest {summary['min']}, "
            f"largest {summary['max']}."
        )
        rows = list(summary["distribution"].items())
        self.show_table(self.make_frame(rows, SIZE_LABELS), "basket_sizes.csv")

    def show_weekday_month_activity(self):
        """Show the average baskets per day as a weekday by month table."""
        grid = self.analytics.weekday_month_activity()
        st.write("Average baskets per day; both years are combined. An empty cell means "
                 "no baskets.")
        rows = [[weekday] + values for weekday, values in zip(WEEKDAY_NAMES, grid)]
        self.show_table(self.make_frame(rows, WEEKDAY_LABELS), "baskets_by_weekday_month.csv")

    def show_item_trends(self):
        """Show the items whose share of baskets rose or fell most between two years."""
        years = sorted(self.analytics.baskets_per_year())
        if len(years) < 2:
            st.info("This needs baskets in at least two different years.")
            return
        left, right = st.columns(2)
        first_year = left.selectbox("First year", years, index=0)
        second_year = right.selectbox("Second year", years, index=len(years) - 1)
        direction = st.radio("Show", ("Rising most", "Falling most"), horizontal=True)
        trends = self.analytics.item_trends(first_year, second_year, self.ask_count())
        st.write(f"Share of baskets containing each item, {first_year} against {second_year}.")
        if direction == "Rising most":
            rows = trends["rising"]
        else:
            rows = trends["falling"]
        self.show_table(self.make_frame(rows, TREND_LABELS), "item_trends.csv")

    def show_member_segments(self):
        """Show the size and average profile of each member segment, and the rules."""
        summary = self.analytics.segment_summary()
        st.write(f"Days are counted back from {summary['reference_day']:%d-%m-%Y}, the last "
                 "basket date.")
        self.show_table(self.make_frame(summary["segments"], SEGMENT_LABELS),
                        "member_segments.csv")
        st.write("Rules, tried in this order; the first that matches decides:")
        for segment, rule in SEGMENT_RULES:
            st.markdown(f"- **{segment}**: {rule}")

    def show_segment_members(self):
        """Ask for a segment and show all its members."""
        rules = dict(SEGMENT_RULES)
        segment = st.selectbox("Segment", SEGMENT_NAMES,
                               format_func=lambda name: f"{name}: {rules[name]}")
        rows = [(member_id, days, baskets, size)
                for member_id, _segment, days, baskets, size
                in self.analytics.members_in_segment(segment)]
        self.show_table(self.make_frame(rows, SEGMENT_MEMBER_LABELS), "segment_members.csv")

    def show_repeat_purchases(self):
        """Show the items bought again on another day by the most members."""
        rows = self.analytics.most_repeated_items(self.ask_count())
        st.write("Share: of the members who bought the item, how many bought it on two or "
                 "more days.")
        self.show_table(self.make_frame(rows, REPEAT_LABELS), "repeat_purchases.csv")

    # ----- Item graph page -----

    def item_graph_page(self):
        """Let the user choose an item graph question and show the answer."""
        st.header("Item graph")
        views = {
            "Most common item combinations": self.show_common_combinations,
            "Customers who bought this also bought...": self.show_also_bought,
            "Items linked to an item within N steps": self.show_items_within_steps,
            "Most connected items": self.show_most_connected,
            "Strongest pairs: most above chance (lift)": self.show_strongest_pairs,
            "Bought with an item more than chance (lift)": self.show_also_bought_by_lift,
        }
        choice = st.selectbox("Question", list(views))
        views[choice]()

    def show_common_combinations(self):
        """Show the item pairs bought together in the most baskets."""
        rows = self.analytics.common_combinations(self.ask_count())
        st.caption(UserInterface.lift_note())
        self.show_table(self.make_frame(rows, PAIR_LABELS), "common_combinations.csv")

    def show_also_bought(self):
        """Show what was most often bought with the chosen item."""
        item_name = self.ask_item()
        count = self.ask_count()
        if item_name is None:
            return
        rows = self.analytics.also_bought(item_name, count)
        st.caption(UserInterface.lift_note())
        self.show_table(self.make_frame(rows, RELATED_LABELS), "also_bought.csv")

    def show_items_within_steps(self):
        """Show the items linked to the chosen item within a number of steps."""
        item_name = self.ask_item("Start from item")
        max_steps = st.number_input("Steps (1 = bought in the same basket)", min_value=1,
                                    max_value=LARGEST_ID, value=DEFAULT_STEPS, step=1)
        min_shared = self.ask_min_shared("Only follow links shared by at least")
        if item_name is None:
            return
        rows = self.analytics.items_within_steps(item_name, max_steps, min_shared)
        self.show_table(self.make_frame(rows, STEP_LABELS), "items_within_steps.csv")

    def show_most_connected(self):
        """Show the items linked to the most others, by count or by shared baskets."""
        rank_by = st.radio("Rank by", ("Linked items", "Shared baskets"), horizontal=True)
        rows = self.analytics.most_connected_items(self.ask_count(),
                                                   rank_by == "Shared baskets")
        self.show_table(self.make_frame(rows, CONNECTED_LABELS), "most_connected_items.csv")

    def show_strongest_pairs(self):
        """Show the item pairs with the highest lift."""
        count = self.ask_count()
        rows = self.analytics.strongest_pairs(count, self.ask_min_shared())
        st.caption(UserInterface.lift_note())
        self.show_table(self.make_frame(rows, LIFT_PAIR_LABELS), "strongest_pairs.csv")

    def show_also_bought_by_lift(self):
        """Show the items bought with the chosen item most above chance."""
        item_name = self.ask_item()
        count = self.ask_count()
        min_shared = self.ask_min_shared()
        if item_name is None:
            return
        rows = self.analytics.also_bought_by_lift(item_name, count, min_shared)
        st.caption(UserInterface.lift_note())
        self.show_table(self.make_frame(rows, RELATED_LABELS), "also_bought_by_lift.csv")

    # ----- Charts page -----

    def charts_page(self):
        """Draw the chosen chart and offer it as a PNG download.

        One chart at a time: Streamlit redraws the page after every click, and drawing
        all four each time would make every click slow.
        """
        st.header("Charts")
        chart = st.radio("Chart", ("Most purchased items", "Baskets per month",
                                   "Basket sizes", "Baskets by weekday and month"))
        if chart == "Most purchased items":
            limit = st.number_input("Items", min_value=1, max_value=LARGEST_CHART_ITEMS,
                                    value=self.top_n, step=1)
            self.show_chart(self.visualiser.draw_top_items(limit), TOP_ITEMS_FILE)
        elif chart == "Baskets per month":
            self.show_chart(self.visualiser.draw_monthly_baskets(), MONTHLY_BASKETS_FILE)
        elif chart == "Basket sizes":
            self.show_chart(self.visualiser.draw_basket_sizes(), BASKET_SIZES_FILE)
        else:
            self.show_chart(self.visualiser.draw_weekday_month_heatmap(), WEEKDAY_MONTH_FILE)

    @staticmethod
    def show_chart(figure, file_name):
        """Show a matplotlib figure and a button to download it as a PNG file."""
        st.pyplot(figure)
        st.download_button("Download as PNG", VisualisationService.png_bytes(figure),
                           file_name=file_name, mime="image/png")

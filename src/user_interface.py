"""Command-line menu that lets the user run every feature of the system."""

import logging
from datetime import datetime

import psycopg

from src.basket_analytics import MONTH_NAMES, SEGMENT_NAMES, SEGMENT_RULES, WEEKDAY_NAMES
from src.basket_repository import RECORD_COLUMNS
from src.report_exporter import (
    COMBINED_EXPORT_FILE,
    DATE_RANGE_EXPORT_FILE,
    ITEM_EXPORT_FILE,
    MEMBER_EXPORT_FILE,
)

logger = logging.getLogger(__name__)

# The format users type dates in, the same as the dataset (DD-MM-YYYY).
DATE_FORMAT = "%d-%m-%Y"

# A search can return thousands of records; only this many are printed, and the user is
# told to export the rest.
DISPLAY_LIMIT = 20

# The most records "View records" will print at once.
VIEW_LIMIT = 100

YES_ANSWERS = ("y", "Y")
NO_ANSWERS = ("n", "N")

# member_id is a PostgreSQL INTEGER: a larger number would make the database raise an
# error instead of the menu asking again. Basket ids use the same limit.
LARGEST_ID = 2_147_483_647

# Keeps any sum of quantities far below the INTEGER limit too.
LARGEST_QUANTITY = 1_000

# The largest year a datetime.date can hold.
LARGEST_YEAR = 9999


class UserInterface:
    """Show the menus, read and check the user's input, and call the other classes.

    It holds no data logic of its own: every search, change, statistic, chart and export
    is a call to an object passed into __init__. Its own job is input checking (M25):
    a value in the wrong format is asked for again, and a value the system refuses
    (unknown item, basket not found) is reported, then the menu is shown again.
    """

    def __init__(self, services, top_n, input_function=input, print_function=print):
        """Keep the objects the menu calls, and how it reads and writes text.

        Args:
            services: dict of the objects main.py created, with keys "loader",
                "cleaner", "database", "repository", "analytics", "visualiser" and
                "exporter".
            top_n: how many rows the top-k lists and the top items chart show,
                from config.json.
            input_function: reads one line from the user; tests pass a function
                that returns prepared answers.
            print_function: shows one line; tests pass a function that collects
                the lines.
        """
        self.loader = services["loader"]
        self.cleaner = services["cleaner"]
        self.database = services["database"]
        self.repository = services["repository"]
        self.analytics = services["analytics"]
        self.visualiser = services["visualiser"]
        self.exporter = services["exporter"]
        self.top_n = top_n
        self.input_function = input_function
        self.print_function = print_function

    # ----- Main loop -----

    def run(self):
        """Show the main menu until the user chooses Exit.

        If the database is empty (first run), the dataset is loaded first. Ctrl+C or
        Ctrl+D ends the program cleanly instead of printing a traceback.
        """
        logger.info("Menu started")
        try:
            if self.repository.get_totals()["baskets"] == 0:
                self.show("The database is empty, so the dataset is loaded first.")
                self.run_action("Load data", self.load_data)
            self.main_loop()
        except (KeyboardInterrupt, EOFError):
            self.show("")
            logger.info("Menu closed by the user (Ctrl+C or end of input)")
        self.show("Goodbye.")
        logger.info("Menu stopped")

    def main_loop(self):
        """Repeat: show the main menu, run the chosen action, until Exit is chosen."""
        options = self.main_menu_options()
        while True:
            choice = self.choose_option("Main menu", options)
            if choice == "0":
                return
            label, action = options[choice]
            self.run_action(label, action)

    def main_menu_options(self):
        """Return the main menu as {key: (label, method)}; the keys are what users type."""
        return {
            "1": ("Load or refresh the data from the CSV file", self.confirm_and_load_data),
            "2": ("View records", self.view_records),
            "3": ("Search and filter records", self.search_records),
            "4": ("Add, change or delete baskets", self.basket_menu),
            "5": ("Statistics", self.statistics_menu),
            "6": ("Item graph: combinations, 'also bought', linked items", self.relations_menu),
            "7": ("Export filtered records to CSV", self.export_records),
            "8": ("Save charts", self.save_charts),
            "0": ("Exit", None),
        }

    def run_action(self, label, action):
        """Run one menu action and report a refused value instead of crashing.

        Every class raises ValueError for a value it refuses (unknown item, empty
        result, second basket on a day), so this one handler covers all of them.

        Args:
            label: the menu text, written to the activity log.
            action: the method to call.
        """
        logger.info("Menu choice: %s", label)
        try:
            action()
        except ValueError as error:
            logger.warning("%s refused: %s", label, error)
            self.show(f"Not done: {error}")

    def submenu(self, title, options):
        """Show a submenu once and run the chosen action; "0" goes back.

        Args:
            title: the heading shown above the options.
            options: dict of {key: (label, method)}.
        """
        choice = self.choose_option(title, options)
        if choice == "0":
            return
        label, action = options[choice]
        logger.info("Menu choice: %s", label)
        action()

    # ----- Reading and checking input (M25) -----

    def show(self, text):
        """Show one line of text to the user."""
        self.print_function(text)

    def ask(self, prompt):
        """Read one line from the user, exactly as typed."""
        return self.input_function(prompt)

    def choose_option(self, title, options):
        """Show numbered options and ask until the user types one of the keys.

        Args:
            title: the heading shown above the options.
            options: dict whose keys are the valid answers; each value starts with
                the label to show.

        Returns:
            str: the key the user chose.
        """
        self.show("")
        self.show(title)
        for key, option in options.items():
            self.show(f"  {key}. {option[0]}")
        while True:
            choice = self.ask("Choose an option: ")
            if choice in options:
                return choice
            logger.warning("Invalid menu choice: %r", choice)
            self.show("Please type one of the numbers shown.")

    def ask_int(self, prompt, minimum, maximum=None):
        """Ask until the user types a whole number in the allowed range.

        Args:
            prompt: the question shown to the user.
            minimum: the smallest number allowed.
            maximum: the largest number allowed, or None for no upper limit.

        Returns:
            int: the number typed.
        """
        while True:
            number = self.parse_int(self.ask(prompt), minimum, maximum)
            if number is not None:
                return number

    def ask_optional_int(self, prompt, minimum, maximum=None):
        """Like ask_int, but an empty answer skips the question and returns None."""
        while True:
            answer = self.ask(prompt)
            if answer == "":
                return None
            number = self.parse_int(answer, minimum, maximum)
            if number is not None:
                return number

    def parse_int(self, answer, minimum, maximum):
        """Return the answer as a whole number in range, or say what is wrong.

        Returns:
            int, or None after showing why the answer was refused.
        """
        try:
            number = int(answer)
        except ValueError:
            logger.warning("Not a whole number: %r", answer)
            self.show("Please type a whole number, for example 12.")
            return None
        if number < minimum or (maximum is not None and number > maximum):
            logger.warning("Number out of range: %d", number)
            self.show(self.range_message(minimum, maximum))
            return None
        return number

    @staticmethod
    def range_message(minimum, maximum):
        """Return the message for a number outside the allowed range."""
        if maximum is None:
            return f"Please type a number of at least {minimum}."
        return f"Please type a number from {minimum} to {maximum}."

    def ask_date(self, prompt):
        """Ask until the user types a real date in DD-MM-YYYY format.

        strptime checks the date is real, so 31-02-2015 is refused, not moved to March.

        Returns:
            datetime.date: the date typed.
        """
        while True:
            day = self.parse_date(self.ask(prompt))
            if day is not None:
                return day

    def ask_optional_date(self, prompt):
        """Like ask_date, but an empty answer skips the question and returns None."""
        while True:
            answer = self.ask(prompt)
            if answer == "":
                return None
            day = self.parse_date(answer)
            if day is not None:
                return day

    def parse_date(self, answer):
        """Return the answer as a date, or say what is wrong.

        Returns:
            datetime.date, or None after showing why the answer was refused.
        """
        try:
            return datetime.strptime(answer, DATE_FORMAT).date()
        except ValueError:
            logger.warning("Not a valid date: %r", answer)
            self.show("Please type a real date as DD-MM-YYYY, for example 21-07-2015.")
            return None

    def ask_optional_limits(self, name, maximum):
        """Ask for an optional smallest and largest value, the largest not below the smallest.

        Args:
            name: what is limited, for example "basket size".
            maximum: the largest number allowed.

        Returns:
            (smallest, largest) tuple; either is None if skipped.
        """
        smallest = self.ask_optional_int(f"Smallest {name}: ", 1, maximum)
        largest = self.ask_optional_int(f"Largest {name}: ", 1, maximum)
        while smallest is not None and largest is not None and largest < smallest:
            self.show(f"The largest {name} must not be below the smallest.")
            largest = self.ask_optional_int(f"Largest {name}: ", 1, maximum)
        return smallest, largest

    def ask_text(self, prompt):
        """Ask until the user types something other than an empty line.

        The text is used exactly as typed. Item names are matched ignoring case by
        the repository; the only text cleaning in the program is in DataCleaner.

        Returns:
            str: the text typed.
        """
        while True:
            answer = self.ask(prompt)
            if answer != "":
                return answer
            self.show("Please type a value.")

    def ask_yes_no(self, prompt):
        """Ask until the user answers y or n.

        Returns:
            bool: True for yes, False for no.
        """
        while True:
            answer = self.ask(prompt)
            if answer in YES_ANSWERS:
                return True
            if answer in NO_ANSWERS:
                return False
            self.show("Please type y or n.")

    # ----- Showing results -----

    def show_records(self, records, limit):
        """Show records as a table, at most limit rows, and say how many were left out.

        Args:
            records: tuples in RECORD_COLUMNS order.
            limit: the most rows to print.
        """
        if not records:
            self.show("No records found.")
            return
        basket, member, day, item, quantity = RECORD_COLUMNS
        self.show(f"{basket:>9}  {member:>9}  {day:<11}  {item:<25}  {quantity:>8}")
        for record in records[:limit]:
            # isoformat(): a format spec such as :<11 on a date is read as strftime text.
            day_text = record[2].isoformat()
            self.show(
                f"{record[0]:>9}  {record[1]:>9}  {day_text:<11}  {record[3]:<25}  {record[4]:>8}"
            )
        hidden = len(records) - limit
        if hidden > 0:
            self.show(f"... and {hidden:,} more. Use 'Export filtered records' to see them all.")

    def show_summary(self, records):
        """Show what a search returned: records, baskets, members, items, purchases."""
        summary = self.analytics.summarise_records(records)
        self.show(
            f"Found {summary['records']:,} records. Baskets: {summary['baskets']:,}, "
            f"members: {summary['members']:,}, different items: {summary['items']:,}, "
            f"purchases: {summary['purchases']:,}."
        )

    # ----- 1. Load or refresh data -----

    def confirm_and_load_data(self):
        """Reload the CSV after a warning, because it replaces every change made here."""
        self.show("Reloading replaces the database with the CSV file.")
        self.show("Baskets added, changed or deleted in this program will be lost.")
        if self.ask_yes_no("Continue? (y/n): "):
            self.load_data()
        else:
            self.show("Nothing was changed.")

    def load_data(self):
        """Load, check, clean, save and store the dataset, then rebuild the item graph.

        A missing or broken CSV is reported and the database keeps its old data,
        because insert_cleaned_data runs only after every earlier step succeeded.
        """
        try:
            raw_data = self.loader.load()
        except FileNotFoundError:
            self.show("The dataset file was not found. Check 'raw_csv' in config.json.")
            return
        self.show_quality_report(self.cleaner.check_quality(raw_data))

        cleaned = self.cleaner.clean(raw_data)
        saved_path = self.cleaner.save(cleaned)
        try:
            counts = self.database.insert_cleaned_data(cleaned, self.repository.dataset_id)
        except psycopg.IntegrityError:
            self.show("The data could not be stored, so the database was not changed.")
            return
        self.analytics.refresh_graph()

        self.show(f"Cleaned data saved to {saved_path}")
        self.show(
            f"Database loaded: {counts['members']:,} members, {counts['items']:,} items, "
            f"{counts['baskets']:,} baskets, {counts['basket_items']:,} basket items."
        )

    def show_quality_report(self, report):
        """Show the data problems DataCleaner found before cleaning."""
        self.show(f"Data quality check of {report['rows']:,} rows:")
        self.show(f"  Rows with missing values:  {report['missing_value_rows']:,}")
        self.show(f"  Repeated rows:             {report['duplicate_rows']:,} (kept as quantity)")
        self.show(f"  Invalid dates:             {report['invalid_dates']:,}")
        self.show(f"  Item names to standardise: {report['inconsistent_item_names']:,}")

    # ----- 2. View records -----

    def view_records(self):
        """Show the first records in date order, as many as the user asks for."""
        limit = self.ask_int(f"How many records (1 to {VIEW_LIMIT})? ", 1, VIEW_LIMIT)
        self.show_records(self.repository.get_records(limit), limit)

    # ----- 3. Search and filter, and 7. Export -----

    def filter_options(self):
        """Return the filter menu; each method returns (records, export file name)."""
        return {
            "1": ("By member", self.filter_by_member),
            "2": ("By item", self.filter_by_item),
            "3": ("By date", self.filter_by_date),
            "4": ("By date range", self.filter_by_date_range),
            "5": ("Combined filters: any mix of member, item, dates, month, year, "
                  "basket size, item purchases", self.filter_combined),
            "0": ("Back", None),
        }

    def choose_filter(self):
        """Let the user choose a filter and run it.

        Search and export share this method, so both offer the same filters.

        Returns:
            (records, export file name), or None if the user chose Back.
        """
        options = self.filter_options()
        choice = self.choose_option("Filter records", options)
        if choice == "0":
            return None
        label, filter_method = options[choice]
        logger.info("Filter chosen: %s", label)
        return filter_method()

    def filter_by_member(self):
        """Ask for a member number and return that member's records."""
        member_id = self.ask_int("Member number: ", 1, LARGEST_ID)
        return self.repository.find_by_member(member_id), MEMBER_EXPORT_FILE

    def filter_by_item(self):
        """Ask for an item name and return every purchase of it."""
        item_name = self.ask_text("Item name: ")
        return self.repository.find_by_item(item_name), ITEM_EXPORT_FILE

    def filter_by_date(self):
        """Ask for a date and return that day's records."""
        day = self.ask_date("Date (DD-MM-YYYY): ")
        # One day is a date range of one day, so it shares the date range export file.
        return self.repository.find_by_date(day), DATE_RANGE_EXPORT_FILE

    def filter_by_date_range(self):
        """Ask for two dates, asking again until the start is not after the end."""
        start_date = self.ask_date("Start date (DD-MM-YYYY): ")
        end_date = self.ask_date("End date (DD-MM-YYYY): ")
        while end_date < start_date:
            self.show("The end date must not be before the start date.")
            end_date = self.ask_date("End date (DD-MM-YYYY): ")
        return self.repository.find_by_date_range(start_date, end_date), DATE_RANGE_EXPORT_FILE

    def filter_combined(self):
        """Ask for every filter, each one optional, and return the records matching all."""
        self.show("Press Enter to skip a filter.")
        member_id = self.ask_optional_int("Member number: ", 1, LARGEST_ID)
        item_name = self.ask("Item name: ")
        start_date = self.ask_optional_date("Start date (DD-MM-YYYY): ")
        end_date = self.ask_optional_date("End date (DD-MM-YYYY): ")
        while start_date is not None and end_date is not None and end_date < start_date:
            self.show("The end date must not be before the start date.")
            end_date = self.ask_optional_date("End date (DD-MM-YYYY): ")
        month = self.ask_optional_int("Month (1 to 12): ", 1, 12)
        year = self.ask_optional_int("Year: ", 1, LARGEST_YEAR)
        min_size, max_size = self.ask_optional_limits("basket size", LARGEST_ID)
        min_purchases, max_purchases = self.ask_optional_limits(
            "number of purchases of the item", LARGEST_ID
        )
        records = self.repository.find_records(
            member_id=member_id,
            # An empty answer means "any item", not an item with an empty name.
            item_name=item_name if item_name != "" else None,
            start_date=start_date,
            end_date=end_date,
            month=month,
            year=year,
            min_basket_size=min_size,
            max_basket_size=max_size,
            min_item_purchases=min_purchases,
            max_item_purchases=max_purchases,
        )
        return records, COMBINED_EXPORT_FILE

    def search_records(self):
        """Run a filter, then show its records and a summary."""
        result = self.choose_filter()
        if result is None:
            return
        records = result[0]
        self.show_records(records, DISPLAY_LIMIT)
        if records:
            self.show_summary(records)

    def export_records(self):
        """Run a filter and write all its records to a CSV file."""
        result = self.choose_filter()
        if result is None:
            return
        records, file_name = result
        try:
            export_path = self.exporter.export_records(records, file_name)
        except OSError as error:
            logger.error("Export failed: %s", error)
            self.show(f"The file could not be written: {error}")
            return
        self.show(f"Exported {len(records):,} records to {export_path}")

    # ----- 4. Add, change or delete baskets -----

    def basket_menu(self):
        """Show the basket menu and run one action."""
        self.submenu(
            "Baskets",
            {
                "1": ("View a basket", self.view_basket),
                "2": ("Add a basket", self.add_basket),
                "3": ("Add an item to a basket", self.add_item_to_basket),
                "4": ("Change a basket's date", self.change_basket_date),
                "5": ("Change an item's quantity", self.change_item_quantity),
                "6": ("Remove an item from a basket", self.remove_item_from_basket),
                "7": ("Delete a basket", self.delete_basket),
                "0": ("Back", None),
            },
        )

    def ask_basket_id(self):
        """Ask for a basket id (a whole number of at least 1)."""
        return self.ask_int("Basket id: ", 1, LARGEST_ID)

    def basket_changed(self, message):
        """Tell the user a change worked and rebuild the graph.

        The item graph is a copy of the baskets, so without the rebuild combinations
        and "also bought" would still show the old data.
        """
        self.analytics.refresh_graph()
        self.show(message)

    def view_basket(self):
        """Show every item in one basket."""
        basket_id = self.ask_basket_id()
        records = self.repository.get_basket(basket_id)
        if not records:
            self.show(f"Basket {basket_id} was not found.")
            return
        self.show_records(records, len(records))

    def add_basket(self):
        """Ask for a member, a date and the items, then save the new basket."""
        member_id = self.ask_int("Member number: ", 1, LARGEST_ID)
        basket_date = self.ask_date("Date (DD-MM-YYYY): ")
        items = self.ask_basket_items()
        if not items:
            self.show("No items were typed, so no basket was added.")
            return
        basket_id = self.repository.add_basket(member_id, basket_date, items)
        self.basket_changed(f"Added basket {basket_id}:")
        # Shown as saved, not as typed: "Bread" and "bread" were typed as two items
        # but are stored as one item with the quantities added.
        records = self.repository.get_basket(basket_id)
        self.show_records(records, len(records))

    def ask_basket_items(self):
        """Ask for items and quantities until the user leaves the name empty.

        An empty name before any item cancels, so a user who does not know an item's
        exact name is never stuck. Typing an item twice adds the quantities, the same
        rule the cleaner and repository use for repeated purchases.

        Returns:
            dict of {item name: quantity}; empty if the user cancelled.
        """
        items = {}
        self.show("Type each item, then press Enter on an empty name to finish.")
        while True:
            item_name = self.ask("Item name: ")
            if item_name == "":
                return items
            if self.repository.get_item_id(item_name) is None:
                logger.warning("Unknown item typed: %r", item_name)
                self.show(f"There is no item called '{item_name}'. Check the spelling.")
                continue
            quantity = self.ask_int("Quantity: ", 1, LARGEST_QUANTITY)
            items[item_name] = items.get(item_name, 0) + quantity

    def add_item_to_basket(self):
        """Add an item to an existing basket."""
        basket_id = self.ask_basket_id()
        item_name = self.ask_text("Item name: ")
        quantity = self.ask_int("Quantity: ", 1, LARGEST_QUANTITY)
        if self.repository.add_item_to_basket(basket_id, item_name, quantity):
            self.basket_changed(f"Added {quantity} x {item_name} to basket {basket_id}.")
        else:
            self.show(f"Basket {basket_id} was not found.")

    def change_basket_date(self):
        """Move a basket to another day."""
        basket_id = self.ask_basket_id()
        new_date = self.ask_date("New date (DD-MM-YYYY): ")
        if self.repository.update_basket_date(basket_id, new_date):
            self.basket_changed(f"Basket {basket_id} moved to {new_date:%d-%m-%Y}.")
        else:
            self.show(f"Basket {basket_id} was not found.")

    def change_item_quantity(self):
        """Set the quantity of an item already in a basket."""
        basket_id = self.ask_basket_id()
        item_name = self.ask_text("Item name: ")
        quantity = self.ask_int("New quantity: ", 1, LARGEST_QUANTITY)
        if self.repository.update_item_quantity(basket_id, item_name, quantity):
            self.basket_changed(f"{item_name} in basket {basket_id} set to {quantity}.")
        else:
            self.show(f"Basket {basket_id} does not contain {item_name}.")

    def remove_item_from_basket(self):
        """Remove one item from a basket."""
        basket_id = self.ask_basket_id()
        item_name = self.ask_text("Item name: ")
        if self.repository.remove_item_from_basket(basket_id, item_name):
            self.basket_changed(f"Removed {item_name} from basket {basket_id}.")
        else:
            self.show(f"Basket {basket_id} does not contain {item_name}.")

    def delete_basket(self):
        """Show a basket, ask for confirmation, then delete it."""
        basket_id = self.ask_basket_id()
        records = self.repository.get_basket(basket_id)
        if not records:
            self.show(f"Basket {basket_id} was not found.")
            return
        self.show_records(records, len(records))
        if not self.ask_yes_no(f"Delete basket {basket_id}? (y/n): "):
            self.show("Nothing was deleted.")
            return
        self.repository.delete_basket(basket_id)
        self.basket_changed(f"Deleted basket {basket_id}.")

    # ----- 5. Statistics -----

    def statistics_menu(self):
        """Show the statistics menu and run one action."""
        self.submenu(
            "Statistics",
            {
                "1": ("Dataset totals", self.show_totals),
                "2": ("Most and least purchased items", self.show_items),
                "3": ("Most active members", self.show_members),
                "4": ("Baskets per month", self.show_monthly_activity),
                "5": ("Basket sizes", self.show_basket_sizes),
                "6": ("Baskets by weekday and month", self.show_weekday_month_activity),
                "7": ("Items rising or falling between two years", self.show_item_trends),
                "8": ("Member segments", self.show_member_segments),
                "9": ("Members in one segment", self.show_segment_members),
                "10": ("Items bought again by the same member", self.show_repeat_purchases),
                "0": ("Back", None),
            },
        )

    def show_totals(self):
        """Show the number of purchases, members, items and baskets."""
        totals = self.analytics.get_totals()
        self.show(f"Purchases (rows in the CSV):    {totals['purchases']:,}")
        self.show(f"Members:                        {totals['members']:,}")
        self.show(f"Items:                          {totals['items']:,}")
        self.show(f"Baskets:                        {totals['baskets']:,}")
        self.show(f"Basket lines (repeats merged):  {totals['basket_items']:,}")

    def show_items(self):
        """Show the most and the least purchased items."""
        self.show(f"Top {self.top_n} most purchased items:")
        self.show_item_rows(self.analytics.most_purchased_items(self.top_n))
        self.show(f"Top {self.top_n} least purchased items:")
        self.show_item_rows(self.analytics.least_purchased_items(self.top_n))

    def show_item_rows(self, rows):
        """Show (item_name, purchases, baskets) rows as a table."""
        self.show(f"  {'item':<25}  {'purchases':>9}  {'baskets':>7}")
        for item_name, purchases, baskets in rows:
            self.show(f"  {item_name:<25}  {purchases:>9,}  {baskets:>7,}")

    def show_members(self):
        """Show the most active members and the average activity per member."""
        self.show(f"Top {self.top_n} members by number of baskets:")
        self.show(f"  {'member':>6}  {'baskets':>7}  {'purchases':>9}")
        for member_id, baskets, purchases in self.analytics.most_active_members(self.top_n):
            self.show(f"  {member_id:>6}  {baskets:>7}  {purchases:>9}")
        summary = self.analytics.member_activity_summary()
        self.show(
            f"Per member: mean {summary['mean_baskets']:.1f} baskets "
            f"(median {summary['median_baskets']:g}), mean {summary['mean_purchases']:.1f} "
            f"purchases (median {summary['median_purchases']:g}, "
            f"range {summary['min_purchases']} to {summary['max_purchases']})."
        )

    def show_monthly_activity(self):
        """Show the number of baskets in each month."""
        monthly = self.analytics.monthly_activity()
        if not monthly:
            self.show("There are no baskets yet.")
            return
        for month, baskets in monthly:
            self.show(f"  {month:%b %Y}  {baskets:>5,}")

    def show_basket_sizes(self):
        """Show basket size statistics and how many baskets have each size."""
        summary = self.analytics.basket_size_summary()
        self.show(
            f"{summary['baskets']:,} baskets: mean {summary['mean']:.2f} items, "
            f"median {summary['median']:g}, smallest {summary['min']}, largest {summary['max']}."
        )
        for size, baskets in summary["distribution"].items():
            self.show(f"  {size:>2} items: {baskets:>6,} baskets")

    def show_weekday_month_activity(self):
        """Show the average baskets per day as a weekday by month table."""
        grid = self.analytics.weekday_month_activity()
        if not grid:
            self.show("There are no baskets yet.")
            return
        self.show("Average baskets per day (both years combined; - means no baskets):")
        header = "".join(f"{month:>6}" for month in MONTH_NAMES)
        self.show(f"     {header}")
        for weekday, row in zip(WEEKDAY_NAMES, grid):
            cells = "".join("     -" if value is None else f"{value:>6.1f}" for value in row)
            self.show(f"  {weekday}{cells}")

    def show_item_trends(self):
        """Ask for two years and show the items whose share of baskets rose or fell most."""
        first_year = self.ask_int("First year: ", 1, LARGEST_YEAR)
        second_year = self.ask_int("Second year: ", 1, LARGEST_YEAR)
        trends = self.analytics.item_trends(first_year, second_year, self.top_n)
        self.show(f"Share of baskets containing each item, {first_year} against {second_year}:")
        for title, key in (("Rising most", "rising"), ("Falling most", "falling")):
            self.show(f"{title}:")
            if not trends[key]:
                self.show("  (none)")
                continue
            self.show(f"  {'item':<25}  {first_year:>7}  {second_year:>7}  {'change':>8}")
            for item_name, first_share, second_share, change in trends[key]:
                self.show(
                    f"  {item_name:<25}  {first_share:>6.2f}%  {second_share:>6.2f}%  "
                    f"{change:>+6.2f} pt"
                )

    def show_member_segments(self):
        """Show the size and average profile of each member segment, and the rules."""
        summary = self.analytics.segment_summary()
        reference_day = summary["reference_day"]
        self.show(f"Member segments (days counted back from {reference_day:%d-%m-%Y}, "
                  "the last basket date):")
        self.show(f"  {'segment':<12}  {'members':>7}  {'share':>6}  {'days since last':>15}  "
                  f"{'baskets':>7}  {'items/basket':>12}")
        for segment, members, percent, days, baskets, size in summary["segments"]:
            if days is None:
                self.show(f"  {segment:<12}  {members:>7,}  {percent:>5.1f}%")
                continue
            self.show(f"  {segment:<12}  {members:>7,}  {percent:>5.1f}%  {days:>15.0f}  "
                      f"{baskets:>7.1f}  {size:>12.2f}")
        self.show("Rules, tried in this order; the first that matches decides:")
        for segment, rule in SEGMENT_RULES:
            self.show(f"  {segment}: {rule}")

    def show_segment_members(self):
        """Ask for a segment and show its members, at most DISPLAY_LIMIT of them."""
        for number, (segment, rule) in enumerate(SEGMENT_RULES, start=1):
            self.show(f"  {number}. {segment}: {rule}")
        number = self.ask_int("Segment number: ", 1, len(SEGMENT_NAMES))
        segment = SEGMENT_NAMES[number - 1]
        members = self.analytics.members_in_segment(segment)
        if not members:
            self.show(f"No member is in the {segment} segment.")
            return
        self.show(f"{segment}: {len(members):,} member(s)")
        self.show(f"  {'member':>6}  {'days since last':>15}  {'baskets':>7}  {'items/basket':>12}")
        for member_id, _segment, days, baskets, size in members[:DISPLAY_LIMIT]:
            if days is None:
                self.show(f"  {member_id:>6}  {'-':>15}  {baskets:>7}  {'-':>12}")
                continue
            self.show(f"  {member_id:>6}  {days:>15}  {baskets:>7}  {size:>12.2f}")
        hidden = len(members) - DISPLAY_LIMIT
        if hidden > 0:
            self.show(f"... and {hidden:,} more.")

    def show_repeat_purchases(self):
        """Show the items bought again on another day by the most members."""
        rows = self.analytics.most_repeated_items(self.top_n)
        if not rows:
            self.show("No member has bought the same item on two different days.")
            return
        self.show(f"Top {self.top_n} items bought again by the same member on another day:")
        self.show(f"  {'item':<25}  {'buyers':>6}  {'bought again':>12}  {'share':>6}  "
                  f"{'median days between':>19}")
        for item_name, buyers, repeat_buyers, percent, median_days in rows:
            self.show(f"  {item_name:<25}  {buyers:>6,}  {repeat_buyers:>12,}  "
                      f"{percent:>5.1f}%  {median_days:>19g}")
        self.show("Share: of the members who bought the item, how many bought it on 2+ days.")

    # ----- 6. Item graph -----

    def relations_menu(self):
        """Show the item graph menu and run one action."""
        self.submenu(
            "Item graph",
            {
                "1": ("Most common item combinations", self.show_common_combinations),
                "2": ("Customers who bought this also bought...", self.show_also_bought),
                "3": ("Items linked to an item within N steps", self.show_items_within_steps),
                "4": ("Most connected items", self.show_most_connected),
                "5": ("Strongest pairs: most above chance (lift)", self.show_strongest_pairs),
                "6": ("Bought with an item more than chance (lift)",
                      self.show_also_bought_by_lift),
                "0": ("Back", None),
            },
        )

    def show_common_combinations(self):
        """Show the item pairs bought together in the most baskets."""
        self.show(f"Top {self.top_n} item pairs bought in the same basket:")
        pairs = self.analytics.common_combinations(self.top_n)
        for first, second, shared, percent, lift in pairs:
            self.show(
                f"  {first} + {second}: {shared:,} baskets ({percent:.2f}% of all), "
                f"lift {lift:.2f}"
            )
        self.show(self.lift_note())

    @staticmethod
    def lift_note():
        """Return the one-line explanation of lift shown under every list that has it."""
        return "Lift: 1 = no link, above 1 = bought together more than chance, below 1 = less."

    def show_also_bought(self):
        """Ask for an item and show what was most often bought with it."""
        item_name = self.ask_text("Item name: ")
        related = self.analytics.also_bought(item_name, self.top_n)
        if not related:
            self.show(f"{item_name} was never bought with another item.")
            return
        self.show(f"Customers who bought {item_name} also bought:")
        self.show_related_rows(related)

    def show_related_rows(self, rows):
        """Show (item_name, shared_baskets, percent, lift) rows and what lift means."""
        for other, shared, percent, lift in rows:
            self.show(
                f"  {other}: {shared:,} baskets ({percent:.1f}% of baskets with it), "
                f"lift {lift:.2f}"
            )
        self.show(self.lift_note())

    def ask_min_shared(self):
        """Ask how many shared baskets a pair needs before its lift is trusted."""
        return self.ask_int(
            "Only pairs shared by at least how many baskets (e.g. 30; rare pairs give "
            "a high lift by chance)? ", 1
        )

    def show_strongest_pairs(self):
        """Show the item pairs with the highest lift."""
        min_shared = self.ask_min_shared()
        pairs = self.analytics.strongest_pairs(self.top_n, min_shared)
        if not pairs:
            self.show(f"No pair of items is shared by {min_shared} or more baskets.")
            return
        self.show(f"Top {self.top_n} pairs by lift (shared by {min_shared}+ baskets):")
        for first, second, shared, lift in pairs:
            self.show(f"  {first} + {second}: lift {lift:.2f} ({shared:,} baskets)")
        self.show(self.lift_note())

    def show_also_bought_by_lift(self):
        """Ask for an item and show the items bought with it most above chance."""
        item_name = self.ask_text("Item name: ")
        min_shared = self.ask_min_shared()
        related = self.analytics.also_bought_by_lift(item_name, self.top_n, min_shared)
        if not related:
            self.show(f"No item shares {min_shared} or more baskets with {item_name}.")
            return
        self.show(f"Bought with {item_name}, highest lift first:")
        self.show_related_rows(related)

    def show_items_within_steps(self):
        """Ask for an item, a number of steps and a link strength; show what is linked."""
        item_name = self.ask_text("Item name: ")
        max_steps = self.ask_int("Steps (1 = bought in the same basket): ", 1)
        min_shared = self.ask_int("Only follow links shared by at least how many baskets? ", 1)
        found = self.analytics.items_within_steps(item_name, max_steps, min_shared)
        if not found:
            self.show(f"No item is linked to {item_name} by {min_shared} or more shared baskets.")
            return
        self.show(f"Found {len(found)} item(s) within {max_steps} step(s) of {item_name}:")
        self.show(f"  {'steps':>5}  {'item':<25}  reached from")
        for other, steps, reached_from in found:
            self.show(f"  {steps:>5}  {other:<25}  {reached_from}")

    def show_most_connected(self):
        """Show the items linked to the most others, by count and by shared baskets."""
        self.show(f"Top {self.top_n} items by how many different items they were bought with:")
        self.show_connected_rows(self.analytics.most_connected_items(self.top_n, False))
        self.show(f"Top {self.top_n} items by shared baskets over all their links:")
        self.show_connected_rows(self.analytics.most_connected_items(self.top_n, True))

    def show_connected_rows(self, rows):
        """Show (item_name, degree, weighted_degree) rows as a table."""
        self.show(f"  {'item':<25}  {'linked items':>12}  {'shared baskets':>14}")
        for item_name, degree, weighted_degree in rows:
            self.show(f"  {item_name:<25}  {degree:>12,}  {weighted_degree:>14,}")

    # ----- 8. Charts -----

    def save_charts(self):
        """Draw the four charts and save them as PNG files."""
        try:
            chart_paths = self.visualiser.save_all_charts(self.top_n)
        except OSError as error:
            logger.error("Saving charts failed: %s", error)
            self.show(f"The charts could not be saved: {error}")
            return
        self.show("Charts saved:")
        for chart_path in chart_paths:
            self.show(f"  {chart_path}")

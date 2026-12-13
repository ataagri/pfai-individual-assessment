"""All SQL queries on one dataset: searches, basket CRUD and summaries."""

import logging
from datetime import date, datetime

from psycopg import errors

logger = logging.getLogger(__name__)

# The column order of every record returned by the search methods, so the menu and the
# CSV exporter can label the values.
RECORD_COLUMNS = ("basket_id", "member_id", "basket_date", "item_name", "quantity")


class BasketRepository:
    """Run every query on one dataset through one connection.

    Each query is one fixed SQL string and every value goes in through a %s placeholder,
    so user input can never change what a query does (no SQL injection).

    Every query filters by self.dataset_id, so one user can never read or change another
    user's data: a basket_id typed by the user only matches a basket in this dataset.
    """

    def __init__(self, connection, dataset_id):
        """Keep the open connection and the dataset every query works on.

        Args:
            connection: an open psycopg connection from DatabaseManager.connect().
            dataset_id: the dataset this repository reads and changes.
        """
        self.connection = connection
        self.dataset_id = dataset_id

    # ----- Input checks -----

    @staticmethod
    def check_date(day):
        """Refuse anything that is not a plain date.

        Raises:
            TypeError: if day is not a datetime.date. A datetime is refused too: its
                time part would make "the same day" comparisons silently wrong.
        """
        if not isinstance(day, date) or isinstance(day, datetime):
            raise TypeError("Dates must be datetime.date values.")

    @staticmethod
    def check_limit(limit):
        """Refuse a row limit below 1, with a clear message.

        Raises:
            ValueError: if limit is less than 1.
        """
        if limit < 1:
            raise ValueError("The number of rows must be at least 1.")

    @staticmethod
    def check_quantity(quantity):
        """Refuse a quantity below 1; removing an item is a separate operation.

        Raises:
            ValueError: if quantity is less than 1.
        """
        if quantity < 1:
            raise ValueError("Quantity must be at least 1.")

    def get_item_id(self, item_name):
        """Find an item's id in this dataset, ignoring upper and lower case.

        Stored names are all lower case (DataCleaner), so comparing them with the typed
        name in lower case makes "Whole Milk" find "whole milk" and still uses the
        UNIQUE (dataset_id, item_name) index.

        Args:
            item_name: the item name to look up.

        Returns:
            int or None: the item_id, or None if no item has that name.
        """
        row = self.connection.execute(
            "SELECT item_id FROM items WHERE dataset_id = %s AND item_name = lower(%s)",
            (self.dataset_id, item_name),
        ).fetchone()
        if row is None:
            return None
        return row[0]

    def require_item_id(self, item_name):
        """Find an item's id, or refuse a name that is not in this dataset's items.

        New item names are not created here, so every item in the database has been
        through DataCleaner's standardisation.

        Raises:
            ValueError: if no item has that name.
        """
        item_id = self.get_item_id(item_name)
        if item_id is None:
            raise ValueError(f"Unknown item: {item_name}")
        return item_id

    def get_item_names(self):
        """Return this dataset's item names, A to Z, for the web app's item drop-downs.

        Returns:
            list of str, every item in the items table, including items in no basket.
        """
        rows = self.connection.execute(
            "SELECT item_name FROM items WHERE dataset_id = %s ORDER BY item_name",
            (self.dataset_id,),
        ).fetchall()
        return [row[0] for row in rows]

    # ----- Retrieve and search (M9) -----

    def get_records(self, limit):
        """Return the first records in date order, for viewing the cleaned data.

        Args:
            limit: the most rows to return (at least 1).

        Returns:
            list of tuples in RECORD_COLUMNS order; basket_date is a datetime.date.
        """
        self.check_limit(limit)
        return self.connection.execute(
            """SELECT b.basket_id, b.member_id, b.basket_date, i.item_name, bi.quantity
               FROM basket_items bi
               JOIN baskets b ON b.basket_id = bi.basket_id
               JOIN items i ON i.item_id = bi.item_id
               WHERE b.dataset_id = %s
               ORDER BY b.basket_date, b.basket_id, i.item_name
               LIMIT %s""",
            (self.dataset_id, limit),
        ).fetchall()

    def get_basket(self, basket_id):
        """Return every item in one basket.

        Args:
            basket_id: the basket to show.

        Returns:
            list of tuples in RECORD_COLUMNS order; empty if the basket is not in this
            dataset.
        """
        return self.connection.execute(
            """SELECT b.basket_id, b.member_id, b.basket_date, i.item_name, bi.quantity
               FROM basket_items bi
               JOIN baskets b ON b.basket_id = bi.basket_id
               JOIN items i ON i.item_id = bi.item_id
               WHERE b.dataset_id = %s AND b.basket_id = %s
               ORDER BY i.item_name""",
            (self.dataset_id, basket_id),
        ).fetchall()

    def get_basket_item_names(self):
        """Return which items are in which basket, to build the ItemGraph from.

        Returns:
            list of (basket_id, item_name) tuples, one per item per basket.
        """
        return self.connection.execute(
            """SELECT bi.basket_id, i.item_name
               FROM basket_items bi
               JOIN baskets b ON b.basket_id = bi.basket_id
               JOIN items i ON i.item_id = bi.item_id
               WHERE b.dataset_id = %s
               ORDER BY bi.basket_id, i.item_name""",
            (self.dataset_id,),
        ).fetchall()

    def find_by_member(self, member_id):
        """Return every item bought by one member, oldest basket first.

        Args:
            member_id: the member number.

        Returns:
            list of tuples in RECORD_COLUMNS order; empty for an unknown member.
        """
        records = self.connection.execute(
            """SELECT b.basket_id, b.member_id, b.basket_date, i.item_name, bi.quantity
               FROM basket_items bi
               JOIN baskets b ON b.basket_id = bi.basket_id
               JOIN items i ON i.item_id = bi.item_id
               WHERE b.dataset_id = %s AND b.member_id = %s
               ORDER BY b.basket_date, b.basket_id, i.item_name""",
            (self.dataset_id, member_id),
        ).fetchall()
        logger.info("Searched member %s: %d records", member_id, len(records))
        return records

    def find_by_item(self, item_name):
        """Return every purchase of one item, ignoring upper and lower case.

        The name is looked up first and the search filters on item_id, so it can use
        idx_basket_items_item.

        Args:
            item_name: the item name, for example "whole milk".

        Returns:
            list of tuples in RECORD_COLUMNS order; empty for an unknown item.
        """
        item_id = self.get_item_id(item_name)
        if item_id is None:
            logger.info("Searched item %s: unknown item", item_name)
            return []

        records = self.connection.execute(
            """SELECT b.basket_id, b.member_id, b.basket_date, i.item_name, bi.quantity
               FROM basket_items bi
               JOIN baskets b ON b.basket_id = bi.basket_id
               JOIN items i ON i.item_id = bi.item_id
               WHERE b.dataset_id = %s AND bi.item_id = %s
               ORDER BY b.basket_date, b.basket_id""",
            (self.dataset_id, item_id),
        ).fetchall()
        logger.info("Searched item %s: %d records", item_name, len(records))
        return records

    def find_by_date_range(self, start_date, end_date):
        """Return every record from start_date to end_date, both days included.

        basket_date is a real DATE column, so BETWEEN compares dates, not text, and
        can use idx_baskets_dataset_date.

        Args:
            start_date: first day, a datetime.date.
            end_date: last day, a datetime.date.

        Returns:
            list of tuples in RECORD_COLUMNS order.

        Raises:
            TypeError: if either value is not a date.
            ValueError: if start_date is after end_date.
        """
        self.check_date(start_date)
        self.check_date(end_date)
        if start_date > end_date:
            raise ValueError("The start date must not be after the end date.")

        records = self.connection.execute(
            """SELECT b.basket_id, b.member_id, b.basket_date, i.item_name, bi.quantity
               FROM basket_items bi
               JOIN baskets b ON b.basket_id = bi.basket_id
               JOIN items i ON i.item_id = bi.item_id
               WHERE b.dataset_id = %s AND b.basket_date BETWEEN %s AND %s
               ORDER BY b.basket_date, b.basket_id, i.item_name""",
            (self.dataset_id, start_date, end_date),
        ).fetchall()
        logger.info("Searched %s to %s: %d records", start_date, end_date, len(records))
        return records

    def find_by_date(self, day):
        """Return every record on one day (a date range of one day).

        Args:
            day: a datetime.date.

        Returns:
            list of tuples in RECORD_COLUMNS order.
        """
        return self.find_by_date_range(day, day)

    # ----- Combined filters (M42) -----

    def find_records(self, member_id=None, item_name=None, start_date=None, end_date=None,
                     month=None, year=None, min_basket_size=None, max_basket_size=None,
                     min_item_purchases=None, max_item_purchases=None):
        """Return the records that match every filter given; None switches a filter off.

        It is one fixed query: each filter is written as "value IS NULL OR condition",
        so a filter left as None is true for every row. No SQL text is ever built from
        the user's choices. With no filters at all it returns the whole dataset.

        Basket size is the size of the whole basket the record is in (items bought,
        repeats included), and item purchases is how often the item was bought in the
        whole dataset, so neither changes with the other filters.

        Args:
            member_id: one member number.
            item_name: one item, upper or lower case.
            start_date, end_date: first and last day, datetime.date values, both
                included.
            month: 1 to 12, in any year.
            year: for example 2015.
            min_basket_size, max_basket_size: basket size limits, both included.
            min_item_purchases, max_item_purchases: limits on the item's total
                purchases, both included.

        Returns:
            list of tuples in RECORD_COLUMNS order, oldest basket first.

        Raises:
            TypeError: if a date is not a datetime.date.
            ValueError: if a start is after its end, a minimum above its maximum, or
                the month is not 1 to 12.
        """
        self.check_filters(
            start_date, end_date, month,
            [(min_basket_size, max_basket_size), (min_item_purchases, max_item_purchases)],
        )
        filters = {
            "dataset_id": self.dataset_id,
            "member_id": member_id,
            "item_name": item_name,
            "start_date": start_date,
            "end_date": end_date,
            "month": month,
            "year": year,
            "min_basket_size": min_basket_size,
            "max_basket_size": max_basket_size,
            "min_item_purchases": min_item_purchases,
            "max_item_purchases": max_item_purchases,
        }
        # CAST tells PostgreSQL the type of a NULL parameter, which it cannot guess.
        records = self.connection.execute(
            """WITH basket_sizes AS (
                   SELECT b.basket_id, SUM(bi.quantity) AS basket_size
                   FROM baskets b
                   JOIN basket_items bi ON bi.basket_id = b.basket_id
                   WHERE b.dataset_id = %(dataset_id)s
                   GROUP BY b.basket_id
               ),
               item_purchases AS (
                   SELECT i.item_id, SUM(bi.quantity) AS purchases
                   FROM items i
                   JOIN basket_items bi ON bi.item_id = i.item_id
                   WHERE i.dataset_id = %(dataset_id)s
                   GROUP BY i.item_id
               )
               SELECT b.basket_id, b.member_id, b.basket_date, i.item_name, bi.quantity
               FROM basket_items bi
               JOIN baskets b ON b.basket_id = bi.basket_id
               JOIN items i ON i.item_id = bi.item_id
               JOIN basket_sizes bs ON bs.basket_id = b.basket_id
               JOIN item_purchases ip ON ip.item_id = i.item_id
               WHERE b.dataset_id = %(dataset_id)s
                 AND (CAST(%(member_id)s AS INTEGER) IS NULL
                      OR b.member_id = %(member_id)s)
                 AND (CAST(%(item_name)s AS TEXT) IS NULL
                      OR i.item_name = lower(%(item_name)s))
                 AND (CAST(%(start_date)s AS DATE) IS NULL
                      OR b.basket_date >= %(start_date)s)
                 AND (CAST(%(end_date)s AS DATE) IS NULL
                      OR b.basket_date <= %(end_date)s)
                 AND (CAST(%(month)s AS INTEGER) IS NULL
                      OR EXTRACT(MONTH FROM b.basket_date) = %(month)s)
                 AND (CAST(%(year)s AS INTEGER) IS NULL
                      OR EXTRACT(YEAR FROM b.basket_date) = %(year)s)
                 AND (CAST(%(min_basket_size)s AS INTEGER) IS NULL
                      OR bs.basket_size >= %(min_basket_size)s)
                 AND (CAST(%(max_basket_size)s AS INTEGER) IS NULL
                      OR bs.basket_size <= %(max_basket_size)s)
                 AND (CAST(%(min_item_purchases)s AS INTEGER) IS NULL
                      OR ip.purchases >= %(min_item_purchases)s)
                 AND (CAST(%(max_item_purchases)s AS INTEGER) IS NULL
                      OR ip.purchases <= %(max_item_purchases)s)
               ORDER BY b.basket_date, b.basket_id, i.item_name""",
            filters,
        ).fetchall()
        logger.info("Combined filter %s: %d records", filters, len(records))
        return records

    def check_filters(self, start_date, end_date, month, limit_pairs):
        """Refuse combined filters that can never match, with a clear message.

        Args:
            start_date, end_date: datetime.date values or None.
            month: 1 to 12 or None.
            limit_pairs: list of (minimum, maximum) tuples; either may be None.

        Raises:
            TypeError: if a date is not a datetime.date.
            ValueError: if a start is after its end, a minimum above its maximum, or
                the month is not 1 to 12.
        """
        for day in (start_date, end_date):
            if day is not None:
                self.check_date(day)
        if start_date is not None and end_date is not None and start_date > end_date:
            raise ValueError("The start date must not be after the end date.")
        if month is not None and not 1 <= month <= 12:
            raise ValueError("The month must be from 1 to 12.")
        for minimum, maximum in limit_pairs:
            if minimum is not None and maximum is not None and minimum > maximum:
                raise ValueError("A minimum must not be above its maximum.")

    # ----- Add, update and delete (M10) -----

    def add_basket(self, member_id, basket_date, items):
        """Create a basket with its items, in one transaction.

        A new member number is added to members first. If any item is unknown, nothing
        is saved, so a half-made basket can never stay in the database.

        Args:
            member_id: the member number.
            basket_date: a datetime.date.
            items: dict of item name to quantity, with at least one item.

        Returns:
            int: the new basket_id.

        Raises:
            TypeError: if basket_date is not a date.
            ValueError: if items is empty, an item is unknown, a quantity is below 1,
                or the member already has a basket on that day.
        """
        self.check_date(basket_date)
        if not items:
            raise ValueError("A basket needs at least one item.")
        for quantity in items.values():
            self.check_quantity(quantity)

        try:
            with self.connection.transaction():
                self.connection.execute(
                    """INSERT INTO members (dataset_id, member_id) VALUES (%s, %s)
                       ON CONFLICT DO NOTHING""",
                    (self.dataset_id, member_id),
                )
                basket_id = self.connection.execute(
                    """INSERT INTO baskets (dataset_id, member_id, basket_date)
                       VALUES (%s, %s, %s) RETURNING basket_id""",
                    (self.dataset_id, member_id, basket_date),
                ).fetchone()[0]
                for item_name, quantity in items.items():
                    self.write_basket_item(basket_id, item_name, quantity)
        except errors.UniqueViolation as error:
            # UNIQUE (dataset_id, member_id, basket_date): one basket per member per day.
            logger.warning("Refused basket for member %s on %s: %s", member_id, basket_date, error)
            raise ValueError(
                f"Member {member_id} already has a basket on {basket_date}. Add items to it instead."
            ) from error

        logger.info("Added basket %d for member %s on %s", basket_id, member_id, basket_date)
        return basket_id

    def add_item_to_basket(self, basket_id, item_name, quantity):
        """Add an item to an existing basket; if it is already there, raise its quantity.

        Args:
            basket_id: the basket to change.
            item_name: an item from this dataset's items.
            quantity: how many to add (at least 1).

        Returns:
            bool: True if the item was added, False if the basket is not in this dataset.

        Raises:
            ValueError: if the item is unknown or the quantity is below 1.
        """
        self.check_quantity(quantity)
        if not self.basket_exists(basket_id):
            return False
        with self.connection.transaction():
            self.write_basket_item(basket_id, item_name, quantity)
        logger.info("Added %d x %s to basket %s", quantity, item_name, basket_id)
        return True

    def write_basket_item(self, basket_id, item_name, quantity):
        """Insert one basket item inside the caller's transaction.

        The caller must already know the basket is in this dataset. Buying an item
        again in the same basket adds to its quantity instead of a second row, the same
        rule DataCleaner applied to duplicate rows.

        Raises:
            ValueError: if the item is unknown.
        """
        item_id = self.require_item_id(item_name)
        self.connection.execute(
            """INSERT INTO basket_items (basket_id, item_id, quantity) VALUES (%s, %s, %s)
               ON CONFLICT (basket_id, item_id)
               DO UPDATE SET quantity = basket_items.quantity + EXCLUDED.quantity""",
            (basket_id, item_id, quantity),
        )

    def basket_exists(self, basket_id):
        """Return True if a basket with this id exists in this dataset."""
        row = self.connection.execute(
            "SELECT 1 FROM baskets WHERE dataset_id = %s AND basket_id = %s",
            (self.dataset_id, basket_id),
        ).fetchone()
        return row is not None

    def update_basket_date(self, basket_id, new_date):
        """Move a basket to another day.

        Args:
            basket_id: the basket to change.
            new_date: a datetime.date.

        Returns:
            bool: True if the basket was changed, False if it is not in this dataset.

        Raises:
            TypeError: if new_date is not a date.
            ValueError: if the member already has a basket on new_date.
        """
        self.check_date(new_date)
        try:
            with self.connection.transaction():
                cursor = self.connection.execute(
                    "UPDATE baskets SET basket_date = %s WHERE dataset_id = %s AND basket_id = %s",
                    (new_date, self.dataset_id, basket_id),
                )
        except errors.UniqueViolation as error:
            logger.warning("Refused date change for basket %s: %s", basket_id, error)
            raise ValueError(f"This member already has a basket on {new_date}.") from error

        changed = cursor.rowcount > 0
        if changed:
            logger.info("Moved basket %s to %s", basket_id, new_date)
        return changed

    def update_item_quantity(self, basket_id, item_name, quantity):
        """Set the quantity of an item already in a basket.

        Args:
            basket_id: the basket to change.
            item_name: an item from this dataset's items.
            quantity: the new quantity (at least 1).

        Returns:
            bool: True if changed, False if the basket does not contain the item.

        Raises:
            ValueError: if the item is unknown or the quantity is below 1.
        """
        self.check_quantity(quantity)
        item_id = self.require_item_id(item_name)
        cursor = self.connection.execute(
            """UPDATE basket_items bi SET quantity = %s
               FROM baskets b
               WHERE b.basket_id = bi.basket_id AND b.dataset_id = %s
                 AND bi.basket_id = %s AND bi.item_id = %s""",
            (quantity, self.dataset_id, basket_id, item_id),
        )

        changed = cursor.rowcount > 0
        if changed:
            logger.info("Set %s in basket %s to quantity %d", item_name, basket_id, quantity)
        return changed

    def remove_item_from_basket(self, basket_id, item_name):
        """Remove one item from a basket.

        The last item cannot be removed, so no basket is ever left empty; delete the
        basket instead.

        Args:
            basket_id: the basket to change.
            item_name: an item from this dataset's items.

        Returns:
            bool: True if removed, False if the basket does not contain the item.

        Raises:
            ValueError: if the item is unknown or it is the basket's last item.
        """
        item_id = self.require_item_id(item_name)
        with self.connection.transaction():
            cursor = self.connection.execute(
                """DELETE FROM basket_items bi
                   USING baskets b
                   WHERE b.basket_id = bi.basket_id AND b.dataset_id = %s
                     AND bi.basket_id = %s AND bi.item_id = %s""",
                (self.dataset_id, basket_id, item_id),
            )
            if cursor.rowcount == 0:
                return False
            remaining = self.connection.execute(
                """SELECT COUNT(*) FROM basket_items bi
                   JOIN baskets b ON b.basket_id = bi.basket_id
                   WHERE b.dataset_id = %s AND bi.basket_id = %s""",
                (self.dataset_id, basket_id),
            ).fetchone()[0]
            if remaining == 0:
                # Raising inside the transaction block rolls the delete back.
                raise ValueError("This is the basket's last item. Delete the basket instead.")

        logger.info("Removed %s from basket %s", item_name, basket_id)
        return True

    def delete_basket(self, basket_id):
        """Delete a basket; ON DELETE CASCADE deletes its items with it. The member is kept.

        Args:
            basket_id: the basket to delete.

        Returns:
            bool: True if deleted, False if it is not in this dataset.
        """
        cursor = self.connection.execute(
            "DELETE FROM baskets WHERE dataset_id = %s AND basket_id = %s",
            (self.dataset_id, basket_id),
        )

        deleted = cursor.rowcount > 0
        if deleted:
            logger.info("Deleted basket %s", basket_id)
        return deleted

    # ----- Summary queries (M11) -----

    def get_totals(self):
        """Count this dataset's rows in each table and its total number of purchases.

        Purchases is the sum of quantities, which equals the number of rows in the
        original CSV, because each duplicate row became one extra unit of quantity.

        Returns:
            dict with keys members, items, baskets, basket_items, purchases.
        """
        row = self.connection.execute(
            """SELECT
                 (SELECT COUNT(*) FROM members WHERE dataset_id = %(dataset_id)s),
                 (SELECT COUNT(*) FROM items WHERE dataset_id = %(dataset_id)s),
                 (SELECT COUNT(*) FROM baskets WHERE dataset_id = %(dataset_id)s),
                 (SELECT COUNT(*) FROM basket_items bi
                    JOIN baskets b ON b.basket_id = bi.basket_id
                    WHERE b.dataset_id = %(dataset_id)s),
                 (SELECT COALESCE(SUM(bi.quantity), 0) FROM basket_items bi
                    JOIN baskets b ON b.basket_id = bi.basket_id
                    WHERE b.dataset_id = %(dataset_id)s)""",
            {"dataset_id": self.dataset_id},
        ).fetchone()
        return {
            "members": row[0],
            "items": row[1],
            "baskets": row[2],
            "basket_items": row[3],
            "purchases": row[4],
        }

    def top_items(self, limit):
        """Return the most purchased items.

        Ties are broken by name so the result is the same every time.

        Args:
            limit: how many items to return (at least 1).

        Returns:
            list of (item_name, purchases, baskets) tuples, most purchased first.
        """
        self.check_limit(limit)
        return self.connection.execute(
            """SELECT i.item_name, SUM(bi.quantity) AS purchases, COUNT(*) AS baskets
               FROM basket_items bi
               JOIN items i ON i.item_id = bi.item_id
               WHERE i.dataset_id = %s
               GROUP BY i.item_id
               ORDER BY purchases DESC, i.item_name
               LIMIT %s""",
            (self.dataset_id, limit),
        ).fetchall()

    def bottom_items(self, limit):
        """Return the least purchased items.

        LEFT JOIN keeps an item with no purchases left (for example after its baskets
        were deleted), so it shows as 0 instead of disappearing from the list.

        Args:
            limit: how many items to return (at least 1).

        Returns:
            list of (item_name, purchases, baskets) tuples, least purchased first.
        """
        self.check_limit(limit)
        return self.connection.execute(
            """SELECT i.item_name, COALESCE(SUM(bi.quantity), 0) AS purchases,
                      COUNT(bi.basket_id) AS baskets
               FROM items i
               LEFT JOIN basket_items bi ON bi.item_id = i.item_id
               WHERE i.dataset_id = %s
               GROUP BY i.item_id
               ORDER BY purchases, i.item_name
               LIMIT %s""",
            (self.dataset_id, limit),
        ).fetchall()

    def get_item_basket_count(self, item_name):
        """Find an item, ignoring case, and count the baskets that contain it.

        Args:
            item_name: the item name, for example "Whole Milk".

        Returns:
            (stored_item_name, baskets) tuple, or None for an unknown item.
        """
        return self.connection.execute(
            """SELECT i.item_name, COUNT(bi.basket_id)
               FROM items i
               LEFT JOIN basket_items bi ON bi.item_id = i.item_id
               WHERE i.dataset_id = %s AND i.item_name = lower(%s)
               GROUP BY i.item_id""",
            (self.dataset_id, item_name),
        ).fetchone()

    def get_member_activity(self):
        """Return baskets and purchases for every member, including members with none.

        Returns:
            list of (member_id, baskets, purchases) tuples, ordered by member_id.
        """
        return self.connection.execute(
            """SELECT m.member_id, COUNT(DISTINCT b.basket_id) AS baskets,
                      COALESCE(SUM(bi.quantity), 0) AS purchases
               FROM members m
               LEFT JOIN baskets b
                 ON b.dataset_id = m.dataset_id AND b.member_id = m.member_id
               LEFT JOIN basket_items bi ON bi.basket_id = b.basket_id
               WHERE m.dataset_id = %s
               GROUP BY m.member_id
               ORDER BY m.member_id""",
            (self.dataset_id,),
        ).fetchall()

    def get_member_last_baskets(self):
        """Return each member's last basket date, baskets and purchases, for segments (M50).

        Members whose baskets were all deleted are kept, with no date and 0 baskets.

        Returns:
            list of (member_id, last_basket_date, baskets, purchases) tuples, ordered by
            member_id; last_basket_date is a datetime.date, or None with no baskets.
        """
        return self.connection.execute(
            """SELECT m.member_id, MAX(b.basket_date) AS last_basket_date,
                      COUNT(DISTINCT b.basket_id) AS baskets,
                      COALESCE(SUM(bi.quantity), 0) AS purchases
               FROM members m
               LEFT JOIN baskets b
                 ON b.dataset_id = m.dataset_id AND b.member_id = m.member_id
               LEFT JOIN basket_items bi ON bi.basket_id = b.basket_id
               WHERE m.dataset_id = %s
               GROUP BY m.member_id
               ORDER BY m.member_id""",
            (self.dataset_id,),
        ).fetchall()

    def get_item_purchase_days(self):
        """Return the days each member bought each item, for repeat purchases (M51).

        A member has at most one basket a day, so every row is a different day.

        Returns:
            list of (item_name, member_id, basket_date) tuples, ordered by item, then
            member, then date.
        """
        return self.connection.execute(
            """SELECT i.item_name, b.member_id, b.basket_date
               FROM basket_items bi
               JOIN baskets b ON b.basket_id = bi.basket_id
               JOIN items i ON i.item_id = bi.item_id
               WHERE b.dataset_id = %s
               ORDER BY i.item_name, b.member_id, b.basket_date""",
            (self.dataset_id,),
        ).fetchall()

    def get_basket_sizes(self):
        """Return the size of every basket: the number of items bought, repeats included.

        Returns:
            list of ints, one per basket, in basket_id order.
        """
        rows = self.connection.execute(
            """SELECT SUM(bi.quantity)
               FROM basket_items bi
               JOIN baskets b ON b.basket_id = bi.basket_id
               WHERE b.dataset_id = %s
               GROUP BY bi.basket_id
               ORDER BY bi.basket_id""",
            (self.dataset_id,),
        ).fetchall()
        return [row[0] for row in rows]

    def get_daily_basket_counts(self):
        """Count the baskets on each day that has at least one.

        Returns:
            list of (datetime.date, baskets) tuples, oldest first.
        """
        return self.connection.execute(
            """SELECT basket_date, COUNT(*) FROM baskets
               WHERE dataset_id = %s
               GROUP BY basket_date
               ORDER BY basket_date""",
            (self.dataset_id,),
        ).fetchall()

    def get_item_baskets_by_year(self):
        """Count, for each item and year, the baskets that contain the item.

        Returns:
            list of (item_name, year, baskets) tuples, ordered by item, then year.
        """
        return self.connection.execute(
            """SELECT i.item_name, CAST(EXTRACT(YEAR FROM b.basket_date) AS INTEGER) AS year,
                      COUNT(*) AS baskets
               FROM basket_items bi
               JOIN baskets b ON b.basket_id = bi.basket_id
               JOIN items i ON i.item_id = bi.item_id
               WHERE b.dataset_id = %s
               GROUP BY i.item_name, year
               ORDER BY i.item_name, year""",
            (self.dataset_id,),
        ).fetchall()

    def top_members(self, limit):
        """Return the members with the most baskets (shopping trips).

        Args:
            limit: how many members to return (at least 1).

        Returns:
            list of (member_id, baskets, purchases) tuples, most baskets first.
        """
        self.check_limit(limit)
        return self.connection.execute(
            """SELECT b.member_id, COUNT(DISTINCT b.basket_id) AS baskets,
                      SUM(bi.quantity) AS purchases
               FROM baskets b
               JOIN basket_items bi ON bi.basket_id = b.basket_id
               WHERE b.dataset_id = %s
               GROUP BY b.member_id
               ORDER BY baskets DESC, purchases DESC, b.member_id
               LIMIT %s""",
            (self.dataset_id, limit),
        ).fetchall()

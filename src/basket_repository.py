"""All SQL queries on the basket database: searches, basket CRUD and summaries."""

import logging
import sqlite3
from datetime import date, datetime

logger = logging.getLogger(__name__)

# The column order of every record returned by the search methods, so the menu and the
# CSV exporter can label the values.
RECORD_COLUMNS = ("basket_id", "member_id", "basket_date", "item_name", "quantity")


class BasketRepository:
    """Run every query on the database through one connection.

    Each query is one fixed SQL string and every value goes in through a ? placeholder,
    so user input can never change what a query does (no SQL injection).
    """

    def __init__(self, connection):
        """Keep the open connection made by DatabaseManager.connect().

        Args:
            connection: an open sqlite3.Connection with the tables already created.
        """
        self.connection = connection

    # ----- Input checks -----

    @staticmethod
    def date_to_text(day):
        """Turn a date into the YYYY-MM-DD text stored in the baskets table.

        Args:
            day: a datetime.date.

        Returns:
            str: the date as YYYY-MM-DD.

        Raises:
            TypeError: if day is not a date. A datetime is refused too, because its
                isoformat() adds a time and would never equal a stored date.
        """
        if not isinstance(day, date) or isinstance(day, datetime):
            raise TypeError("Dates must be datetime.date values.")
        return day.isoformat()

    @staticmethod
    def check_limit(limit):
        """Refuse a row limit below 1.

        SQLite reads LIMIT -1 as "no limit", so a negative number would silently
        return every row instead of failing.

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
        """Find an item's id, ignoring upper and lower case.

        Stored names are all lower case, so "Whole Milk" finds "whole milk".

        Args:
            item_name: the item name to look up.

        Returns:
            int or None: the item_id, or None if no item has that name.
        """
        row = self.connection.execute(
            "SELECT item_id FROM items WHERE item_name = ? COLLATE NOCASE", (item_name,)
        ).fetchone()
        if row is None:
            return None
        return row[0]

    def require_item_id(self, item_name):
        """Find an item's id, or refuse a name that is not in the items table.

        New item names are not created here, so every item in the database has been
        through DataCleaner's standardisation.

        Raises:
            ValueError: if no item has that name.
        """
        item_id = self.get_item_id(item_name)
        if item_id is None:
            raise ValueError(f"Unknown item: {item_name}")
        return item_id

    # ----- Retrieve and search (M9) -----

    def get_records(self, limit):
        """Return the first records in date order, for viewing the cleaned data.

        Args:
            limit: the most rows to return (at least 1).

        Returns:
            list of tuples in RECORD_COLUMNS order.
        """
        self.check_limit(limit)
        return self.connection.execute(
            """SELECT b.basket_id, b.member_id, b.basket_date, i.item_name, bi.quantity
               FROM basket_items bi
               JOIN baskets b ON b.basket_id = bi.basket_id
               JOIN items i ON i.item_id = bi.item_id
               ORDER BY b.basket_date, b.basket_id, i.item_name
               LIMIT ?""",
            (limit,),
        ).fetchall()

    def get_basket(self, basket_id):
        """Return every item in one basket.

        Args:
            basket_id: the basket to show.

        Returns:
            list of tuples in RECORD_COLUMNS order; empty if the basket does not exist.
        """
        return self.connection.execute(
            """SELECT b.basket_id, b.member_id, b.basket_date, i.item_name, bi.quantity
               FROM basket_items bi
               JOIN baskets b ON b.basket_id = bi.basket_id
               JOIN items i ON i.item_id = bi.item_id
               WHERE b.basket_id = ?
               ORDER BY i.item_name""",
            (basket_id,),
        ).fetchall()

    def get_basket_item_names(self):
        """Return which items are in which basket, to build the ItemGraph from.

        Returns:
            list of (basket_id, item_name) tuples, one per item per basket.
        """
        return self.connection.execute(
            """SELECT bi.basket_id, i.item_name
               FROM basket_items bi
               JOIN items i ON i.item_id = bi.item_id
               ORDER BY bi.basket_id, i.item_name"""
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
               WHERE b.member_id = ?
               ORDER BY b.basket_date, b.basket_id, i.item_name""",
            (member_id,),
        ).fetchall()
        logger.info("Searched member %s: %d records", member_id, len(records))
        return records

    def find_by_item(self, item_name):
        """Return every purchase of one item, ignoring upper and lower case.

        The name is looked up first and the search filters on item_id. Filtering on
        the name with COLLATE NOCASE in the join made SQLite scan every basket item
        instead of using idx_basket_items_item (seen with EXPLAIN QUERY PLAN).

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
               WHERE bi.item_id = ?
               ORDER BY b.basket_date, b.basket_id""",
            (item_id,),
        ).fetchall()
        logger.info("Searched item %s: %d records", item_name, len(records))
        return records

    def find_by_date_range(self, start_date, end_date):
        """Return every record from start_date to end_date, both days included.

        Dates are stored as YYYY-MM-DD text, which sorts in the same order as the
        dates themselves, so BETWEEN compares them correctly and uses idx_baskets_date.

        Args:
            start_date: first day, a datetime.date.
            end_date: last day, a datetime.date.

        Returns:
            list of tuples in RECORD_COLUMNS order.

        Raises:
            TypeError: if either value is not a date.
            ValueError: if start_date is after end_date.
        """
        start_text = self.date_to_text(start_date)
        end_text = self.date_to_text(end_date)
        if start_date > end_date:
            raise ValueError("The start date must not be after the end date.")

        records = self.connection.execute(
            """SELECT b.basket_id, b.member_id, b.basket_date, i.item_name, bi.quantity
               FROM basket_items bi
               JOIN baskets b ON b.basket_id = bi.basket_id
               JOIN items i ON i.item_id = bi.item_id
               WHERE b.basket_date BETWEEN ? AND ?
               ORDER BY b.basket_date, b.basket_id, i.item_name""",
            (start_text, end_text),
        ).fetchall()
        logger.info("Searched %s to %s: %d records", start_text, end_text, len(records))
        return records

    def find_by_date(self, day):
        """Return every record on one day (a date range of one day).

        Args:
            day: a datetime.date.

        Returns:
            list of tuples in RECORD_COLUMNS order.
        """
        return self.find_by_date_range(day, day)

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
        date_text = self.date_to_text(basket_date)
        if not items:
            raise ValueError("A basket needs at least one item.")
        for quantity in items.values():
            self.check_quantity(quantity)

        try:
            with self.connection:
                self.connection.execute(
                    "INSERT OR IGNORE INTO members (member_id) VALUES (?)", (member_id,)
                )
                cursor = self.connection.execute(
                    "INSERT INTO baskets (member_id, basket_date) VALUES (?, ?)",
                    (member_id, date_text),
                )
                basket_id = cursor.lastrowid
                for item_name, quantity in items.items():
                    self.write_basket_item(basket_id, item_name, quantity)
        except sqlite3.IntegrityError as error:
            # UNIQUE(member_id, basket_date): one basket per member per day.
            logger.warning("Refused basket for member %s on %s: %s", member_id, date_text, error)
            raise ValueError(
                f"Member {member_id} already has a basket on {date_text}. Add items to it instead."
            ) from error

        logger.info("Added basket %d for member %s on %s", basket_id, member_id, date_text)
        return basket_id

    def add_item_to_basket(self, basket_id, item_name, quantity):
        """Add an item to an existing basket; if it is already there, raise its quantity.

        Args:
            basket_id: the basket to change.
            item_name: an item from the items table.
            quantity: how many to add (at least 1).

        Returns:
            bool: True if the item was added, False if the basket does not exist.

        Raises:
            ValueError: if the item is unknown or the quantity is below 1.
        """
        self.check_quantity(quantity)
        if not self.basket_exists(basket_id):
            return False
        with self.connection:
            self.write_basket_item(basket_id, item_name, quantity)
        logger.info("Added %d x %s to basket %s", quantity, item_name, basket_id)
        return True

    def write_basket_item(self, basket_id, item_name, quantity):
        """Insert one basket item without committing; the caller owns the transaction.

        Buying an item again in the same basket adds to its quantity instead of a
        second row, the same rule DataCleaner applied to duplicate rows.

        Raises:
            ValueError: if the item is unknown.
        """
        item_id = self.require_item_id(item_name)
        self.connection.execute(
            """INSERT INTO basket_items (basket_id, item_id, quantity) VALUES (?, ?, ?)
               ON CONFLICT (basket_id, item_id) DO UPDATE SET quantity = quantity + excluded.quantity""",
            (basket_id, item_id, quantity),
        )

    def basket_exists(self, basket_id):
        """Return True if a basket with this id exists."""
        row = self.connection.execute(
            "SELECT 1 FROM baskets WHERE basket_id = ?", (basket_id,)
        ).fetchone()
        return row is not None

    def update_basket_date(self, basket_id, new_date):
        """Move a basket to another day.

        Args:
            basket_id: the basket to change.
            new_date: a datetime.date.

        Returns:
            bool: True if the basket was changed, False if it does not exist.

        Raises:
            TypeError: if new_date is not a date.
            ValueError: if the member already has a basket on new_date.
        """
        date_text = self.date_to_text(new_date)
        try:
            with self.connection:
                cursor = self.connection.execute(
                    "UPDATE baskets SET basket_date = ? WHERE basket_id = ?",
                    (date_text, basket_id),
                )
        except sqlite3.IntegrityError as error:
            logger.warning("Refused date change for basket %s: %s", basket_id, error)
            raise ValueError(
                f"This member already has a basket on {date_text}."
            ) from error

        changed = cursor.rowcount > 0
        if changed:
            logger.info("Moved basket %s to %s", basket_id, date_text)
        return changed

    def update_item_quantity(self, basket_id, item_name, quantity):
        """Set the quantity of an item already in a basket.

        Args:
            basket_id: the basket to change.
            item_name: an item from the items table.
            quantity: the new quantity (at least 1).

        Returns:
            bool: True if changed, False if the basket does not contain the item.

        Raises:
            ValueError: if the item is unknown or the quantity is below 1.
        """
        self.check_quantity(quantity)
        item_id = self.require_item_id(item_name)
        with self.connection:
            cursor = self.connection.execute(
                "UPDATE basket_items SET quantity = ? WHERE basket_id = ? AND item_id = ?",
                (quantity, basket_id, item_id),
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
            item_name: an item from the items table.

        Returns:
            bool: True if removed, False if the basket does not contain the item.

        Raises:
            ValueError: if the item is unknown or it is the basket's last item.
        """
        item_id = self.require_item_id(item_name)
        with self.connection:
            cursor = self.connection.execute(
                "DELETE FROM basket_items WHERE basket_id = ? AND item_id = ?",
                (basket_id, item_id),
            )
            if cursor.rowcount == 0:
                return False
            remaining = self.connection.execute(
                "SELECT COUNT(*) FROM basket_items WHERE basket_id = ?", (basket_id,)
            ).fetchone()[0]
            if remaining == 0:
                # Raising inside the with block rolls the delete back.
                raise ValueError("This is the basket's last item. Delete the basket instead.")

        logger.info("Removed %s from basket %s", item_name, basket_id)
        return True

    def delete_basket(self, basket_id):
        """Delete a basket and its items, in one transaction.

        Its items are deleted first, because the foreign key would refuse to delete a
        basket that basket_items still points to. The member is kept.

        Args:
            basket_id: the basket to delete.

        Returns:
            bool: True if deleted, False if it does not exist.
        """
        with self.connection:
            self.connection.execute("DELETE FROM basket_items WHERE basket_id = ?", (basket_id,))
            cursor = self.connection.execute(
                "DELETE FROM baskets WHERE basket_id = ?", (basket_id,)
            )

        deleted = cursor.rowcount > 0
        if deleted:
            logger.info("Deleted basket %s", basket_id)
        return deleted

    # ----- Summary queries (M11) -----

    def get_totals(self):
        """Count the rows in each table and the total number of purchases.

        Purchases is the sum of quantities, which equals the number of rows in the
        original CSV, because each duplicate row became one extra unit of quantity.

        Returns:
            dict with keys members, items, baskets, basket_items, purchases.
        """
        row = self.connection.execute(
            """SELECT (SELECT COUNT(*) FROM members),
                      (SELECT COUNT(*) FROM items),
                      (SELECT COUNT(*) FROM baskets),
                      (SELECT COUNT(*) FROM basket_items),
                      (SELECT COALESCE(SUM(quantity), 0) FROM basket_items)"""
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
               GROUP BY i.item_id
               ORDER BY purchases DESC, i.item_name
               LIMIT ?""",
            (limit,),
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
               GROUP BY i.item_id
               ORDER BY purchases, i.item_name
               LIMIT ?""",
            (limit,),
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
               WHERE i.item_name = ? COLLATE NOCASE
               GROUP BY i.item_id""",
            (item_name,),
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
               LEFT JOIN baskets b ON b.member_id = m.member_id
               LEFT JOIN basket_items bi ON bi.basket_id = b.basket_id
               GROUP BY m.member_id
               ORDER BY m.member_id"""
        ).fetchall()

    def get_basket_sizes(self):
        """Return the size of every basket: the number of items bought, repeats included.

        Returns:
            list of ints, one per basket, in basket_id order.
        """
        rows = self.connection.execute(
            """SELECT SUM(quantity) FROM basket_items
               GROUP BY basket_id
               ORDER BY basket_id"""
        ).fetchall()
        return [row[0] for row in rows]

    def get_daily_basket_counts(self):
        """Count the baskets on each day that has at least one.

        Returns:
            list of (basket_date, baskets) tuples, date as YYYY-MM-DD text, oldest first.
        """
        return self.connection.execute(
            """SELECT basket_date, COUNT(*) FROM baskets
               GROUP BY basket_date
               ORDER BY basket_date"""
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
               GROUP BY b.member_id
               ORDER BY baskets DESC, purchases DESC, b.member_id
               LIMIT ?""",
            (limit,),
        ).fetchall()

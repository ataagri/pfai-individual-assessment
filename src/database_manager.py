"""Create the SQLite database and fill it with the cleaned basket data."""

import logging
import os
import sqlite3

logger = logging.getLogger(__name__)

# The whole schema as one fixed script. IF NOT EXISTS makes it safe to run on every start.
SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
    member_id INTEGER PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS items (
    item_id INTEGER PRIMARY KEY,
    item_name TEXT UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS baskets (
    basket_id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members (member_id),
    basket_date TEXT NOT NULL,
    UNIQUE (member_id, basket_date)
);

CREATE TABLE IF NOT EXISTS basket_items (
    basket_item_id INTEGER PRIMARY KEY,
    basket_id INTEGER NOT NULL REFERENCES baskets (basket_id),
    item_id INTEGER NOT NULL REFERENCES items (item_id),
    quantity INTEGER NOT NULL DEFAULT 1,
    UNIQUE (basket_id, item_id)
);

-- The UNIQUE constraints above already give SQLite an index on baskets(member_id, ...)
-- and basket_items(basket_id, ...), so member searches and basket lookups are covered.
-- These two cover the remaining searches: by date range and by item.
CREATE INDEX IF NOT EXISTS idx_baskets_date ON baskets (basket_date);
CREATE INDEX IF NOT EXISTS idx_basket_items_item ON basket_items (item_id);
"""


class DatabaseManager:
    """Own the database connection, create the tables and load the cleaned data."""

    def __init__(self, database_path):
        """Store the path; the database is not opened until connect() is called.

        Args:
            database_path: path of the SQLite file from config.json ("database"),
                or ":memory:" for a temporary database in tests.
        """
        self.database_path = database_path
        self.connection = None

    def connect(self):
        """Open the database, creating its folder if needed, and turn on foreign keys.

        Returns:
            sqlite3.Connection: the open connection, also kept as self.connection.
        """
        folder = os.path.dirname(self.database_path)
        if folder:
            os.makedirs(folder, exist_ok=True)

        self.connection = sqlite3.connect(self.database_path)
        # SQLite ignores REFERENCES unless this is set on every new connection.
        self.connection.execute("PRAGMA foreign_keys = ON")
        logger.info("Connected to database %s", self.database_path)
        return self.connection

    def create_tables(self):
        """Create the four tables and their indexes if they do not exist yet."""
        self.connection.executescript(SCHEMA)
        logger.info("Database tables and indexes are ready")

    def insert_cleaned_data(self, cleaned):
        """Replace the contents of every table with the cleaned data.

        Everything runs in one transaction: if any insert fails, the database is
        rolled back and keeps the data it had before.

        Args:
            cleaned: the DataFrame returned by DataCleaner.clean(), with columns
                basket_id, member_id, basket_date, item_name, quantity.

        Returns:
            dict: the number of rows inserted into each table.

        Raises:
            ValueError: if cleaned has no rows, so a mistake cannot empty the database.
            sqlite3.IntegrityError: if the data breaks a key or constraint.
        """
        if cleaned.empty:
            logger.error("Refused to load an empty dataset into the database")
            raise ValueError("There is no cleaned data to insert.")

        try:
            with self.connection:
                self.clear_tables()
                counts = {
                    "members": self.insert_members(cleaned),
                    "items": self.insert_items(cleaned),
                    "baskets": self.insert_baskets(cleaned),
                    "basket_items": self.insert_basket_items(cleaned),
                }
        except sqlite3.IntegrityError as error:
            logger.error("Database load failed and was rolled back: %s", error)
            raise

        logger.info("Inserted into database: %s", counts)
        return counts

    def clear_tables(self):
        """Delete every row, children first, so no foreign key is left pointing nowhere."""
        self.connection.execute("DELETE FROM basket_items")
        self.connection.execute("DELETE FROM baskets")
        self.connection.execute("DELETE FROM items")
        self.connection.execute("DELETE FROM members")

    def insert_members(self, cleaned):
        """Insert each distinct member once.

        Args:
            cleaned: the cleaned DataFrame.

        Returns:
            int: the number of members inserted.
        """
        member_ids = sorted(cleaned["member_id"].unique().tolist())
        rows = [(member_id,) for member_id in member_ids]
        self.connection.executemany("INSERT INTO members (member_id) VALUES (?)", rows)
        return len(rows)

    def insert_items(self, cleaned):
        """Insert each distinct item name once; SQLite numbers them from 1.

        Args:
            cleaned: the cleaned DataFrame.

        Returns:
            int: the number of items inserted.
        """
        item_names = sorted(cleaned["item_name"].unique().tolist())
        rows = [(item_name,) for item_name in item_names]
        self.connection.executemany("INSERT INTO items (item_name) VALUES (?)", rows)
        return len(rows)

    def insert_baskets(self, cleaned):
        """Insert one row per basket, keeping the basket_id made by DataCleaner.

        Keeping the same id means the processed CSV and the database agree.

        Args:
            cleaned: the cleaned DataFrame.

        Returns:
            int: the number of baskets inserted.
        """
        baskets = cleaned.drop_duplicates(subset="basket_id")
        # isoformat() gives YYYY-MM-DD, which sorts and compares correctly as text.
        basket_dates = [day.isoformat() for day in baskets["basket_date"].dt.date]
        rows = list(zip(baskets["basket_id"].tolist(), baskets["member_id"].tolist(), basket_dates))
        self.connection.executemany(
            "INSERT INTO baskets (basket_id, member_id, basket_date) VALUES (?, ?, ?)", rows
        )
        return len(rows)

    def insert_basket_items(self, cleaned):
        """Insert one row per item in each basket, with its quantity.

        Item names are swapped for the item_id SQLite gave them in insert_items().

        Args:
            cleaned: the cleaned DataFrame.

        Returns:
            int: the number of basket items inserted.
        """
        item_ids = dict(self.connection.execute("SELECT item_name, item_id FROM items").fetchall())
        rows = list(
            zip(
                cleaned["basket_id"].tolist(),
                cleaned["item_name"].map(item_ids).tolist(),
                cleaned["quantity"].tolist(),
            )
        )
        self.connection.executemany(
            "INSERT INTO basket_items (basket_id, item_id, quantity) VALUES (?, ?, ?)", rows
        )
        return len(rows)

    def close(self):
        """Close the connection. Safe to call even if connect() was not run."""
        if self.connection is None:
            return
        self.connection.close()
        self.connection = None
        logger.info("Closed database %s", self.database_path)

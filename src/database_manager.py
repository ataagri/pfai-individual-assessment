"""Create the PostgreSQL tables and fill a dataset with the cleaned basket data."""

import logging

import psycopg

logger = logging.getLogger(__name__)

# The whole schema as one fixed script. IF NOT EXISTS makes it safe to run on every start.
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cognito_sub TEXT UNIQUE NOT NULL,
    email TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    onboarded_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS datasets (
    dataset_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users ON DELETE CASCADE,
    name TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('sample', 'upload')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS members (
    dataset_id BIGINT NOT NULL REFERENCES datasets ON DELETE CASCADE,
    member_id INTEGER NOT NULL,
    PRIMARY KEY (dataset_id, member_id)
);

CREATE TABLE IF NOT EXISTS items (
    item_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dataset_id BIGINT NOT NULL REFERENCES datasets ON DELETE CASCADE,
    item_name TEXT NOT NULL,
    UNIQUE (dataset_id, item_name)
);

CREATE TABLE IF NOT EXISTS baskets (
    basket_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dataset_id BIGINT NOT NULL,
    member_id INTEGER NOT NULL,
    basket_date DATE NOT NULL,
    FOREIGN KEY (dataset_id, member_id) REFERENCES members ON DELETE CASCADE,
    UNIQUE (dataset_id, member_id, basket_date)
);

CREATE TABLE IF NOT EXISTS basket_items (
    basket_item_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    basket_id BIGINT NOT NULL REFERENCES baskets ON DELETE CASCADE,
    -- CASCADE here too: deleting a dataset reaches basket_items through items as well as
    -- through baskets, and without it the items path is refused first.
    item_id BIGINT NOT NULL REFERENCES items ON DELETE CASCADE,
    quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
    UNIQUE (basket_id, item_id)
);

-- UNIQUE (dataset_id, member_id, basket_date) already indexes member searches and
-- UNIQUE (basket_id, item_id) basket lookups. These cover date ranges and item searches.
CREATE INDEX IF NOT EXISTS idx_baskets_dataset_date ON baskets (dataset_id, basket_date);
CREATE INDEX IF NOT EXISTS idx_basket_items_item ON basket_items (item_id);
"""


class DatabaseManager:
    """Own the database connection, create the tables and load cleaned data into a dataset."""

    def __init__(self, database_url):
        """Store the address; the database is not opened until connect() is called.

        Args:
            database_url: a PostgreSQL URL, from the DATABASE_URL environment variable
                (or TEST_DATABASE_URL in tests). It holds the password, so it is never logged.
        """
        self.database_url = database_url
        self.connection = None

    def connect(self):
        """Open the connection in autocommit mode.

        Autocommit makes each single statement permanent at once, and every
        "with connection.transaction():" block a real BEGIN ... COMMIT. Without it,
        the first SELECT opens a transaction that is never committed, and later changes
        would be lost when the program closes.

        Returns:
            psycopg.Connection: the open connection, also kept as self.connection.

        Raises:
            psycopg.OperationalError: if the database cannot be reached.
        """
        self.connection = psycopg.connect(self.database_url, autocommit=True)
        logger.info(
            "Connected to database %s on %s", self.connection.info.dbname, self.connection.info.host
        )
        return self.connection

    def create_tables(self):
        """Create the six tables and their indexes if they do not exist yet."""
        with self.connection.transaction():
            self.connection.execute(SCHEMA)
        logger.info("Database tables and indexes are ready")

    def insert_cleaned_data(self, cleaned, dataset_id):
        """Replace the contents of one dataset with the cleaned data.

        Everything runs in one transaction: if any insert fails, the dataset is rolled
        back and keeps the data it had before. Other datasets are never touched.

        Args:
            cleaned: the DataFrame returned by DataCleaner.clean(), with columns
                basket_id, member_id, basket_date, item_name, quantity.
            dataset_id: the dataset to fill; it must exist in the datasets table.

        Returns:
            dict: the number of rows inserted into each table.

        Raises:
            ValueError: if cleaned has no rows, so a mistake cannot empty a dataset.
            psycopg.IntegrityError: if the data breaks a key or constraint.
        """
        if cleaned.empty:
            logger.error("Refused to load an empty dataset into the database")
            raise ValueError("There is no cleaned data to insert.")

        try:
            with self.connection.transaction():
                self.clear_dataset(dataset_id)
                counts = {
                    "members": self.insert_members(cleaned, dataset_id),
                    "items": self.insert_items(cleaned, dataset_id),
                    "baskets": self.insert_baskets(cleaned, dataset_id),
                    "basket_items": self.insert_basket_items(cleaned, dataset_id),
                }
        except psycopg.IntegrityError as error:
            logger.error("Database load failed and was rolled back: %s", error)
            raise

        logger.info("Inserted into dataset %s: %s", dataset_id, counts)
        return counts

    def clear_dataset(self, dataset_id):
        """Delete one dataset's rows. ON DELETE CASCADE removes each basket's items too."""
        self.connection.execute("DELETE FROM baskets WHERE dataset_id = %s", (dataset_id,))
        self.connection.execute("DELETE FROM items WHERE dataset_id = %s", (dataset_id,))
        self.connection.execute("DELETE FROM members WHERE dataset_id = %s", (dataset_id,))

    def insert_members(self, cleaned, dataset_id):
        """Insert each distinct member once.

        Returns:
            int: the number of members inserted.
        """
        member_ids = sorted(cleaned["member_id"].unique().tolist())
        rows = [(dataset_id, member_id) for member_id in member_ids]
        self.connection.cursor().executemany(
            "INSERT INTO members (dataset_id, member_id) VALUES (%s, %s)", rows
        )
        return len(rows)

    def insert_items(self, cleaned, dataset_id):
        """Insert each distinct item name once; PostgreSQL gives each an item_id.

        Returns:
            int: the number of items inserted.
        """
        item_names = sorted(cleaned["item_name"].unique().tolist())
        rows = [(dataset_id, item_name) for item_name in item_names]
        self.connection.cursor().executemany(
            "INSERT INTO items (dataset_id, item_name) VALUES (%s, %s)", rows
        )
        return len(rows)

    def insert_baskets(self, cleaned, dataset_id):
        """Insert one row per basket; PostgreSQL gives each a basket_id.

        The ids in the cleaned data cannot be kept, because basket_id is unique across
        every user's datasets. Baskets are inserted in that order, so the new ids follow it.

        Returns:
            int: the number of baskets inserted.
        """
        baskets = cleaned.drop_duplicates(subset="basket_id")
        rows = list(
            zip(
                [dataset_id] * len(baskets),
                baskets["member_id"].tolist(),
                baskets["basket_date"].dt.date.tolist(),
            )
        )
        self.connection.cursor().executemany(
            "INSERT INTO baskets (dataset_id, member_id, basket_date) VALUES (%s, %s, %s)", rows
        )
        return len(rows)

    def insert_basket_items(self, cleaned, dataset_id):
        """Insert one row per item in each basket, with its quantity.

        Each row's member and date are swapped for the basket_id PostgreSQL gave that
        basket, and each item name for its item_id.

        Returns:
            int: the number of basket items inserted.
        """
        basket_rows = self.connection.execute(
            "SELECT member_id, basket_date, basket_id FROM baskets WHERE dataset_id = %s",
            (dataset_id,),
        ).fetchall()
        # Keyed by a (member, date) tuple, not by text joined from the two.
        basket_ids = {(member_id, day): basket_id for member_id, day, basket_id in basket_rows}
        item_ids = dict(
            self.connection.execute(
                "SELECT item_name, item_id FROM items WHERE dataset_id = %s", (dataset_id,)
            ).fetchall()
        )

        keys = zip(cleaned["member_id"].tolist(), cleaned["basket_date"].dt.date.tolist())
        rows = list(
            zip(
                [basket_ids[key] for key in keys],
                cleaned["item_name"].map(item_ids).tolist(),
                cleaned["quantity"].tolist(),
            )
        )
        self.connection.cursor().executemany(
            "INSERT INTO basket_items (basket_id, item_id, quantity) VALUES (%s, %s, %s)", rows
        )
        return len(rows)

    def close(self):
        """Close the connection. Safe to call even if connect() was not run."""
        if self.connection is None:
            return
        self.connection.close()
        self.connection = None
        logger.info("Closed the database connection")

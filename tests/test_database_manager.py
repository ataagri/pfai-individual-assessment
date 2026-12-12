"""Tests for DatabaseManager."""

import os
import sqlite3
import tempfile
import unittest

import pandas as pd

from src.database_manager import DatabaseManager


def make_cleaned(rows):
    """Build a cleaned DataFrame from (basket_id, member, ISO date, item, quantity) tuples."""
    data = pd.DataFrame(
        rows, columns=["basket_id", "member_id", "basket_date", "item_name", "quantity"]
    )
    return data.assign(basket_date=pd.to_datetime(data["basket_date"]))


SAMPLE_ROWS = [
    (1, 1000, "2015-03-15", "sausage", 1),
    (1, 1000, "2015-03-15", "whole milk", 2),
    (2, 1000, "2015-11-25", "whole milk", 1),
    (3, 1808, "2015-07-21", "tropical fruit", 1),
]


class DatabaseTestCase(unittest.TestCase):
    """Open an in-memory database with the tables created, and close it afterwards."""

    def setUp(self):
        self.database = DatabaseManager(":memory:")
        self.connection = self.database.connect()
        self.database.create_tables()

    def tearDown(self):
        self.database.close()

    def count(self, query):
        """Return the single number a COUNT query gives."""
        return self.connection.execute(query).fetchone()[0]


class TestConnect(unittest.TestCase):
    """connect() opens the file, creates its folder and turns on foreign keys."""

    def test_creates_folder_and_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "new", "test.db")
            database = DatabaseManager(path)
            database.connect()
            database.close()
            self.assertTrue(os.path.exists(path))

    def test_foreign_keys_are_on(self):
        database = DatabaseManager(":memory:")
        connection = database.connect()
        self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        database.close()

    def test_close_without_connect_is_safe(self):
        DatabaseManager(":memory:").close()


class TestCreateTables(DatabaseTestCase):
    """create_tables() builds the schema and is safe to run again."""

    def test_creates_four_tables(self):
        rows = self.connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        ).fetchall()
        self.assertEqual([row[0] for row in rows], ["basket_items", "baskets", "items", "members"])

    def test_creates_indexes(self):
        rows = self.connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' AND name LIKE 'idx%' ORDER BY name"
        ).fetchall()
        self.assertEqual([row[0] for row in rows], ["idx_basket_items_item", "idx_baskets_date"])

    def test_running_twice_keeps_data(self):
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS))
        self.database.create_tables()
        self.assertEqual(self.count("SELECT COUNT(*) FROM baskets"), 3)

    def test_basket_with_unknown_member_is_refused(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                "INSERT INTO baskets (basket_id, member_id, basket_date) VALUES (?, ?, ?)",
                (1, 9999, "2015-01-01"),
            )

    def test_second_basket_same_member_and_day_is_refused(self):
        self.connection.execute("INSERT INTO members (member_id) VALUES (?)", (1000,))
        insert = "INSERT INTO baskets (basket_id, member_id, basket_date) VALUES (?, ?, ?)"
        self.connection.execute(insert, (1, 1000, "2015-01-01"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(insert, (2, 1000, "2015-01-01"))


class TestInsertCleanedData(DatabaseTestCase):
    """insert_cleaned_data() fills every table and replaces old data safely."""

    def test_returns_row_counts(self):
        counts = self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS))
        self.assertEqual(counts, {"members": 2, "items": 3, "baskets": 3, "basket_items": 4})

    def test_tables_hold_the_counted_rows(self):
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS))
        self.assertEqual(self.count("SELECT COUNT(*) FROM members"), 2)
        self.assertEqual(self.count("SELECT COUNT(*) FROM items"), 3)
        self.assertEqual(self.count("SELECT COUNT(*) FROM baskets"), 3)
        self.assertEqual(self.count("SELECT COUNT(*) FROM basket_items"), 4)

    def test_dates_stored_as_iso_text(self):
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS))
        row = self.connection.execute(
            "SELECT basket_date FROM baskets WHERE basket_id = ?", (3,)
        ).fetchone()
        self.assertEqual(row[0], "2015-07-21")

    def test_basket_ids_kept_from_cleaned_data(self):
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS))
        row = self.connection.execute(
            "SELECT member_id FROM baskets WHERE basket_id = ?", (2,)
        ).fetchone()
        self.assertEqual(row[0], 1000)

    def test_items_linked_with_quantity(self):
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS))
        rows = self.connection.execute(
            """SELECT items.item_name, basket_items.quantity
               FROM basket_items
               JOIN items ON items.item_id = basket_items.item_id
               WHERE basket_items.basket_id = ?
               ORDER BY items.item_name""",
            (1,),
        ).fetchall()
        self.assertEqual(rows, [("sausage", 1), ("whole milk", 2)])

    def test_quantities_sum_to_purchases(self):
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS))
        self.assertEqual(self.count("SELECT SUM(quantity) FROM basket_items"), 5)

    def test_single_row(self):
        counts = self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS[:1]))
        self.assertEqual(counts, {"members": 1, "items": 1, "baskets": 1, "basket_items": 1})

    def test_loading_again_replaces_old_data(self):
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS))
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS[3:]))
        self.assertEqual(self.count("SELECT COUNT(*) FROM members"), 1)
        self.assertEqual(self.count("SELECT COUNT(*) FROM basket_items"), 1)

    def test_empty_data_refused_and_old_data_kept(self):
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS))
        with self.assertLogs("src.database_manager", level="ERROR"):
            with self.assertRaises(ValueError):
                self.database.insert_cleaned_data(make_cleaned([]))
        self.assertEqual(self.count("SELECT COUNT(*) FROM baskets"), 3)

    def test_failed_load_rolls_back(self):
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS))
        # The same item twice in one basket breaks UNIQUE(basket_id, item_id).
        bad_rows = [(1, 2000, "2015-01-01", "soda", 1), (1, 2000, "2015-01-01", "soda", 1)]
        with self.assertLogs("src.database_manager", level="ERROR"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.database.insert_cleaned_data(make_cleaned(bad_rows))
        self.assertEqual(self.count("SELECT COUNT(*) FROM baskets"), 3)
        self.assertEqual(self.count("SELECT COUNT(*) FROM members"), 2)


if __name__ == "__main__":
    unittest.main()

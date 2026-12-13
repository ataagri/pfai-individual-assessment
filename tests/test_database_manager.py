"""Tests for DatabaseManager."""

import unittest
from datetime import date

import pandas as pd
import psycopg

from src.database_manager import DatabaseManager
from tests.postgres_test_case import PostgresTestCase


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


class TestConnect(unittest.TestCase):
    """connect() and close() without the test database."""

    def test_unreachable_database_raises_operational_error(self):
        # Port 1 on this machine has no database, so the connection is refused at once.
        database = DatabaseManager("postgresql://nobody@127.0.0.1:1/none?connect_timeout=2")
        with self.assertRaises(psycopg.OperationalError):
            database.connect()

    def test_close_without_connect_is_safe(self):
        DatabaseManager("postgresql://unused").close()


class TestCreateTables(PostgresTestCase):
    """create_tables() builds the schema and is safe to run again."""

    def test_creates_six_tables(self):
        rows = self.connection.execute(
            """SELECT table_name FROM information_schema.tables
               WHERE table_schema = 'public' ORDER BY table_name"""
        ).fetchall()
        self.assertEqual(
            [row[0] for row in rows],
            ["basket_items", "baskets", "datasets", "items", "members", "users"],
        )

    def test_creates_indexes(self):
        rows = self.connection.execute(
            """SELECT indexname FROM pg_indexes
               WHERE schemaname = 'public' AND indexname LIKE 'idx%' ORDER BY indexname"""
        ).fetchall()
        self.assertEqual(
            [row[0] for row in rows], ["idx_basket_items_item", "idx_baskets_dataset_date"]
        )

    def test_autocommit_is_on(self):
        # Without it, changes made after the first SELECT would never be committed.
        self.assertTrue(self.connection.autocommit)

    def test_running_twice_keeps_data(self):
        dataset_id = self.make_dataset()
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS), dataset_id)
        self.database.create_tables()
        self.assertEqual(self.count("SELECT COUNT(*) FROM baskets"), 3)

    def test_basket_with_unknown_member_is_refused(self):
        dataset_id = self.make_dataset()
        with self.assertRaises(psycopg.IntegrityError):
            with self.connection.transaction():
                self.connection.execute(
                    "INSERT INTO baskets (dataset_id, member_id, basket_date) VALUES (%s, %s, %s)",
                    (dataset_id, 9999, date(2015, 1, 1)),
                )

    def test_second_basket_same_member_and_day_is_refused(self):
        dataset_id = self.make_dataset()
        self.connection.execute(
            "INSERT INTO members (dataset_id, member_id) VALUES (%s, %s)", (dataset_id, 1000)
        )
        insert = "INSERT INTO baskets (dataset_id, member_id, basket_date) VALUES (%s, %s, %s)"
        self.connection.execute(insert, (dataset_id, 1000, date(2015, 1, 1)))
        with self.assertRaises(psycopg.errors.UniqueViolation):
            with self.connection.transaction():
                self.connection.execute(insert, (dataset_id, 1000, date(2015, 1, 1)))

    def test_zero_quantity_is_refused(self):
        dataset_id = self.make_dataset()
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS), dataset_id)
        with self.assertRaises(psycopg.errors.CheckViolation):
            with self.connection.transaction():
                self.connection.execute("UPDATE basket_items SET quantity = 0")

    def test_unknown_dataset_source_is_refused(self):
        user_id = self.connection.execute(
            "INSERT INTO users (cognito_sub, email) VALUES (%s, %s) RETURNING user_id",
            ("sub-1", "a@warwick.ac.uk"),
        ).fetchone()[0]
        with self.assertRaises(psycopg.errors.CheckViolation):
            with self.connection.transaction():
                self.connection.execute(
                    "INSERT INTO datasets (user_id, name, source) VALUES (%s, %s, %s)",
                    (user_id, "x", "web"),
                )

    def test_deleting_a_user_deletes_their_data(self):
        dataset_id = self.make_dataset()
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS), dataset_id)
        self.connection.execute("DELETE FROM users")
        self.assertEqual(self.count("SELECT COUNT(*) FROM datasets"), 0)
        self.assertEqual(self.count("SELECT COUNT(*) FROM members"), 0)
        self.assertEqual(self.count("SELECT COUNT(*) FROM items"), 0)
        self.assertEqual(self.count("SELECT COUNT(*) FROM baskets"), 0)
        self.assertEqual(self.count("SELECT COUNT(*) FROM basket_items"), 0)


class TestInsertCleanedData(PostgresTestCase):
    """insert_cleaned_data() fills one dataset and replaces its old data safely."""

    def setUp(self):
        super().setUp()
        self.dataset_id = self.make_dataset()

    def load(self, rows, dataset_id=None):
        """Insert rows into this test's dataset, or the one given."""
        if dataset_id is None:
            dataset_id = self.dataset_id
        return self.database.insert_cleaned_data(make_cleaned(rows), dataset_id)

    def test_returns_row_counts(self):
        counts = self.load(SAMPLE_ROWS)
        self.assertEqual(counts, {"members": 2, "items": 3, "baskets": 3, "basket_items": 4})

    def test_tables_hold_the_counted_rows(self):
        self.load(SAMPLE_ROWS)
        self.assertEqual(self.count("SELECT COUNT(*) FROM members"), 2)
        self.assertEqual(self.count("SELECT COUNT(*) FROM items"), 3)
        self.assertEqual(self.count("SELECT COUNT(*) FROM baskets"), 3)
        self.assertEqual(self.count("SELECT COUNT(*) FROM basket_items"), 4)

    def test_dates_stored_as_dates(self):
        self.load(SAMPLE_ROWS)
        row = self.connection.execute(
            "SELECT basket_date FROM baskets WHERE member_id = %s", (1808,)
        ).fetchone()
        self.assertEqual(row[0], date(2015, 7, 21))

    def test_basket_ids_follow_the_cleaned_order(self):
        self.load(SAMPLE_ROWS)
        rows = self.connection.execute(
            "SELECT basket_id, member_id, basket_date FROM baskets ORDER BY basket_id"
        ).fetchall()
        self.assertEqual(
            rows,
            [
                (1, 1000, date(2015, 3, 15)),
                (2, 1000, date(2015, 11, 25)),
                (3, 1808, date(2015, 7, 21)),
            ],
        )

    def test_items_linked_with_quantity(self):
        self.load(SAMPLE_ROWS)
        rows = self.connection.execute(
            """SELECT items.item_name, basket_items.quantity
               FROM basket_items
               JOIN items ON items.item_id = basket_items.item_id
               WHERE basket_items.basket_id = %s
               ORDER BY items.item_name""",
            (1,),
        ).fetchall()
        self.assertEqual(rows, [("sausage", 1), ("whole milk", 2)])

    def test_quantities_sum_to_purchases(self):
        self.load(SAMPLE_ROWS)
        self.assertEqual(self.count("SELECT SUM(quantity) FROM basket_items"), 5)

    def test_single_row(self):
        counts = self.load(SAMPLE_ROWS[:1])
        self.assertEqual(counts, {"members": 1, "items": 1, "baskets": 1, "basket_items": 1})

    def test_loading_again_replaces_old_data(self):
        self.load(SAMPLE_ROWS)
        self.load(SAMPLE_ROWS[3:])
        self.assertEqual(self.count("SELECT COUNT(*) FROM members"), 1)
        self.assertEqual(self.count("SELECT COUNT(*) FROM basket_items"), 1)

    def test_loading_one_dataset_keeps_another(self):
        other_id = self.make_dataset("other-user")
        self.load(SAMPLE_ROWS, other_id)
        self.load(SAMPLE_ROWS)
        self.load(SAMPLE_ROWS[3:])
        query = "SELECT COUNT(*) FROM baskets WHERE dataset_id = %s"
        self.assertEqual(self.count(query, (other_id,)), 3)
        self.assertEqual(self.count(query, (self.dataset_id,)), 1)

    def test_same_member_and_item_in_two_datasets(self):
        # Member numbers and item names are unique only inside one dataset.
        self.load(SAMPLE_ROWS)
        self.load(SAMPLE_ROWS, self.make_dataset("other-user"))
        self.assertEqual(self.count("SELECT COUNT(*) FROM members"), 4)
        self.assertEqual(self.count("SELECT COUNT(*) FROM items"), 6)

    def test_empty_data_refused_and_old_data_kept(self):
        self.load(SAMPLE_ROWS)
        with self.assertLogs("src.database_manager", level="ERROR"):
            with self.assertRaises(ValueError):
                self.load([])
        self.assertEqual(self.count("SELECT COUNT(*) FROM baskets"), 3)

    def test_failed_load_rolls_back(self):
        self.load(SAMPLE_ROWS)
        # The same item twice in one basket breaks UNIQUE (basket_id, item_id).
        bad_rows = [(1, 2000, "2015-01-01", "soda", 1), (1, 2000, "2015-01-01", "soda", 1)]
        with self.assertLogs("src.database_manager", level="ERROR"):
            with self.assertRaises(psycopg.IntegrityError):
                self.load(bad_rows)
        self.assertEqual(self.count("SELECT COUNT(*) FROM baskets"), 3)
        self.assertEqual(self.count("SELECT COUNT(*) FROM members"), 2)

    def test_unknown_dataset_refused(self):
        with self.assertLogs("src.database_manager", level="ERROR"):
            with self.assertRaises(psycopg.IntegrityError):
                self.load(SAMPLE_ROWS, 999)


if __name__ == "__main__":
    unittest.main()

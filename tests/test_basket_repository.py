"""Tests for BasketRepository."""

import unittest
from datetime import date, datetime

import pandas as pd

from src.basket_repository import BasketRepository
from src.database_manager import DatabaseManager


def make_cleaned(rows):
    """Build a cleaned DataFrame from (basket_id, member, ISO date, item, quantity) tuples."""
    data = pd.DataFrame(
        rows, columns=["basket_id", "member_id", "basket_date", "item_name", "quantity"]
    )
    return data.assign(basket_date=pd.to_datetime(data["basket_date"]))


# Member 1000 has two baskets, member 1808 one. Whole milk is bought 3 times in 2 baskets.
SAMPLE_ROWS = [
    (1, 1000, "2015-03-15", "sausage", 1),
    (1, 1000, "2015-03-15", "whole milk", 2),
    (2, 1000, "2015-11-25", "whole milk", 1),
    (3, 1808, "2015-07-21", "tropical fruit", 1),
]


class RepositoryTestCase(unittest.TestCase):
    """Load SAMPLE_ROWS into an in-memory database and give each test a repository."""

    def setUp(self):
        self.database = DatabaseManager(":memory:")
        self.connection = self.database.connect()
        self.database.create_tables()
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS))
        self.repository = BasketRepository(self.connection)

    def tearDown(self):
        self.database.close()

    def count(self, query):
        """Return the single number a COUNT query gives."""
        return self.connection.execute(query).fetchone()[0]


class TestRetrieve(RepositoryTestCase):
    """get_records() and get_basket() return joined records."""

    def test_get_records_in_date_order(self):
        records = self.repository.get_records(10)
        self.assertEqual(len(records), 4)
        self.assertEqual(records[0], (1, 1000, "2015-03-15", "sausage", 1))
        self.assertEqual(records[-1], (2, 1000, "2015-11-25", "whole milk", 1))

    def test_get_records_respects_limit(self):
        self.assertEqual(len(self.repository.get_records(2)), 2)

    def test_get_records_zero_limit_refused(self):
        with self.assertRaises(ValueError):
            self.repository.get_records(0)

    def test_negative_limit_refused(self):
        # SQLite would read LIMIT -1 as "every row".
        with self.assertRaises(ValueError):
            self.repository.get_records(-1)

    def test_get_basket(self):
        records = self.repository.get_basket(1)
        self.assertEqual(
            records,
            [(1, 1000, "2015-03-15", "sausage", 1), (1, 1000, "2015-03-15", "whole milk", 2)],
        )

    def test_get_unknown_basket_is_empty(self):
        self.assertEqual(self.repository.get_basket(999), [])

    def test_get_basket_item_names(self):
        self.assertEqual(
            self.repository.get_basket_item_names(),
            [(1, "sausage"), (1, "whole milk"), (2, "whole milk"), (3, "tropical fruit")],
        )

    def test_get_basket_item_names_follows_changes(self):
        # The graph is rebuilt from this, so a deleted basket must disappear from it.
        self.repository.delete_basket(1)
        self.assertEqual(
            self.repository.get_basket_item_names(),
            [(2, "whole milk"), (3, "tropical fruit")],
        )


class TestSearch(RepositoryTestCase):
    """Search by member, item, date and date range."""

    def test_find_by_member(self):
        records = self.repository.find_by_member(1000)
        self.assertEqual(len(records), 3)
        self.assertEqual({record[1] for record in records}, {1000})

    def test_find_unknown_member_is_empty(self):
        self.assertEqual(self.repository.find_by_member(9999), [])

    def test_find_by_item(self):
        records = self.repository.find_by_item("whole milk")
        self.assertEqual([record[0] for record in records], [1, 2])

    def test_find_by_item_ignores_case(self):
        self.assertEqual(len(self.repository.find_by_item("Whole Milk")), 2)

    def test_find_unknown_item_is_empty(self):
        self.assertEqual(self.repository.find_by_item("caviar"), [])

    def test_find_by_date(self):
        records = self.repository.find_by_date(date(2015, 7, 21))
        self.assertEqual(records, [(3, 1808, "2015-07-21", "tropical fruit", 1)])

    def test_find_by_date_with_no_baskets(self):
        self.assertEqual(self.repository.find_by_date(date(2015, 1, 1)), [])

    def test_date_range_includes_both_ends(self):
        records = self.repository.find_by_date_range(date(2015, 3, 15), date(2015, 7, 21))
        self.assertEqual([record[0] for record in records], [1, 1, 3])

    def test_date_range_start_after_end_refused(self):
        with self.assertRaises(ValueError):
            self.repository.find_by_date_range(date(2015, 12, 1), date(2015, 1, 1))

    def test_text_date_refused(self):
        with self.assertRaises(TypeError):
            self.repository.find_by_date("2015-07-21")

    def test_datetime_refused(self):
        with self.assertRaises(TypeError):
            self.repository.find_by_date(datetime(2015, 7, 21, 0, 0))

    def test_search_input_cannot_inject_sql(self):
        # With string-built SQL this would match every row; as a ? value it is just a name.
        self.assertEqual(self.repository.find_by_item("x' OR '1'='1"), [])
        self.assertEqual(self.count("SELECT COUNT(*) FROM items"), 3)


class TestAddBasket(RepositoryTestCase):
    """add_basket() creates a basket and its items in one transaction."""

    def test_add_basket_returns_new_id(self):
        basket_id = self.repository.add_basket(1808, date(2015, 8, 1), {"sausage": 2})
        self.assertEqual(basket_id, 4)
        self.assertEqual(
            self.repository.get_basket(basket_id), [(4, 1808, "2015-08-01", "sausage", 2)]
        )

    def test_add_basket_for_new_member(self):
        self.repository.add_basket(2000, date(2015, 8, 1), {"whole milk": 1})
        self.assertEqual(self.count("SELECT COUNT(*) FROM members"), 3)

    def test_same_item_twice_adds_quantity(self):
        basket_id = self.repository.add_basket(
            1808, date(2015, 8, 1), {"whole milk": 1, "Whole Milk": 2}
        )
        self.assertEqual(self.repository.get_basket(basket_id)[0][4], 3)

    def test_unknown_item_saves_nothing(self):
        with self.assertRaises(ValueError):
            self.repository.add_basket(2000, date(2015, 8, 1), {"sausage": 1, "caviar": 1})
        self.assertEqual(self.count("SELECT COUNT(*) FROM baskets"), 3)
        self.assertEqual(self.count("SELECT COUNT(*) FROM members"), 2)

    def test_empty_basket_refused(self):
        with self.assertRaises(ValueError):
            self.repository.add_basket(1808, date(2015, 8, 1), {})

    def test_zero_quantity_refused(self):
        with self.assertRaises(ValueError):
            self.repository.add_basket(1808, date(2015, 8, 1), {"sausage": 0})

    def test_second_basket_same_day_refused(self):
        with self.assertLogs("src.basket_repository", level="WARNING"):
            with self.assertRaises(ValueError):
                self.repository.add_basket(1808, date(2015, 7, 21), {"sausage": 1})
        self.assertEqual(self.count("SELECT COUNT(*) FROM baskets"), 3)

    def test_add_is_logged(self):
        with self.assertLogs("src.basket_repository", level="INFO") as logs:
            self.repository.add_basket(1808, date(2015, 8, 1), {"sausage": 1})
        self.assertIn("Added basket 4", logs.output[0])


class TestAddItem(RepositoryTestCase):
    """add_item_to_basket() adds a new item or raises an existing quantity."""

    def test_add_new_item(self):
        self.assertTrue(self.repository.add_item_to_basket(3, "sausage", 1))
        self.assertEqual(len(self.repository.get_basket(3)), 2)

    def test_add_existing_item_raises_quantity(self):
        self.repository.add_item_to_basket(1, "whole milk", 3)
        self.assertEqual(self.repository.get_basket(1)[1][4], 5)

    def test_add_to_unknown_basket(self):
        self.assertFalse(self.repository.add_item_to_basket(999, "sausage", 1))

    def test_add_unknown_item_refused(self):
        with self.assertRaises(ValueError):
            self.repository.add_item_to_basket(3, "caviar", 1)


class TestUpdate(RepositoryTestCase):
    """update_basket_date() and update_item_quantity()."""

    def test_update_date(self):
        self.assertTrue(self.repository.update_basket_date(3, date(2015, 7, 22)))
        self.assertEqual(self.repository.get_basket(3)[0][2], "2015-07-22")

    def test_update_date_of_unknown_basket(self):
        self.assertFalse(self.repository.update_basket_date(999, date(2015, 7, 22)))

    def test_update_date_onto_existing_basket_refused(self):
        # Basket 2 is member 1000's; basket 1 already uses 2015-03-15.
        with self.assertLogs("src.basket_repository", level="WARNING"):
            with self.assertRaises(ValueError):
                self.repository.update_basket_date(2, date(2015, 3, 15))
        self.assertEqual(self.repository.get_basket(2)[0][2], "2015-11-25")

    def test_update_quantity(self):
        self.assertTrue(self.repository.update_item_quantity(1, "whole milk", 5))
        self.assertEqual(self.repository.get_basket(1)[1][4], 5)

    def test_update_quantity_of_item_not_in_basket(self):
        self.assertFalse(self.repository.update_item_quantity(3, "sausage", 2))

    def test_update_quantity_to_zero_refused(self):
        with self.assertRaises(ValueError):
            self.repository.update_item_quantity(1, "whole milk", 0)

    def test_update_quantity_of_unknown_item_refused(self):
        with self.assertRaises(ValueError):
            self.repository.update_item_quantity(1, "caviar", 2)


class TestDelete(RepositoryTestCase):
    """remove_item_from_basket() and delete_basket()."""

    def test_remove_item(self):
        self.assertTrue(self.repository.remove_item_from_basket(1, "sausage"))
        self.assertEqual(self.repository.get_basket(1), [(1, 1000, "2015-03-15", "whole milk", 2)])

    def test_remove_item_not_in_basket(self):
        self.assertFalse(self.repository.remove_item_from_basket(3, "sausage"))

    def test_remove_last_item_refused_and_kept(self):
        with self.assertRaises(ValueError):
            self.repository.remove_item_from_basket(3, "tropical fruit")
        self.assertEqual(len(self.repository.get_basket(3)), 1)

    def test_delete_basket_and_its_items(self):
        self.assertTrue(self.repository.delete_basket(1))
        self.assertEqual(self.repository.get_basket(1), [])
        self.assertEqual(self.count("SELECT COUNT(*) FROM basket_items"), 2)

    def test_delete_keeps_member(self):
        self.repository.delete_basket(3)
        self.assertEqual(self.count("SELECT COUNT(*) FROM members"), 2)

    def test_delete_unknown_basket(self):
        self.assertFalse(self.repository.delete_basket(999))


class TestSummaries(RepositoryTestCase):
    """get_totals(), top_items() and top_members()."""

    def test_totals(self):
        self.assertEqual(
            self.repository.get_totals(),
            {"members": 2, "items": 3, "baskets": 3, "basket_items": 4, "purchases": 5},
        )

    def test_totals_on_empty_database(self):
        database = DatabaseManager(":memory:")
        connection = database.connect()
        database.create_tables()
        totals = BasketRepository(connection).get_totals()
        database.close()
        self.assertEqual(
            totals, {"members": 0, "items": 0, "baskets": 0, "basket_items": 0, "purchases": 0}
        )

    def test_top_items_by_purchases_then_name(self):
        self.assertEqual(
            self.repository.top_items(3),
            [("whole milk", 3, 2), ("sausage", 1, 1), ("tropical fruit", 1, 1)],
        )

    def test_top_items_respects_limit(self):
        self.assertEqual(self.repository.top_items(1), [("whole milk", 3, 2)])

    def test_top_members(self):
        self.assertEqual(self.repository.top_members(5), [(1000, 2, 4), (1808, 1, 1)])

    def test_top_members_zero_limit_refused(self):
        with self.assertRaises(ValueError):
            self.repository.top_members(0)

    def test_totals_follow_changes(self):
        self.repository.add_basket(2000, date(2015, 8, 1), {"sausage": 2})
        self.repository.delete_basket(3)
        totals = self.repository.get_totals()
        self.assertEqual(totals["baskets"], 3)
        self.assertEqual(totals["purchases"], 6)


class TestAnalyticsQueries(RepositoryTestCase):
    """Queries added for BasketAnalytics: least items, member activity, sizes, days."""

    def test_bottom_items_least_first_then_name(self):
        self.assertEqual(
            self.repository.bottom_items(3),
            [("sausage", 1, 1), ("tropical fruit", 1, 1), ("whole milk", 3, 2)],
        )

    def test_bottom_items_keeps_item_with_no_purchases(self):
        self.repository.delete_basket(3)
        self.assertEqual(self.repository.bottom_items(1), [("tropical fruit", 0, 0)])

    def test_bottom_items_zero_limit_refused(self):
        with self.assertRaises(ValueError):
            self.repository.bottom_items(0)

    def test_item_basket_count_ignores_case(self):
        self.assertEqual(self.repository.get_item_basket_count("Whole Milk"), ("whole milk", 2))

    def test_item_basket_count_unknown_item(self):
        self.assertIsNone(self.repository.get_item_basket_count("caviar"))

    def test_item_basket_count_item_in_no_basket(self):
        self.repository.delete_basket(3)
        self.assertEqual(
            self.repository.get_item_basket_count("tropical fruit"), ("tropical fruit", 0)
        )

    def test_member_activity(self):
        self.assertEqual(self.repository.get_member_activity(), [(1000, 2, 4), (1808, 1, 1)])

    def test_member_activity_keeps_member_without_baskets(self):
        self.repository.delete_basket(3)
        self.assertEqual(self.repository.get_member_activity()[1], (1808, 0, 0))

    def test_basket_sizes_count_quantity(self):
        self.assertEqual(self.repository.get_basket_sizes(), [3, 1, 1])

    def test_daily_basket_counts(self):
        self.repository.add_basket(2000, date(2015, 3, 15), {"sausage": 1})
        self.assertEqual(
            self.repository.get_daily_basket_counts(),
            [("2015-03-15", 2), ("2015-07-21", 1), ("2015-11-25", 1)],
        )


if __name__ == "__main__":
    unittest.main()

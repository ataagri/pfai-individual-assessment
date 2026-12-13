"""Tests for BasketRepository."""

import unittest
from datetime import date, datetime

import pandas as pd

from src.basket_repository import BasketRepository
from tests.postgres_test_case import PostgresTestCase


def make_cleaned(rows):
    """Build a cleaned DataFrame from (basket_id, member, ISO date, item, quantity) tuples."""
    data = pd.DataFrame(
        rows, columns=["basket_id", "member_id", "basket_date", "item_name", "quantity"]
    )
    return data.assign(basket_date=pd.to_datetime(data["basket_date"]))


# Member 1000 has two baskets, member 1808 one. Whole milk is bought 3 times in 2 baskets.
# Loaded into a fresh table, the baskets get ids 1, 2 and 3.
SAMPLE_ROWS = [
    (1, 1000, "2015-03-15", "sausage", 1),
    (1, 1000, "2015-03-15", "whole milk", 2),
    (2, 1000, "2015-11-25", "whole milk", 1),
    (3, 1808, "2015-07-21", "tropical fruit", 1),
]


class RepositoryTestCase(PostgresTestCase):
    """Load SAMPLE_ROWS into a new dataset and give each test a repository on it."""

    def setUp(self):
        super().setUp()
        self.dataset_id = self.make_dataset()
        self.database.insert_cleaned_data(make_cleaned(SAMPLE_ROWS), self.dataset_id)
        self.repository = BasketRepository(self.connection, self.dataset_id)


class TestRetrieve(RepositoryTestCase):
    """get_records() and get_basket() return joined records."""

    def test_get_records_in_date_order(self):
        records = self.repository.get_records(10)
        self.assertEqual(len(records), 4)
        self.assertEqual(records[0], (1, 1000, date(2015, 3, 15), "sausage", 1))
        self.assertEqual(records[-1], (2, 1000, date(2015, 11, 25), "whole milk", 1))

    def test_get_records_respects_limit(self):
        self.assertEqual(len(self.repository.get_records(2)), 2)

    def test_get_records_zero_limit_refused(self):
        with self.assertRaises(ValueError):
            self.repository.get_records(0)

    def test_negative_limit_refused(self):
        # A clear ValueError, not PostgreSQL's own error about LIMIT.
        with self.assertRaises(ValueError):
            self.repository.get_records(-1)

    def test_get_basket(self):
        records = self.repository.get_basket(1)
        self.assertEqual(
            records,
            [
                (1, 1000, date(2015, 3, 15), "sausage", 1),
                (1, 1000, date(2015, 3, 15), "whole milk", 2),
            ],
        )

    def test_get_unknown_basket_is_empty(self):
        self.assertEqual(self.repository.get_basket(999), [])

    def test_get_basket_item_names(self):
        self.assertEqual(
            self.repository.get_basket_item_names(),
            [(1, "sausage"), (1, "whole milk"), (2, "whole milk"), (3, "tropical fruit")],
        )

    def test_get_item_names_a_to_z(self):
        self.assertEqual(
            self.repository.get_item_names(), ["sausage", "tropical fruit", "whole milk"]
        )

    def test_get_item_names_keeps_item_in_no_basket(self):
        self.repository.delete_basket(3)
        self.assertIn("tropical fruit", self.repository.get_item_names())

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
        self.assertEqual(records, [(3, 1808, date(2015, 7, 21), "tropical fruit", 1)])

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
        # With string-built SQL this would match every row; as a %s value it is just a name.
        self.assertEqual(self.repository.find_by_item("x' OR '1'='1"), [])
        self.assertEqual(self.repository.find_by_item("x'; DROP TABLE items; --"), [])
        self.assertEqual(self.count("SELECT COUNT(*) FROM items"), 3)


class TestAddBasket(RepositoryTestCase):
    """add_basket() creates a basket and its items in one transaction."""

    def test_add_basket_returns_new_id(self):
        basket_id = self.repository.add_basket(1808, date(2015, 8, 1), {"sausage": 2})
        self.assertEqual(basket_id, 4)
        self.assertEqual(
            self.repository.get_basket(basket_id), [(4, 1808, date(2015, 8, 1), "sausage", 2)]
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
        self.assertEqual(self.repository.get_basket(3)[0][2], date(2015, 7, 22))

    def test_update_date_of_unknown_basket(self):
        self.assertFalse(self.repository.update_basket_date(999, date(2015, 7, 22)))

    def test_update_date_onto_existing_basket_refused(self):
        # Basket 2 is member 1000's; basket 1 already uses 2015-03-15.
        with self.assertLogs("src.basket_repository", level="WARNING"):
            with self.assertRaises(ValueError):
                self.repository.update_basket_date(2, date(2015, 3, 15))
        self.assertEqual(self.repository.get_basket(2)[0][2], date(2015, 11, 25))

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
        self.assertEqual(
            self.repository.get_basket(1), [(1, 1000, date(2015, 3, 15), "whole milk", 2)]
        )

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

    def test_totals_on_empty_dataset(self):
        totals = BasketRepository(self.connection, self.make_dataset("new-user")).get_totals()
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

    def test_member_last_baskets(self):
        self.assertEqual(
            self.repository.get_member_last_baskets(),
            [(1000, date(2015, 11, 25), 2, 4), (1808, date(2015, 7, 21), 1, 1)],
        )

    def test_member_last_baskets_keeps_member_without_baskets(self):
        self.repository.delete_basket(3)
        self.assertEqual(self.repository.get_member_last_baskets()[1], (1808, None, 0, 0))

    def test_member_last_baskets_after_basket_moved(self):
        self.repository.update_basket_date(1, date(2015, 12, 1))
        self.assertEqual(self.repository.get_member_last_baskets()[0][1], date(2015, 12, 1))

    def test_item_purchase_days_ordered_by_item_member_date(self):
        self.repository.add_basket(1808, date(2015, 1, 2), {"whole milk": 1})
        self.assertEqual(
            self.repository.get_item_purchase_days(),
            [("sausage", 1000, date(2015, 3, 15)),
             ("tropical fruit", 1808, date(2015, 7, 21)),
             ("whole milk", 1000, date(2015, 3, 15)),
             ("whole milk", 1000, date(2015, 11, 25)),
             ("whole milk", 1808, date(2015, 1, 2))],
        )

    def test_item_purchase_days_one_row_per_basket_whatever_the_quantity(self):
        # Whole milk has quantity 2 in basket 1: still one day.
        milk_days = [row for row in self.repository.get_item_purchase_days()
                     if row[0] == "whole milk"]
        self.assertEqual(len(milk_days), 2)

    def test_basket_sizes_count_quantity(self):
        self.assertEqual(self.repository.get_basket_sizes(), [3, 1, 1])

    def test_daily_basket_counts(self):
        self.repository.add_basket(2000, date(2015, 3, 15), {"sausage": 1})
        self.assertEqual(
            self.repository.get_daily_basket_counts(),
            [(date(2015, 3, 15), 2), (date(2015, 7, 21), 1), (date(2015, 11, 25), 1)],
        )


# SAMPLE_ROWS as find_records returns them, oldest basket first. Basket sizes: basket 1
# holds 3 (sausage 1, whole milk 2), baskets 2 and 3 hold 1. Item purchases: whole milk
# 3, sausage 1, tropical fruit 1.
SAUSAGE = (1, 1000, date(2015, 3, 15), "sausage", 1)
MILK_MARCH = (1, 1000, date(2015, 3, 15), "whole milk", 2)
FRUIT = (3, 1808, date(2015, 7, 21), "tropical fruit", 1)
MILK_NOVEMBER = (2, 1000, date(2015, 11, 25), "whole milk", 1)


class TestCombinedFilter(RepositoryTestCase):
    """M42: any mix of filters in one fixed query; None switches a filter off."""

    def test_no_filters_returns_everything(self):
        self.assertEqual(
            self.repository.find_records(), [SAUSAGE, MILK_MARCH, FRUIT, MILK_NOVEMBER]
        )

    def test_member(self):
        self.assertEqual(
            self.repository.find_records(member_id=1000), [SAUSAGE, MILK_MARCH, MILK_NOVEMBER]
        )

    def test_item_ignores_case(self):
        self.assertEqual(
            self.repository.find_records(item_name="Whole Milk"), [MILK_MARCH, MILK_NOVEMBER]
        )

    def test_start_date_only(self):
        self.assertEqual(
            self.repository.find_records(start_date=date(2015, 7, 21)), [FRUIT, MILK_NOVEMBER]
        )

    def test_end_date_only(self):
        self.assertEqual(
            self.repository.find_records(end_date=date(2015, 7, 21)),
            [SAUSAGE, MILK_MARCH, FRUIT],
        )

    def test_date_range_includes_both_ends(self):
        day = date(2015, 7, 21)
        self.assertEqual(self.repository.find_records(start_date=day, end_date=day), [FRUIT])

    def test_month(self):
        self.assertEqual(self.repository.find_records(month=11), [MILK_NOVEMBER])

    def test_year(self):
        self.assertEqual(self.repository.find_records(year=2014), [])
        self.assertEqual(len(self.repository.find_records(year=2015)), 4)

    def test_basket_size_counts_the_whole_basket(self):
        # Sausage was bought once, but in a basket of 3 items.
        self.assertEqual(
            self.repository.find_records(min_basket_size=2), [SAUSAGE, MILK_MARCH]
        )
        self.assertEqual(
            self.repository.find_records(max_basket_size=1), [FRUIT, MILK_NOVEMBER]
        )

    def test_item_purchases_count_the_whole_dataset(self):
        self.assertEqual(
            self.repository.find_records(min_item_purchases=3), [MILK_MARCH, MILK_NOVEMBER]
        )
        self.assertEqual(self.repository.find_records(max_item_purchases=1), [SAUSAGE, FRUIT])

    def test_limits_include_both_ends(self):
        records = self.repository.find_records(min_basket_size=3, max_basket_size=3)
        self.assertEqual(records, [SAUSAGE, MILK_MARCH])

    def test_filters_combine(self):
        self.assertEqual(
            self.repository.find_records(member_id=1000, item_name="whole milk", month=3),
            [MILK_MARCH],
        )
        self.assertEqual(
            self.repository.find_records(member_id=1000, max_basket_size=1, year=2015),
            [MILK_NOVEMBER],
        )

    def test_filters_that_exclude_each_other(self):
        self.assertEqual(self.repository.find_records(member_id=1808, item_name="sausage"), [])

    def test_unknown_item_finds_nothing(self):
        self.assertEqual(self.repository.find_records(item_name="caviar"), [])

    def test_input_cannot_inject_sql(self):
        self.assertEqual(self.repository.find_records(item_name="x' OR '1'='1"), [])

    def test_start_after_end_refused(self):
        with self.assertRaises(ValueError):
            self.repository.find_records(start_date=date(2015, 12, 1), end_date=date(2015, 1, 1))

    def test_month_out_of_range_refused(self):
        for month in (0, 13):
            with self.assertRaises(ValueError):
                self.repository.find_records(month=month)

    def test_minimum_above_maximum_refused(self):
        with self.assertRaises(ValueError):
            self.repository.find_records(min_basket_size=3, max_basket_size=2)
        with self.assertRaises(ValueError):
            self.repository.find_records(min_item_purchases=3, max_item_purchases=2)

    def test_text_date_refused(self):
        with self.assertRaises(TypeError):
            self.repository.find_records(start_date="2015-03-15")

    def test_is_logged(self):
        with self.assertLogs("src.basket_repository", level="INFO") as logs:
            self.repository.find_records(member_id=1808)
        self.assertIn("1 records", logs.output[0])

    def test_item_baskets_by_year(self):
        self.repository.add_basket(1808, date(2014, 5, 1), {"whole milk": 4})
        self.assertEqual(
            self.repository.get_item_baskets_by_year(),
            [("sausage", 2015, 1), ("tropical fruit", 2015, 1),
             ("whole milk", 2014, 1), ("whole milk", 2015, 2)],
        )


# A second user's dataset. Member 1000 and whole milk exist in both datasets; flour and
# member 3000 only here. Loaded after SAMPLE_ROWS, its baskets get ids 4 and 5.
OTHER_ROWS = [
    (1, 1000, "2015-03-15", "whole milk", 5),
    (1, 1000, "2015-03-15", "flour", 1),
    (2, 3000, "2014-01-01", "flour", 2),
]


class TestDatasetIsolation(RepositoryTestCase):
    """M37: every query sees and changes only its own dataset.

    Each test runs a method on the sample dataset (self.repository) and checks that
    nothing of the other dataset is returned or changed.
    """

    def setUp(self):
        super().setUp()
        self.other_id = self.make_dataset("other-user")
        self.database.insert_cleaned_data(make_cleaned(OTHER_ROWS), self.other_id)
        self.other = BasketRepository(self.connection, self.other_id)
        self.other_totals = self.other.get_totals()

    def tearDown(self):
        # Whatever the test did through self.repository, the other dataset is unchanged.
        self.assertEqual(self.other.get_totals(), self.other_totals)
        milk = (4, 1000, date(2015, 3, 15), "whole milk", 5)
        self.assertEqual(self.other.get_basket(4)[1], milk)

    def test_other_baskets_have_ids_4_and_5(self):
        self.assertEqual([record[0] for record in self.other.get_records(10)], [5, 4, 4])

    def test_get_records(self):
        self.assertEqual({record[0] for record in self.repository.get_records(100)}, {1, 2, 3})

    def test_get_basket(self):
        self.assertEqual(self.repository.get_basket(4), [])

    def test_get_basket_item_names(self):
        basket_ids = {row[0] for row in self.repository.get_basket_item_names()}
        self.assertEqual(basket_ids, {1, 2, 3})

    def test_get_item_names(self):
        self.assertNotIn("flour", self.repository.get_item_names())
        self.assertNotIn("sausage", self.other.get_item_names())

    def test_find_by_member_in_both_datasets(self):
        self.assertEqual([record[0] for record in self.repository.find_by_member(1000)], [1, 1, 2])

    def test_find_by_member_of_other_dataset(self):
        self.assertEqual(self.repository.find_by_member(3000), [])

    def test_find_by_item_in_both_datasets(self):
        self.assertEqual([record[0] for record in self.repository.find_by_item("whole milk")], [1, 2])

    def test_find_by_item_of_other_dataset(self):
        self.assertIsNone(self.repository.get_item_id("flour"))
        self.assertEqual(self.repository.find_by_item("flour"), [])

    def test_find_by_date(self):
        self.assertEqual(len(self.repository.find_by_date(date(2015, 3, 15))), 2)
        self.assertEqual(self.repository.find_by_date(date(2014, 1, 1)), [])

    def test_find_by_date_range(self):
        records = self.repository.find_by_date_range(date(2014, 1, 1), date(2015, 12, 31))
        self.assertEqual({record[0] for record in records}, {1, 2, 3})

    def test_add_basket_same_member_and_day_as_other_dataset(self):
        basket_id = self.repository.add_basket(3000, date(2014, 1, 1), {"sausage": 1})
        self.assertEqual(basket_id, 6)

    def test_add_basket_with_other_datasets_item_refused(self):
        with self.assertRaises(ValueError):
            self.repository.add_basket(1808, date(2015, 8, 1), {"flour": 1})

    def test_add_item_to_other_basket(self):
        self.assertFalse(self.repository.add_item_to_basket(4, "whole milk", 1))

    def test_update_date_of_other_basket(self):
        self.assertFalse(self.repository.update_basket_date(4, date(2015, 3, 16)))
        self.assertEqual(self.other.get_basket(4)[0][2], date(2015, 3, 15))

    def test_update_quantity_in_other_basket(self):
        self.assertFalse(self.repository.update_item_quantity(4, "whole milk", 9))

    def test_remove_item_from_other_basket(self):
        self.assertFalse(self.repository.remove_item_from_basket(4, "whole milk"))

    def test_delete_other_basket(self):
        self.assertFalse(self.repository.delete_basket(4))

    def test_totals(self):
        self.assertEqual(
            self.repository.get_totals(),
            {"members": 2, "items": 3, "baskets": 3, "basket_items": 4, "purchases": 5},
        )

    def test_top_and_bottom_items(self):
        self.assertEqual(self.repository.top_items(1), [("whole milk", 3, 2)])
        names = [row[0] for row in self.repository.bottom_items(10)]
        self.assertEqual(names, ["sausage", "tropical fruit", "whole milk"])

    def test_item_basket_count(self):
        self.assertEqual(self.repository.get_item_basket_count("whole milk"), ("whole milk", 2))
        self.assertIsNone(self.repository.get_item_basket_count("flour"))

    def test_member_activity(self):
        self.assertEqual(self.repository.get_member_activity(), [(1000, 2, 4), (1808, 1, 1)])

    def test_basket_sizes(self):
        self.assertEqual(self.repository.get_basket_sizes(), [3, 1, 1])

    def test_daily_basket_counts(self):
        days = [row[0] for row in self.repository.get_daily_basket_counts()]
        self.assertEqual(days, [date(2015, 3, 15), date(2015, 7, 21), date(2015, 11, 25)])

    def test_top_members(self):
        self.assertEqual(self.repository.top_members(5), [(1000, 2, 4), (1808, 1, 1)])

    def test_find_records_with_no_filters(self):
        basket_ids = {record[0] for record in self.repository.find_records()}
        self.assertEqual(basket_ids, {1, 2, 3})

    def test_find_records_of_other_dataset(self):
        self.assertEqual(self.repository.find_records(member_id=3000), [])
        self.assertEqual(self.repository.find_records(item_name="flour"), [])
        self.assertEqual(self.repository.find_records(year=2014), [])

    def test_find_records_counts_purchases_in_own_dataset(self):
        # Whole milk has 3 purchases here and 5 in the other dataset.
        self.assertEqual(self.repository.find_records(min_item_purchases=4), [])
        self.assertEqual(self.repository.find_records(min_basket_size=4), [])

    def test_item_baskets_by_year(self):
        self.assertEqual(
            self.repository.get_item_baskets_by_year(),
            [("sausage", 2015, 1), ("tropical fruit", 2015, 1), ("whole milk", 2015, 2)],
        )

    def test_member_last_baskets(self):
        # Member 1000 also shops in the other dataset; member 3000 only there.
        self.assertEqual(
            self.repository.get_member_last_baskets(),
            [(1000, date(2015, 11, 25), 2, 4), (1808, date(2015, 7, 21), 1, 1)],
        )

    def test_item_purchase_days(self):
        rows = self.repository.get_item_purchase_days()
        self.assertEqual(len(rows), 4)
        self.assertNotIn("flour", {row[0] for row in rows})
        self.assertNotIn(3000, {row[1] for row in rows})


if __name__ == "__main__":
    unittest.main()

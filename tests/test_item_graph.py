"""Tests for ItemGraph."""

import unittest

from src.item_graph import ItemGraph

# Basket 1: milk, bread, butter. Basket 2: milk, bread. Basket 3: milk, eggs.
# Basket 4: soda alone. So milk-bread = 2, milk-butter = 1, bread-butter = 1, milk-eggs = 1.
SAMPLE_ROWS = [
    (1, "whole milk"),
    (1, "bread"),
    (1, "butter"),
    (2, "whole milk"),
    (2, "bread"),
    (3, "whole milk"),
    (3, "eggs"),
    (4, "soda"),
]


class GraphTestCase(unittest.TestCase):
    """Give each test a graph built from SAMPLE_ROWS."""

    def setUp(self):
        self.graph = ItemGraph()
        self.graph.build(SAMPLE_ROWS)


class TestBuild(GraphTestCase):
    """build() and add_basket() create the right nodes, edges and weights."""

    def test_counts(self):
        self.assertEqual(self.graph.item_count(), 5)
        self.assertEqual(self.graph.edge_count(), 4)

    def test_weight_counts_shared_baskets(self):
        self.assertEqual(self.graph.weight("whole milk", "bread"), 2)
        self.assertEqual(self.graph.weight("whole milk", "eggs"), 1)

    def test_edges_stored_both_ways(self):
        self.assertEqual(self.graph.weight("bread", "whole milk"), 2)

    def test_never_together_is_zero(self):
        self.assertEqual(self.graph.weight("eggs", "butter"), 0)

    def test_single_item_basket_is_a_node_without_edges(self):
        self.assertTrue(self.graph.has_item("soda"))
        self.assertEqual(self.graph.adjacency["soda"], {})

    def test_row_order_does_not_matter(self):
        reversed_graph = ItemGraph()
        reversed_graph.build(list(reversed(SAMPLE_ROWS)))
        self.assertEqual(reversed_graph.weight("whole milk", "bread"), 2)
        self.assertEqual(reversed_graph.edge_count(), 4)

    def test_build_replaces_old_graph(self):
        self.graph.build([(1, "tea"), (1, "sugar")])
        self.assertEqual(self.graph.item_count(), 2)
        self.assertFalse(self.graph.has_item("whole milk"))

    def test_empty_rows_give_empty_graph(self):
        graph = ItemGraph()
        graph.build([])
        self.assertEqual(graph.item_count(), 0)
        self.assertEqual(graph.edge_count(), 0)

    def test_repeated_item_in_basket_has_no_self_edge(self):
        graph = ItemGraph()
        graph.add_basket(["tea", "tea", "sugar"])
        self.assertEqual(graph.weight("tea", "sugar"), 1)
        self.assertNotIn("tea", graph.adjacency["tea"])

    def test_build_is_logged(self):
        with self.assertLogs("src.item_graph", level="INFO") as logs:
            ItemGraph().build(SAMPLE_ROWS)
        self.assertIn("5 items, 4 edges from 4 baskets", logs.output[0])


class TestTopRelated(GraphTestCase):
    """top_related() ranks an item's neighbours by shared baskets."""

    def test_highest_weight_first(self):
        related = self.graph.top_related("whole milk", 3)
        self.assertEqual(related[0], ("bread", 2))
        self.assertEqual(len(related), 3)

    def test_k_limits_result(self):
        self.assertEqual(self.graph.top_related("whole milk", 1), [("bread", 2)])

    def test_k_larger_than_neighbours(self):
        self.assertEqual(len(self.graph.top_related("eggs", 10)), 1)

    def test_ties_keep_first_linked_order(self):
        # butter (basket 1) was linked to milk before eggs (basket 3).
        self.assertEqual(
            self.graph.top_related("whole milk", 3),
            [("bread", 2), ("butter", 1), ("eggs", 1)],
        )

    def test_item_bought_alone_has_no_related(self):
        self.assertEqual(self.graph.top_related("soda", 5), [])

    def test_unknown_item_refused(self):
        with self.assertRaises(ValueError):
            self.graph.top_related("caviar", 5)

    def test_names_are_exact(self):
        # The graph uses stored lower-case names; it does no text cleaning itself.
        with self.assertRaises(ValueError):
            self.graph.top_related("Whole Milk", 5)

    def test_zero_k_refused(self):
        with self.assertRaises(ValueError):
            self.graph.top_related("whole milk", 0)

    def test_unknown_item_in_weight_refused(self):
        with self.assertRaises(ValueError):
            self.graph.weight("whole milk", "caviar")


class TestTopPairs(GraphTestCase):
    """edge_list() and top_pairs() rank whole edges by shared baskets."""

    def test_edge_list_has_each_edge_once(self):
        self.assertEqual(
            sorted(self.graph.edge_list()),
            [
                ("bread", "butter", 1),
                ("bread", "whole milk", 2),
                ("butter", "whole milk", 1),
                ("eggs", "whole milk", 1),
            ],
        )

    def test_highest_pair_first(self):
        self.assertEqual(self.graph.top_pairs(1), [("bread", "whole milk", 2)])

    def test_ties_keep_edge_list_order(self):
        self.assertEqual(
            self.graph.top_pairs(2), [("bread", "whole milk", 2), ("bread", "butter", 1)]
        )

    def test_k_larger_than_edges(self):
        self.assertEqual(len(self.graph.top_pairs(10)), 4)

    def test_empty_graph_has_no_pairs(self):
        self.assertEqual(ItemGraph().top_pairs(5), [])

    def test_zero_k_refused(self):
        with self.assertRaises(ValueError):
            self.graph.top_pairs(0)


# a-b, b-c, c-d in separate baskets: a chain, so d is three steps from a.
CHAIN_ROWS = [(1, "a"), (1, "b"), (2, "b"), (2, "c"), (3, "c"), (3, "d")]


class TestBreadthFirstSearch(GraphTestCase):
    """breadth_first_search() finds items within N steps, nearest first."""

    def test_two_steps_through_whole_milk(self):
        self.assertEqual(
            self.graph.breadth_first_search("eggs", 2),
            [("whole milk", 1, "eggs"), ("bread", 2, "whole milk"), ("butter", 2, "whole milk")],
        )

    def test_one_step_is_the_neighbours(self):
        self.assertEqual(self.graph.breadth_first_search("eggs", 1), [("whole milk", 1, "eggs")])

    def test_chain_depth_limit(self):
        graph = ItemGraph()
        graph.build(CHAIN_ROWS)
        self.assertEqual(
            graph.breadth_first_search("a", 3), [("b", 1, "a"), ("c", 2, "b"), ("d", 3, "c")]
        )
        self.assertEqual(len(graph.breadth_first_search("a", 2)), 2)

    def test_shortest_number_of_steps(self):
        # c is linked to a directly and through b; BFS must give it 1 step, not 2.
        graph = ItemGraph()
        graph.build([(1, "a"), (1, "b"), (2, "b"), (2, "c"), (3, "a"), (3, "c")])
        self.assertIn(("c", 1, "a"), graph.breadth_first_search("a", 2))

    def test_each_item_found_once_and_start_not_listed(self):
        found = self.graph.breadth_first_search("whole milk", 10)
        names = [item_name for item_name, steps, reached_from in found]
        self.assertEqual(sorted(names), ["bread", "butter", "eggs"])

    def test_min_shared_skips_weak_edges(self):
        self.assertEqual(self.graph.breadth_first_search("eggs", 2, min_shared=2), [])
        self.assertEqual(
            self.graph.breadth_first_search("bread", 3, min_shared=2),
            [("whole milk", 1, "bread")],
        )

    def test_item_bought_alone_reaches_nothing(self):
        self.assertEqual(self.graph.breadth_first_search("soda", 3), [])

    def test_unknown_item_refused(self):
        with self.assertRaises(ValueError):
            self.graph.breadth_first_search("caviar", 2)

    def test_zero_steps_refused(self):
        with self.assertRaises(ValueError):
            self.graph.breadth_first_search("whole milk", 0)

    def test_zero_min_shared_refused(self):
        with self.assertRaises(ValueError):
            self.graph.breadth_first_search("whole milk", 2, min_shared=0)


class TestMostConnected(GraphTestCase):
    """most_connected() ranks items by degree or weighted degree."""

    def test_by_degree(self):
        # Degrees: whole milk 3, bread 2, butter 2, eggs 1, soda 0.
        self.assertEqual(
            self.graph.most_connected(3),
            [("whole milk", 3, 4), ("bread", 2, 3), ("butter", 2, 2)],
        )

    def test_by_weighted_degree(self):
        # Weighted: whole milk 2+1+1 = 4, bread 2+1 = 3, butter 1+1 = 2, eggs 1.
        self.assertEqual(
            [row[0] for row in self.graph.most_connected(4, weighted=True)],
            ["whole milk", "bread", "butter", "eggs"],
        )

    def test_weighted_can_change_the_order(self):
        # tea and sugar share 3 baskets: few links, but strong ones.
        graph = ItemGraph()
        graph.build([(1, "tea"), (1, "sugar"), (2, "tea"), (2, "sugar"),
                     (3, "tea"), (3, "sugar"), (4, "milk"), (4, "bread"),
                     (5, "milk"), (5, "eggs")])
        self.assertEqual(graph.most_connected(1), [("milk", 2, 2)])
        self.assertEqual(graph.most_connected(1, weighted=True), [("sugar", 1, 3)])

    def test_item_bought_alone_has_degree_zero(self):
        self.assertEqual(self.graph.most_connected(5)[-1], ("soda", 0, 0))

    def test_k_larger_than_items(self):
        self.assertEqual(len(self.graph.most_connected(10)), 5)

    def test_empty_graph(self):
        self.assertEqual(ItemGraph().most_connected(3), [])

    def test_zero_k_refused(self):
        with self.assertRaises(ValueError):
            self.graph.most_connected(0)


# Worked out by hand from SAMPLE_ROWS: 4 baskets; whole milk in 3, bread in 2, butter,
# eggs and soda in 1. lift = shared * baskets / (baskets with first * baskets with second):
# milk-bread 2*4/(3*2) = 4/3, bread-butter 1*4/(2*1) = 2, milk-butter and milk-eggs 4/3.


class TestBasketCounts(GraphTestCase):
    """M41: the graph counts baskets and the baskets each item is in."""

    def test_counts(self):
        self.assertEqual(self.graph.basket_count, 4)
        self.assertEqual(
            self.graph.item_baskets,
            {"whole milk": 3, "bread": 2, "butter": 1, "eggs": 1, "soda": 1},
        )

    def test_repeated_item_counts_one_basket(self):
        self.graph.build([(1, "tea"), (1, "tea"), (2, "tea")])
        self.assertEqual(self.graph.item_baskets, {"tea": 2})

    def test_build_replaces_old_counts(self):
        self.graph.build([(1, "tea")])
        self.assertEqual(self.graph.basket_count, 1)
        self.assertEqual(self.graph.item_baskets, {"tea": 1})

    def test_empty_basket_is_not_counted(self):
        self.graph.add_basket([])
        self.assertEqual(self.graph.basket_count, 4)


class TestAssociationMeasures(GraphTestCase):
    """M41: support, confidence and lift of a pair."""

    def test_support(self):
        self.assertEqual(self.graph.support("whole milk", "bread"), 0.5)

    def test_confidence_depends_on_direction(self):
        # Every bread basket has milk, but only 2 of the 3 milk baskets have bread.
        self.assertEqual(self.graph.confidence("bread", "whole milk"), 1.0)
        self.assertAlmostEqual(self.graph.confidence("whole milk", "bread"), 2 / 3)

    def test_lift_is_the_same_both_ways(self):
        self.assertAlmostEqual(self.graph.lift("whole milk", "bread"), 4 / 3)
        self.assertAlmostEqual(self.graph.lift("bread", "whole milk"), 4 / 3)

    def test_rarer_pair_has_higher_lift(self):
        self.assertAlmostEqual(self.graph.lift("bread", "butter"), 2.0)

    def test_never_together_is_zero(self):
        self.assertEqual(self.graph.lift("eggs", "butter"), 0)
        self.assertEqual(self.graph.support("eggs", "butter"), 0)

    def test_unknown_item_refused(self):
        with self.assertRaises(ValueError):
            self.graph.lift("whole milk", "caviar")


class TestTopRelatedByLift(GraphTestCase):
    """M41: "also bought" ranked by lift instead of shared baskets."""

    def test_highest_lift_first(self):
        # By shared baskets whole milk comes first; by lift butter does.
        self.assertEqual(self.graph.top_related("bread", 1), [("whole milk", 2)])
        related = self.graph.top_related_by_lift("bread", 2, 1)
        self.assertEqual([row[:2] for row in related], [("butter", 1), ("whole milk", 2)])
        self.assertAlmostEqual(related[0][2], 2.0)
        self.assertAlmostEqual(related[1][2], 4 / 3)

    def test_min_shared_skips_rare_pairs(self):
        related = self.graph.top_related_by_lift("bread", 5, 2)
        self.assertEqual([row[:2] for row in related], [("whole milk", 2)])

    def test_k_limits_result(self):
        self.assertEqual(len(self.graph.top_related_by_lift("whole milk", 2, 1)), 2)

    def test_item_bought_alone_has_no_related(self):
        self.assertEqual(self.graph.top_related_by_lift("soda", 3, 1), [])

    def test_unknown_item_refused(self):
        with self.assertRaises(ValueError):
            self.graph.top_related_by_lift("caviar", 3, 1)

    def test_zero_k_or_min_shared_refused(self):
        with self.assertRaises(ValueError):
            self.graph.top_related_by_lift("bread", 0, 1)
        with self.assertRaises(ValueError):
            self.graph.top_related_by_lift("bread", 3, 0)


class TestTopPairsByLift(GraphTestCase):
    """M41: pairs ranked by lift."""

    def test_highest_lift_first(self):
        pairs = self.graph.top_pairs_by_lift(1, 1)
        self.assertEqual(pairs[0][:3], ("bread", "butter", 1))
        self.assertAlmostEqual(pairs[0][3], 2.0)

    def test_min_shared_skips_rare_pairs(self):
        pairs = self.graph.top_pairs_by_lift(5, 2)
        self.assertEqual([pair[:3] for pair in pairs], [("bread", "whole milk", 2)])

    def test_min_shared_above_every_pair(self):
        self.assertEqual(self.graph.top_pairs_by_lift(5, 3), [])

    def test_empty_graph_has_no_pairs(self):
        self.assertEqual(ItemGraph().top_pairs_by_lift(5, 1), [])

    def test_zero_k_or_min_shared_refused(self):
        with self.assertRaises(ValueError):
            self.graph.top_pairs_by_lift(0, 1)
        with self.assertRaises(ValueError):
            self.graph.top_pairs_by_lift(3, 0)


if __name__ == "__main__":
    unittest.main()

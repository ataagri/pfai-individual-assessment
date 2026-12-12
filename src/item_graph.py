"""Item co-occurrence graph: which items are bought together, and how often."""

import heapq
import logging
from collections import defaultdict
from itertools import combinations

logger = logging.getLogger(__name__)


class ItemGraph:
    """An undirected, weighted graph of items bought in the same basket.

    Nodes are item names. An edge joins two items that appear in the same basket, and
    its weight is the number of baskets that contain both. The graph is stored as an
    adjacency list: a dict mapping each item to a dict of {neighbour: weight}. Every
    edge is stored in both directions, so an item's neighbours are one lookup away.

    Item names must match the stored names exactly (lower case). The graph does no
    text cleaning; DataCleaner already did it.
    """

    def __init__(self):
        """Start with an empty graph."""
        self.adjacency = {}

    def build(self, basket_rows):
        """Rebuild the graph from (basket_id, item_name) rows, replacing any old graph.

        Big-O: O(R + sum of m squared), where R is the number of rows and m is the
        number of items in each basket, because every pair in a basket is visited once.

        Args:
            basket_rows: iterable of (basket_id, item_name) tuples, for example from
                BasketRepository.get_basket_item_names(). Order does not matter.
        """
        self.adjacency = {}
        baskets = defaultdict(list)
        for basket_id, item_name in basket_rows:
            baskets[basket_id].append(item_name)

        for item_names in baskets.values():
            self.add_basket(item_names)
        logger.info(
            "Built item graph: %d items, %d edges from %d baskets",
            self.item_count(),
            self.edge_count(),
            len(baskets),
        )

    def add_basket(self, item_names):
        """Add one basket: every item becomes a node, every pair of items an edge.

        Big-O: O(m squared) for a basket of m items.

        Args:
            item_names: the item names in one basket.
        """
        # A set removes a repeated name, which would otherwise join an item to itself.
        # Sorting makes the order the same on every run, because set order is not.
        unique_items = sorted(set(item_names))
        for item_name in unique_items:
            self.adjacency.setdefault(item_name, {})
        for first, second in combinations(unique_items, 2):
            self.add_edge(first, second)

    def add_edge(self, first, second):
        """Add one shared basket to the edge between two items, in both directions.

        Big-O: O(1).
        """
        self.adjacency[first][second] = self.adjacency[first].get(second, 0) + 1
        self.adjacency[second][first] = self.adjacency[second].get(first, 0) + 1

    def has_item(self, item_name):
        """Return True if the item is a node in the graph. Big-O: O(1)."""
        return item_name in self.adjacency

    def item_count(self):
        """Return the number of nodes (items). Big-O: O(1)."""
        return len(self.adjacency)

    def edge_count(self):
        """Return the number of edges (distinct item pairs bought together).

        Each edge is stored twice, once from each end, so the total is halved.
        Big-O: O(V), where V is the number of items.
        """
        total = 0
        for neighbours in self.adjacency.values():
            total += len(neighbours)
        return total // 2

    def weight(self, first, second):
        """Return how many baskets contain both items; 0 if never together.

        Big-O: O(1).

        Raises:
            ValueError: if either item is not in the graph.
        """
        self.require_item(first)
        self.require_item(second)
        return self.adjacency[first].get(second, 0)

    def require_item(self, item_name):
        """Refuse an item that is not a node, so a typo is not read as "no links".

        Raises:
            ValueError: if the item is not in the graph.
        """
        if not self.has_item(item_name):
            raise ValueError(f"Unknown item: {item_name}")

    def top_related(self, item_name, k):
        """Return the k items most often bought in the same basket as item_name.

        This answers "customers who bought this also bought...". heapq.nlargest keeps
        a heap of only k entries while it scans the neighbours, so it does not sort
        all of them. Items with equal weight stay in the order they were first linked,
        which is the same on every run for the same data.

        Big-O: O(d log k), where d is the item's number of neighbours. Sorting all
        neighbours instead would be O(d log d).

        Args:
            item_name: the item to start from, as stored (lower case).
            k: how many related items to return (at least 1).

        Returns:
            list of (item_name, shared_baskets) tuples, highest first. Shorter than k
            if the item has fewer neighbours; empty if it was only bought alone.

        Raises:
            ValueError: if the item is not in the graph or k is less than 1.
        """
        self.require_item(item_name)
        if k < 1:
            raise ValueError("The number of related items must be at least 1.")

        neighbours = self.adjacency[item_name]
        return heapq.nlargest(k, neighbours.items(), key=lambda pair: pair[1])

    def edge_list(self):
        """Return every edge once, as (first_item, second_item, shared_baskets).

        Each edge is stored in both directions, so only the direction where the first
        name sorts before the second is kept.

        Big-O: O(V + E).
        """
        edges = []
        for first, neighbours in self.adjacency.items():
            for second, weight in neighbours.items():
                if first < second:
                    edges.append((first, second, weight))
        return edges

    def top_pairs(self, k):
        """Return the k pairs of items bought together in the most baskets.

        This answers "which item combinations are most common". It uses the same
        heapq.nlargest method as top_related, over every edge instead of one item's
        neighbours. Ties stay in edge_list() order, the same on every run.

        Big-O: O(V + E log k): edge_list() is O(V + E), then nlargest keeps a heap of
        k entries while it scans the E edges.

        Args:
            k: how many pairs to return (at least 1).

        Returns:
            list of (first_item, second_item, shared_baskets) tuples, highest first.

        Raises:
            ValueError: if k is less than 1.
        """
        if k < 1:
            raise ValueError("The number of pairs must be at least 1.")
        return heapq.nlargest(k, self.edge_list(), key=lambda edge: edge[2])

"""Item co-occurrence graph: which items are bought together, and how often."""

import heapq
import logging
from collections import defaultdict, deque
from itertools import combinations

logger = logging.getLogger(__name__)


class ItemGraph:
    """An undirected, weighted graph of items bought in the same basket.

    Nodes are item names. An edge joins two items that appear in the same basket, and
    its weight is the number of baskets that contain both. The graph is stored as an
    adjacency list: a dict mapping each item to a dict of {neighbour: weight}. Every
    edge is stored in both directions, so an item's neighbours are one lookup away.

    It also counts how many baskets contain each item, and how many baskets there are,
    so it can say whether two items are bought together more often than chance
    (support, confidence and lift).

    Item names must match the stored names exactly (lower case). The graph does no
    text cleaning; DataCleaner already did it.
    """

    def __init__(self):
        """Start with an empty graph."""
        self.adjacency = {}
        self.item_baskets = {}
        self.basket_count = 0

    def build(self, basket_rows):
        """Rebuild the graph from (basket_id, item_name) rows, replacing any old graph.

        Big-O: O(R + sum of m squared), where R is the number of rows and m is the
        number of items in each basket, because every pair in a basket is visited once.

        Args:
            basket_rows: iterable of (basket_id, item_name) tuples, for example from
                BasketRepository.get_basket_item_names(). Order does not matter.
        """
        self.adjacency = {}
        self.item_baskets = {}
        self.basket_count = 0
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
        # An empty basket would lower every support and lift without adding an item.
        if not unique_items:
            return
        self.basket_count += 1
        for item_name in unique_items:
            self.adjacency.setdefault(item_name, {})
            self.item_baskets[item_name] = self.item_baskets.get(item_name, 0) + 1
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

    # ----- Association measures (M41) -----

    def support(self, first, second):
        """Return the share of all baskets that contain both items (0 to 1).

        Big-O: O(1).

        Raises:
            ValueError: if either item is not in the graph.
        """
        return self.weight(first, second) / self.basket_count

    def confidence(self, first, second):
        """Return the share of baskets with first that also contain second (0 to 1).

        This is the rule "first, so also second"; it is not symmetric.
        Big-O: O(1).

        Raises:
            ValueError: if either item is not in the graph.
        """
        return self.weight(first, second) / self.item_baskets[first]

    def lift(self, first, second):
        """Return how many times more often the items are bought together than chance.

        lift = confidence(first, second) / share of all baskets with second. 1 means
        no link, above 1 bought together more than if they were independent, below 1
        less. The same in both directions. Big-O: O(1).

        Raises:
            ValueError: if either item is not in the graph.
        """
        # confidence() first: it refuses an unknown item before item_baskets is read.
        confidence = self.confidence(first, second)
        second_share = self.item_baskets[second] / self.basket_count
        return confidence / second_share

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

    def top_related_by_lift(self, item_name, k, min_shared):
        """Return the k items with the highest lift with item_name.

        Unlike top_related, an item that is in many baskets (whole milk) does not win
        just by being popular. Pairs shared by fewer than min_shared baskets are
        skipped, because one shared basket between two rare items gives a huge lift
        by chance.

        Big-O: O(d log k), where d is the item's number of neighbours, as top_related.

        Args:
            item_name: the item to start from, as stored (lower case).
            k: how many related items to return (at least 1).
            min_shared: the fewest shared baskets a pair needs (at least 1).

        Returns:
            list of (item_name, shared_baskets, lift) tuples, highest lift first.

        Raises:
            ValueError: if the item is not in the graph, or k or min_shared is less
                than 1.
        """
        self.require_item(item_name)
        self.check_ranking_limits(k, min_shared)
        rows = []
        for other, shared in self.adjacency[item_name].items():
            if shared >= min_shared:
                rows.append((other, shared, self.lift(item_name, other)))
        return heapq.nlargest(k, rows, key=lambda row: row[2])

    def top_pairs_by_lift(self, k, min_shared):
        """Return the k pairs of items with the highest lift.

        Pairs shared by fewer than min_shared baskets are skipped, as in
        top_related_by_lift.

        Big-O: O(V + E log k), as top_pairs.

        Args:
            k: how many pairs to return (at least 1).
            min_shared: the fewest shared baskets a pair needs (at least 1).

        Returns:
            list of (first_item, second_item, shared_baskets, lift) tuples, highest
            lift first.

        Raises:
            ValueError: if k or min_shared is less than 1.
        """
        self.check_ranking_limits(k, min_shared)
        rows = []
        for first, second, shared in self.edge_list():
            if shared >= min_shared:
                rows.append((first, second, shared, self.lift(first, second)))
        return heapq.nlargest(k, rows, key=lambda row: row[3])

    @staticmethod
    def check_ranking_limits(k, min_shared):
        """Refuse a k or a min_shared below 1.

        Raises:
            ValueError: if either is less than 1.
        """
        if k < 1:
            raise ValueError("The number of results must be at least 1.")
        if min_shared < 1:
            raise ValueError("The number of shared baskets must be at least 1.")

    def breadth_first_search(self, start_item, max_depth, min_shared=1):
        """Return the items that can be reached from start_item in at most max_depth steps.

        One step follows one edge, and only edges bought together in at least
        min_shared baskets. Most items share a basket with most others, so with
        min_shared 1 nearly every item is two steps away; a higher threshold keeps only
        strong links. A queue (collections.deque) holds the items still to expand, so
        all items one step away are found before any item two steps away. An item is
        marked as found when it joins the queue, so no item is queued twice.

        Big-O: O(V + E) in the worst case, where V is the number of items and E the
        number of edges: each item is taken from the queue at most once, and each of
        its edges is checked once. A small max_depth or a high min_shared stops sooner.

        Args:
            start_item: the item to start from, as stored (lower case).
            max_depth: the most steps to take (at least 1).
            min_shared: the fewest shared baskets an edge needs to be followed
                (at least 1).

        Returns:
            list of (item_name, steps, reached_from) tuples in the order found: all
            items one step away first, then two steps, and so on. reached_from is the
            item one step closer to start_item. The start item is not listed.

        Raises:
            ValueError: if the item is not in the graph, or max_depth or min_shared
                is less than 1.
        """
        self.require_item(start_item)
        if max_depth < 1:
            raise ValueError("The number of steps must be at least 1.")
        if min_shared < 1:
            raise ValueError("The number of shared baskets must be at least 1.")

        steps = {start_item: 0}
        found = []
        queue = deque([start_item])
        while queue:
            item_name = queue.popleft()
            if steps[item_name] == max_depth:
                continue
            for neighbour, shared in self.adjacency[item_name].items():
                if shared >= min_shared and neighbour not in steps:
                    steps[neighbour] = steps[item_name] + 1
                    found.append((neighbour, steps[neighbour], item_name))
                    queue.append(neighbour)
        return found

    def most_connected(self, k, weighted=False):
        """Return the k items with the most links to other items.

        The degree of an item is how many different items it was bought with. The
        weighted degree adds up the shared baskets on all its edges, so it also counts
        how often: an item in a basket of m items adds m - 1. Ranking uses
        heapq.nlargest, as in top_related. Ties stay in the order the items were
        first added, the same on every run for the same data.

        Big-O: O(V + E + V log k): one pass over every item and its edges to add up
        the weights, then a heap of k entries over the V items.

        Args:
            k: how many items to return (at least 1).
            weighted: False ranks by degree, True by weighted degree.

        Returns:
            list of (item_name, degree, weighted_degree) tuples, highest first.

        Raises:
            ValueError: if k is less than 1.
        """
        if k < 1:
            raise ValueError("The number of items must be at least 1.")

        rows = []
        for item_name, neighbours in self.adjacency.items():
            rows.append((item_name, len(neighbours), sum(neighbours.values())))
        if weighted:
            return heapq.nlargest(k, rows, key=lambda row: row[2])
        return heapq.nlargest(k, rows, key=lambda row: row[1])

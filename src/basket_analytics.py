"""Statistics and insights about baskets, members and items."""

import logging
import statistics
from collections import Counter

logger = logging.getLogger(__name__)


class BasketAnalytics:
    """Turn query results and the item graph into insights for the menu and charts.

    BasketRepository fetches the data and ItemGraph answers the item-relation
    questions; this class combines them and computes the statistics. It writes no SQL.
    """

    def __init__(self, repository, graph):
        """Keep the repository and graph, and build the graph from the database.

        Args:
            repository: a BasketRepository on the loaded database.
            graph: an ItemGraph, built here so it is never used empty.
        """
        self.repository = repository
        self.graph = graph
        self.refresh_graph()

    def refresh_graph(self):
        """Rebuild the item graph from the database.

        The graph is a copy of the data, so call this after any basket is added,
        changed or deleted, or combinations and "also bought" will be out of date.
        """
        self.graph.build(self.repository.get_basket_item_names())

    # ----- Totals, items and members (M13, M14, M15) -----

    def get_totals(self):
        """Return the counts of members, items, baskets, basket items and purchases.

        "purchases" is the number of records in the original CSV.

        Returns:
            dict, see BasketRepository.get_totals().
        """
        return self.repository.get_totals()

    def most_purchased_items(self, limit):
        """Return the most purchased items as (item_name, purchases, baskets) tuples."""
        return self.repository.top_items(limit)

    def least_purchased_items(self, limit):
        """Return the least purchased items as (item_name, purchases, baskets) tuples."""
        return self.repository.bottom_items(limit)

    def most_active_members(self, limit):
        """Return the members with most baskets as (member_id, baskets, purchases) tuples."""
        return self.repository.top_members(limit)

    def member_activity_summary(self):
        """Summarise baskets and purchases per member over all members.

        Returns:
            dict with keys members, mean_baskets, median_baskets, mean_purchases,
            median_purchases, min_purchases, max_purchases.

        Raises:
            ValueError: if there are no members.
        """
        activity = self.repository.get_member_activity()
        if not activity:
            raise ValueError("There are no members to analyse.")

        baskets = [row[1] for row in activity]
        purchases = [row[2] for row in activity]
        return {
            "members": len(activity),
            "mean_baskets": statistics.mean(baskets),
            "median_baskets": statistics.median(baskets),
            "mean_purchases": statistics.mean(purchases),
            "median_purchases": statistics.median(purchases),
            "min_purchases": min(purchases),
            "max_purchases": max(purchases),
        }

    # ----- Activity over time (M16) -----

    def daily_activity(self):
        """Return the number of baskets on each day, oldest first.

        Days without a basket are not listed.

        Returns:
            list of (datetime.date, baskets) tuples.
        """
        return self.repository.get_daily_basket_counts()

    def monthly_activity(self):
        """Return the number of baskets in each month, oldest first.

        Months are grouped in Python from the daily counts, using the date's own
        year and month, so no date text is cut up.

        Returns:
            list of (datetime.date, baskets) tuples; each date is the 1st of its month.
        """
        months = {}
        for day, baskets in self.daily_activity():
            month_start = day.replace(day=1)
            months[month_start] = months.get(month_start, 0) + baskets
        return sorted(months.items())

    # ----- Basket size (M17) -----

    def basket_sizes(self):
        """Return the size of every basket (items bought, repeats included), for a histogram."""
        return self.repository.get_basket_sizes()

    def basket_size_summary(self):
        """Summarise basket sizes.

        Returns:
            dict with keys baskets, mean, median, min, max, and distribution: a dict
            of {basket size: number of baskets}, smallest size first.

        Raises:
            ValueError: if there are no baskets.
        """
        sizes = self.basket_sizes()
        if not sizes:
            raise ValueError("There are no baskets to analyse.")

        return {
            "baskets": len(sizes),
            "mean": statistics.mean(sizes),
            "median": statistics.median(sizes),
            "min": min(sizes),
            "max": max(sizes),
            "distribution": dict(sorted(Counter(sizes).items())),
        }

    # ----- Item relations, from the graph (M18, M19, M39, M40) -----

    def common_combinations(self, k):
        """Return the k item pairs bought together in the most baskets.

        Args:
            k: how many pairs (at least 1).

        Returns:
            list of (first_item, second_item, shared_baskets, percent_of_baskets)
            tuples, most common first. The percent is the share of all baskets that
            contain both items (the "support" of the pair).

        Raises:
            ValueError: if k is less than 1.
        """
        pairs = self.graph.top_pairs(k)
        total_baskets = self.repository.get_totals()["baskets"]
        return [
            (first, second, shared, 100 * shared / total_baskets)
            for first, second, shared in pairs
        ]

    def also_bought(self, item_name, k):
        """Return what customers who bought item_name also bought in the same basket.

        Args:
            item_name: the item, upper or lower case.
            k: how many related items (at least 1).

        Returns:
            list of (item_name, shared_baskets, percent) tuples, highest first. The
            percent is the share of baskets with item_name that also contain the other
            item (the "confidence" of the rule). Empty if the item is in no basket.

        Raises:
            ValueError: if the item is unknown or k is less than 1.
        """
        stored_name, item_baskets = self.find_item(item_name)
        if item_baskets == 0:
            return []

        related = self.graph.top_related(stored_name, k)
        logger.info("Also bought with %s: %d items", stored_name, len(related))
        return [
            (other, shared, 100 * shared / item_baskets)
            for other, shared in related
        ]

    def find_item(self, item_name):
        """Return the item's stored name and how many baskets contain it.

        The graph needs the stored lower-case name, so the user's spelling is not used.

        Args:
            item_name: the item, upper or lower case.

        Returns:
            (stored_name, basket_count) tuple. basket_count is 0 for an item that is
            in no basket, which is also not a node in the graph.

        Raises:
            ValueError: if the item is unknown.
        """
        found = self.repository.get_item_basket_count(item_name)
        if found is None:
            raise ValueError(f"Unknown item: {item_name}")
        return found

    def items_within_steps(self, item_name, max_steps, min_shared):
        """Return the items linked to item_name through at most max_steps baskets (M39).

        Args:
            item_name: the item to start from, upper or lower case.
            max_steps: the most steps to take (at least 1).
            min_shared: the fewest shared baskets a link needs (at least 1).

        Returns:
            list of (item_name, steps, reached_from) tuples, nearest first, as
            ItemGraph.breadth_first_search returns them. Empty if the item is in no
            basket.

        Raises:
            ValueError: if the item is unknown, or max_steps or min_shared is less
                than 1.
        """
        stored_name, item_baskets = self.find_item(item_name)
        if item_baskets == 0:
            return []

        found = self.graph.breadth_first_search(stored_name, max_steps, min_shared)
        logger.info(
            "Items within %d steps of %s (links of %d+ baskets): %d",
            max_steps, stored_name, min_shared, len(found),
        )
        return found

    def most_connected_items(self, k, weighted):
        """Return the k items linked to the most other items (M40).

        Args:
            k: how many items (at least 1).
            weighted: False ranks by how many different items each was bought with,
                True by the total shared baskets on all its links.

        Returns:
            list of (item_name, degree, weighted_degree) tuples, highest first.

        Raises:
            ValueError: if k is less than 1.
        """
        return self.graph.most_connected(k, weighted)

    # ----- Filtered results (M20) -----

    @staticmethod
    def summarise_records(records):
        """Count what a filtered search returned.

        The filters themselves are BasketRepository.find_by_member, find_by_item and
        find_by_date_range; this summarises any of their results.

        Args:
            records: tuples in RECORD_COLUMNS order
                (basket_id, member_id, basket_date, item_name, quantity).

        Returns:
            dict with keys records, baskets, members, items, purchases.
        """
        return {
            "records": len(records),
            "baskets": len({record[0] for record in records}),
            "members": len({record[1] for record in records}),
            "items": len({record[3] for record in records}),
            "purchases": sum(record[4] for record in records),
        }

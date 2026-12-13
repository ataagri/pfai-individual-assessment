"""Statistics and insights about baskets, members and items."""

import heapq
import logging
import statistics
from collections import Counter

logger = logging.getLogger(__name__)

# Row and column labels for weekday_month_activity(), in date.weekday() and
# date.month order.
WEEKDAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTH_NAMES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
               "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# Member segment thresholds (M50), fixed, chosen from the real data on 2026-12-13
# (3,898 members): 36% shopped in the last 90 days and 15% not in the last 365; 19% have
# 6+ baskets (median 4) and 27% at most 2; 10% average 3.5+ items a basket (median 2.5).
RECENT_DAYS = 90
LAPSED_DAYS = 365
FREQUENT_BASKETS = 6
OCCASIONAL_BASKETS = 2
LARGE_BASKET_SIZE = 3.5

# The segments in the order their rules are tried, each with its rule for the user.
# The first rule that matches decides, so "Big basket" only holds members who are
# neither lapsed nor frequent.
SEGMENT_RULES = (
    ("Lapsed", f"no basket in the last {LAPSED_DAYS} days"),
    ("Loyal", f"{FREQUENT_BASKETS}+ baskets, the last within {RECENT_DAYS} days"),
    ("At risk", f"{FREQUENT_BASKETS}+ baskets, none in the last {RECENT_DAYS} days"),
    ("Big basket", f"{LARGE_BASKET_SIZE:g}+ items per basket on average"),
    ("Occasional", f"at most {OCCASIONAL_BASKETS} baskets"),
    ("Regular", "every other member with baskets"),
    ("No baskets", "all of the member's baskets were deleted"),
)
SEGMENT_NAMES = tuple(name for name, _rule in SEGMENT_RULES)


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

    # ----- Member segments (M50) -----

    @staticmethod
    def classify_member(days_since_last, baskets, average_size):
        """Return the segment of a member with at least one basket.

        The rules are tried in SEGMENT_RULES order and the first match wins.

        Args:
            days_since_last: days from the member's last basket to the dataset's last
                basket date (0 if they shopped on that day).
            baskets: the member's number of baskets (at least 1).
            average_size: items per basket, repeats included.

        Returns:
            str: one of SEGMENT_NAMES, never "No baskets".
        """
        if days_since_last > LAPSED_DAYS:
            return "Lapsed"
        if baskets >= FREQUENT_BASKETS and days_since_last <= RECENT_DAYS:
            return "Loyal"
        if baskets >= FREQUENT_BASKETS:
            return "At risk"
        if average_size >= LARGE_BASKET_SIZE:
            return "Big basket"
        if baskets <= OCCASIONAL_BASKETS:
            return "Occasional"
        return "Regular"

    def member_segments(self):
        """Put every member into one segment, by recency, frequency and basket size.

        Recency is counted back from the dataset's last basket date, not today, because
        the data ends in 2015. O(m) for m members.

        Returns:
            dict with keys "reference_day" (the last basket date) and "members": a list
            of (member_id, segment, days_since_last, baskets, average_size) tuples by
            member_id. days_since_last and average_size are None for "No baskets".

        Raises:
            ValueError: if there are no baskets.
        """
        rows = self.repository.get_member_last_baskets()
        last_days = [last_day for _member, last_day, _baskets, _purchases in rows
                     if last_day is not None]
        if not last_days:
            raise ValueError("There are no baskets to analyse.")
        reference_day = max(last_days)

        members = []
        for member_id, last_day, baskets, purchases in rows:
            if baskets == 0:
                members.append((member_id, "No baskets", None, 0, None))
                continue
            days_since_last = (reference_day - last_day).days
            average_size = purchases / baskets
            segment = self.classify_member(days_since_last, baskets, average_size)
            members.append((member_id, segment, days_since_last, baskets, average_size))
        logger.info("Segmented %d members, reference day %s", len(members), reference_day)
        return {"reference_day": reference_day, "members": members}

    def segment_summary(self):
        """Return how many members are in each segment and what they look like on average.

        Returns:
            dict with keys "reference_day" and "segments": a list of (segment,
            members, percent, mean_days_since_last, mean_baskets, mean_average_size)
            tuples in SEGMENT_NAMES order, every segment listed even when empty. The
            three means are None for an empty segment and for "No baskets".

        Raises:
            ValueError: if there are no baskets.
        """
        segmented = self.member_segments()
        members = segmented["members"]
        segments = []
        for segment in SEGMENT_NAMES:
            in_segment = [row for row in members if row[1] == segment]
            with_baskets = [row for row in in_segment if row[3] > 0]
            if with_baskets:
                means = (statistics.mean(row[2] for row in with_baskets),
                         statistics.mean(row[3] for row in with_baskets),
                         statistics.mean(row[4] for row in with_baskets))
            else:
                means = (None, None, None)
            percent = 100 * len(in_segment) / len(members)
            segments.append((segment, len(in_segment), percent) + means)
        return {"reference_day": segmented["reference_day"], "segments": segments}

    def members_in_segment(self, segment):
        """Return the members of one segment.

        Args:
            segment: one of SEGMENT_NAMES.

        Returns:
            list of (member_id, segment, days_since_last, baskets, average_size) tuples
            by member_id, as member_segments gives them.

        Raises:
            ValueError: if the segment is unknown or there are no baskets.
        """
        if segment not in SEGMENT_NAMES:
            raise ValueError(f"Unknown segment: {segment}")
        return [row for row in self.member_segments()["members"] if row[1] == segment]

    # ----- Repeat purchases (M51) -----

    def repeat_purchases(self):
        """For each item, how many members bought it again on another day, and how soon.

        The gaps are the days between one member's consecutive purchases of the item,
        pooled over all its repeat buyers, so a member who bought it often adds more
        gaps. O(r + g log g) for r purchase rows and g gaps (the median sorts them).

        Returns:
            list of (item_name, buyers, repeat_buyers, repeat_percent,
            median_days_between) tuples by item name. buyers is the members who bought
            the item at all; repeat_buyers those who bought it on 2+ days;
            median_days_between is None if nobody bought it twice. Items in no basket
            are not listed.
        """
        days_bought = {}
        for item_name, member_id, day in self.repository.get_item_purchase_days():
            days_bought.setdefault((item_name, member_id), []).append(day)

        buyers = Counter()
        repeat_buyers = Counter()
        gaps = {}
        # Rows come ordered by date, so each member's list of days is already sorted.
        for (item_name, _member_id), days in days_bought.items():
            buyers[item_name] += 1
            item_gaps = gaps.setdefault(item_name, [])
            if len(days) > 1:
                repeat_buyers[item_name] += 1
                for earlier, later in zip(days, days[1:]):
                    item_gaps.append((later - earlier).days)

        results = []
        for item_name in sorted(buyers):
            median_gap = statistics.median(gaps[item_name]) if gaps[item_name] else None
            percent = 100 * repeat_buyers[item_name] / buyers[item_name]
            results.append(
                (item_name, buyers[item_name], repeat_buyers[item_name], percent, median_gap)
            )
        return results

    def most_repeated_items(self, k):
        """Return the k items bought again on another day by the most members.

        Args:
            k: how many items (at least 1).

        Returns:
            list of repeat_purchases() tuples, most repeat buyers first, ties by item
            name; only items with at least one repeat buyer.

        Raises:
            ValueError: if k is less than 1.
        """
        if k < 1:
            raise ValueError("The number of items must be at least 1.")
        repeated = [row for row in self.repeat_purchases() if row[2] > 0]
        top = heapq.nlargest(k, repeated, key=lambda row: row[2])
        logger.info("Most repeated items: %d of %d with repeats", len(top), len(repeated))
        return top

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

    # ----- Time patterns (M43) -----

    def weekday_month_activity(self):
        """Return the average number of baskets per day for each weekday in each month.

        Averages, not totals: a month with five Saturdays would otherwise look busier
        on Saturdays than one with four. Months of different years are combined, so
        "Mar" covers March 2014 and March 2015. Days without a basket are not counted.

        Returns:
            list of 7 rows (WEEKDAY_NAMES order), each a list of 12 values
            (MONTH_NAMES order): the mean baskets per day, or None if no day with
            baskets falls on that weekday in that month. An empty list if there are
            no baskets at all.
        """
        daily = self.daily_activity()
        if not daily:
            return []

        baskets = {}
        days = {}
        for day, day_baskets in daily:
            cell = (day.weekday(), day.month)
            baskets[cell] = baskets.get(cell, 0) + day_baskets
            days[cell] = days.get(cell, 0) + 1

        grid = []
        for weekday in range(7):
            row = []
            for month in range(1, 13):
                cell = (weekday, month)
                if cell in days:
                    row.append(baskets[cell] / days[cell])
                else:
                    row.append(None)
            grid.append(row)
        return grid

    def item_trends(self, first_year, second_year, k):
        """Return the items whose share of baskets rose or fell most between two years.

        The share is the percent of that year's baskets that contain the item. Shares
        are compared, not basket counts, because when the number of baskets falls
        (2015 has 12.5% fewer than 2014) nearly every count falls with it.

        Args:
            first_year: the earlier year, for example 2014.
            second_year: the later year, for example 2015.
            k: how many items in each list (at least 1).

        Returns:
            dict with keys "rising" and "falling", each a list of (item_name,
            first_share, second_share, change) tuples; shares are percents and change
            is second_share minus first_share in percentage points. "rising" is
            largest rise first and only rises; "falling" largest fall first and only
            falls.

        Raises:
            ValueError: if k is less than 1, the years are the same, or either year
                has no baskets.
        """
        if k < 1:
            raise ValueError("The number of items must be at least 1.")
        if first_year == second_year:
            raise ValueError("Choose two different years.")

        year_baskets = self.baskets_per_year()
        for year in (first_year, second_year):
            if year not in year_baskets:
                raise ValueError(f"There are no baskets in {year}.")

        item_baskets = {}
        for item_name, year, baskets in self.repository.get_item_baskets_by_year():
            item_baskets[(item_name, year)] = baskets
        item_names = sorted({item_name for item_name, _year in item_baskets})

        changes = []
        for item_name in item_names:
            first_count = item_baskets.get((item_name, first_year), 0)
            second_count = item_baskets.get((item_name, second_year), 0)
            first_share = 100 * first_count / year_baskets[first_year]
            second_share = 100 * second_count / year_baskets[second_year]
            changes.append((item_name, first_share, second_share, second_share - first_share))

        rising = [row for row in changes if row[3] > 0]
        falling = [row for row in changes if row[3] < 0]
        return {
            "rising": heapq.nlargest(k, rising, key=lambda row: row[3]),
            "falling": heapq.nsmallest(k, falling, key=lambda row: row[3]),
        }

    def baskets_per_year(self):
        """Return {year: baskets} from the daily counts."""
        years = {}
        for day, baskets in self.daily_activity():
            years[day.year] = years.get(day.year, 0) + baskets
        return years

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

    # ----- Item relations, from the graph (M18, M19, M39, M40, M41) -----

    def common_combinations(self, k):
        """Return the k item pairs bought together in the most baskets.

        Args:
            k: how many pairs (at least 1).

        Returns:
            list of (first_item, second_item, shared_baskets, percent_of_baskets,
            lift) tuples, most common first. The percent is the share of all baskets
            that contain both items (the "support" of the pair).

        Raises:
            ValueError: if k is less than 1.
        """
        return [
            (first, second, shared, 100 * self.graph.support(first, second),
             self.graph.lift(first, second))
            for first, second, shared in self.graph.top_pairs(k)
        ]

    def strongest_pairs(self, k, min_shared):
        """Return the k item pairs with the highest lift (M41).

        Args:
            k: how many pairs (at least 1).
            min_shared: the fewest shared baskets a pair needs (at least 1).

        Returns:
            list of (first_item, second_item, shared_baskets, lift) tuples, highest
            lift first.

        Raises:
            ValueError: if k or min_shared is less than 1.
        """
        return self.graph.top_pairs_by_lift(k, min_shared)

    def also_bought(self, item_name, k):
        """Return what customers who bought item_name also bought in the same basket.

        Args:
            item_name: the item, upper or lower case.
            k: how many related items (at least 1).

        Returns:
            list of (item_name, shared_baskets, percent, lift) tuples, most shared
            baskets first. The percent is the share of baskets with item_name that
            also contain the other item (the "confidence" of the rule). Empty if the
            item is in no basket.

        Raises:
            ValueError: if the item is unknown or k is less than 1.
        """
        stored_name, item_baskets = self.find_item(item_name)
        if item_baskets == 0:
            return []

        related = self.graph.top_related(stored_name, k)
        logger.info("Also bought with %s: %d items", stored_name, len(related))
        return [
            (other, shared, 100 * self.graph.confidence(stored_name, other),
             self.graph.lift(stored_name, other))
            for other, shared in related
        ]

    def also_bought_by_lift(self, item_name, k, min_shared):
        """Return the items bought with item_name more often than chance (M41).

        Args:
            item_name: the item, upper or lower case.
            k: how many related items (at least 1).
            min_shared: the fewest shared baskets a pair needs (at least 1).

        Returns:
            list of (item_name, shared_baskets, percent, lift) tuples, highest lift
            first; percent as in also_bought. Empty if the item is in no basket.

        Raises:
            ValueError: if the item is unknown, or k or min_shared is less than 1.
        """
        stored_name, item_baskets = self.find_item(item_name)
        if item_baskets == 0:
            return []

        related = self.graph.top_related_by_lift(stored_name, k, min_shared)
        logger.info("Also bought by lift with %s: %d items", stored_name, len(related))
        return [
            (other, shared, 100 * self.graph.confidence(stored_name, other), lift)
            for other, shared, lift in related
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

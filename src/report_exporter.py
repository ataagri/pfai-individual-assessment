"""Export search results to CSV files."""

import csv
import logging
import os

from src.basket_repository import RECORD_COLUMNS

logger = logging.getLogger(__name__)

# File names inside the exports folder from config.json, one per filter. Fixed names
# mean user input never becomes part of a path, and a new export replaces the old one
# instead of filling the folder with copies.
MEMBER_EXPORT_FILE = "member_records.csv"
ITEM_EXPORT_FILE = "item_records.csv"
DATE_RANGE_EXPORT_FILE = "date_range_records.csv"
COMBINED_EXPORT_FILE = "combined_filter_records.csv"


class ReportExporter:
    """Write filtered records to CSV files in the exports folder.

    It receives records the repository already found, so it runs no queries and
    works the same for every filter.
    """

    def __init__(self, exports_dir):
        """Keep the folder the CSV files are written to.

        Args:
            exports_dir: folder for the CSV files, from config.json.
        """
        self.exports_dir = exports_dir

    def export_records(self, records, file_name):
        """Export the result of a search, with a header row.

        Args:
            records: tuples in RECORD_COLUMNS order, from find_by_member,
                find_by_item, find_by_date_range or find_records.
            file_name: one of the file name constants, for example MEMBER_EXPORT_FILE.

        Returns:
            str: the path of the written file.

        Raises:
            ValueError: if there are no records. No file is written, so an empty
                search never replaces an earlier export.
        """
        if not records:
            raise ValueError("There are no records to export.")
        return self.write_csv(file_name, RECORD_COLUMNS, records)

    def write_csv(self, file_name, header, rows):
        """Write a header row and data rows to a CSV file in the exports folder.

        Creates the folder if it does not exist yet. The csv module quotes any value
        that contains a comma or a quote, so an item name cannot break a row.

        Args:
            file_name: the file name inside the exports folder.
            header: the column names.
            rows: sequences of values, in header order.

        Returns:
            str: the path of the written file.
        """
        os.makedirs(self.exports_dir, exist_ok=True)
        export_path = os.path.join(self.exports_dir, file_name)
        # newline="" lets the csv module write its own line endings; without it,
        # Windows would add a blank line after every row.
        with open(export_path, "w", newline="", encoding="utf-8") as export_file:
            writer = csv.writer(export_file)
            writer.writerow(header)
            writer.writerows(rows)
        logger.info("Exported %d rows to %s", len(rows), export_path)
        return export_path

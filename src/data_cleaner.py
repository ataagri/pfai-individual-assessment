"""Check the quality of the raw dataset and turn it into clean basket records."""

import logging
import os

import pandas as pd

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = ("Member_number", "Date", "itemDescription")

# The cleaned data uses the same names as the database columns, so DatabaseManager can
# insert it without renaming anything.
COLUMN_NAMES = {
    "Member_number": "member_id",
    "Date": "basket_date",
    "itemDescription": "item_name",
}

DATE_FORMAT = "%d-%m-%Y"

# members.member_id is a PostgreSQL INTEGER; a larger number would fail at insert time.
LARGEST_MEMBER_NUMBER = 2_147_483_647


class DataCleaner:
    """Report data problems, then clean the data into one row per basket item."""

    def __init__(self, processed_csv):
        """Store where the cleaned data will be saved.

        Args:
            processed_csv: path of the cleaned CSV, taken from config.json ("processed_csv").
        """
        self.processed_csv = processed_csv

    @staticmethod
    def parse_dates(date_text):
        """Convert DD-MM-YYYY text to dates; text that is not a real date becomes NaT.

        The format is given explicitly so that 05-01-2015 is always 5 January, never
        guessed as 1 May.

        Args:
            date_text: pandas Series of date text.

        Returns:
            pandas.Series: datetime values, NaT where the text was not a valid date.
        """
        return pd.to_datetime(date_text, format=DATE_FORMAT, errors="coerce")

    @staticmethod
    def standardise_item_names(item_names):
        """Remove surrounding spaces and use lower case, so spellings of one item match.

        This is the only text cleaning in the program.

        Args:
            item_names: pandas Series of item names.

        Returns:
            pandas.Series: the standardised names.
        """
        return item_names.str.strip().str.lower()

    def check_quality(self, data):
        """Count the problems in the raw data without changing it.

        Args:
            data: the DataFrame returned by DataLoader.load().

        Returns:
            dict: "rows", "missing_value_rows", "duplicate_rows", "invalid_dates",
            "inconsistent_item_names" (distinct names that change when standardised)
            and "unique_items_after_standardising".
        """
        columns = list(REQUIRED_COLUMNS)
        has_missing = data[columns].isna().any(axis=1)

        # A date that is present but cannot be parsed is invalid; a missing date is
        # already counted as a missing value.
        dates = self.parse_dates(data["Date"])
        invalid_dates = dates.isna() & data["Date"].notna()

        raw_names = pd.Series(data["itemDescription"].dropna().unique())
        standard_names = self.standardise_item_names(raw_names)

        report = {
            "rows": len(data),
            "missing_value_rows": int(has_missing.sum()),
            "duplicate_rows": int(data.duplicated(subset=columns).sum()),
            "invalid_dates": int(invalid_dates.sum()),
            "inconsistent_item_names": int((raw_names != standard_names).sum()),
            "unique_items_after_standardising": int(standard_names.nunique()),
        }
        logger.info("Data quality report: %s", report)
        return report

    def clean(self, data):
        """Produce one row per item in each basket, with a quantity and a basket id.

        Steps: drop rows with missing values, convert dates and drop invalid ones,
        standardise item names, count repeated items as quantity, add basket ids.
        The input DataFrame is not changed.

        Args:
            data: the DataFrame returned by DataLoader.load().

        Returns:
            pandas.DataFrame: columns basket_id, member_id, basket_date, item_name,
            quantity.

        Raises:
            ValueError: if no valid rows remain.
        """
        cleaned = data[list(REQUIRED_COLUMNS)].rename(columns=COLUMN_NAMES)
        cleaned = self.drop_missing_values(cleaned)
        cleaned = self.convert_dates(cleaned)
        if cleaned.empty:
            logger.error("No valid rows remain after cleaning")
            raise ValueError("No valid rows remain after cleaning.")

        cleaned = cleaned.assign(item_name=self.standardise_item_names(cleaned["item_name"]))
        cleaned = self.count_quantities(cleaned)
        cleaned = self.add_basket_ids(cleaned)
        logger.info(
            "Cleaned data: %d basket items in %d baskets",
            len(cleaned),
            cleaned["basket_id"].nunique(),
        )
        return cleaned

    def drop_missing_values(self, data):
        """Remove rows where any column is empty, logging how many were removed.

        Args:
            data: DataFrame with columns member_id, basket_date, item_name.

        Returns:
            pandas.DataFrame: the complete rows, with member_id as a whole number.

        Raises:
            ValueError: if a member number is not a whole number from 1 to
                LARGEST_MEMBER_NUMBER (see check_member_numbers).
        """
        complete = data.dropna()
        removed = len(data) - len(complete)
        if removed:
            logger.warning("Removed %d rows with missing values", removed)
        self.check_member_numbers(complete["member_id"])
        # An empty cell makes pandas read the member column as decimals (1808.0),
        # so it is turned back into whole numbers once the gaps are gone.
        return complete.astype({"member_id": int})

    @staticmethod
    def check_member_numbers(member_ids):
        """Refuse the data if any member number is not a whole number from 1 to the largest.

        The coursework CSV passes; an uploaded file might not (M47). Without this check
        1.5 would silently become member 1, and text would fail with a confusing error.

        Args:
            member_ids: pandas Series of member numbers, with no missing values.

        Raises:
            ValueError: saying how many rows are wrong.
        """
        numbers = pd.to_numeric(member_ids, errors="coerce")
        valid = numbers.notna() & (numbers % 1 == 0) & numbers.between(1, LARGEST_MEMBER_NUMBER)
        invalid_rows = int((~valid).sum())
        if invalid_rows:
            logger.error("Refused data: %d rows have an invalid member number", invalid_rows)
            raise ValueError(
                f"{invalid_rows:,} rows have a member number that is not a whole number "
                f"from 1 to {LARGEST_MEMBER_NUMBER:,}."
            )

    def convert_dates(self, data):
        """Turn basket_date text into dates and remove rows whose date is not valid.

        Args:
            data: DataFrame with a basket_date text column in DD-MM-YYYY format.

        Returns:
            pandas.DataFrame: rows with a valid date, basket_date as datetime.
        """
        with_dates = data.assign(basket_date=self.parse_dates(data["basket_date"]))
        valid = with_dates[with_dates["basket_date"].notna()]
        removed = len(with_dates) - len(valid)
        if removed:
            logger.warning("Removed %d rows with invalid dates", removed)
        return valid

    def count_quantities(self, data):
        """Merge repeated member-date-item rows into one row with a quantity.

        A repeated row is read as the member buying the item more than once, so the
        rows are counted rather than deleted.

        Args:
            data: DataFrame with columns member_id, basket_date, item_name.

        Returns:
            pandas.DataFrame: one row per member, date and item, with a quantity column.
        """
        group_columns = ["member_id", "basket_date", "item_name"]
        counted = data.groupby(group_columns).size().reset_index(name="quantity")
        merged = len(data) - len(counted)
        if merged:
            logger.info("Merged %d repeated rows into quantities", merged)
        return counted

    def add_basket_ids(self, data):
        """Give every member-date pair its own whole-number basket id, starting at 1.

        Args:
            data: DataFrame with columns member_id and basket_date.

        Returns:
            pandas.DataFrame: the same rows with basket_id as the first column.
        """
        # ngroup() numbers the groups 0, 1, 2... in member then date order; adding 1 starts
        # at 1 like database ids. These ids group the CSV only: PostgreSQL gives its own.
        basket_ids = data.groupby(["member_id", "basket_date"]).ngroup() + 1
        with_ids = data.assign(basket_id=basket_ids)
        return with_ids[["basket_id", "member_id", "basket_date", "item_name", "quantity"]]

    def save(self, cleaned):
        """Write the cleaned data to the processed CSV file, creating its folder.

        Dates are written as YYYY-MM-DD.

        Args:
            cleaned: the DataFrame returned by clean().

        Returns:
            str: the path the file was written to.
        """
        folder = os.path.dirname(self.processed_csv)
        if folder:
            os.makedirs(folder, exist_ok=True)
        cleaned.to_csv(self.processed_csv, index=False)
        logger.info("Saved %d cleaned rows to %s", len(cleaned), self.processed_csv)
        return self.processed_csv

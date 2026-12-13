"""Load the supermarket basket CSV file into a pandas DataFrame."""

import logging

import pandas as pd

logger = logging.getLogger(__name__)

# The three columns every later step depends on. Checking them here means a wrong file
# fails at once with the missing column named, not later with a confusing KeyError.
REQUIRED_COLUMNS = ("Member_number", "Date", "itemDescription")

# Read as text whatever they look like: an uploaded file whose item names are all
# numbers would otherwise give a number column, and DataCleaner's text cleaning fails on it.
TEXT_COLUMNS = {"Date": str, "itemDescription": str}


class DataLoader:
    """Read the raw dataset and check it has the columns the program needs."""

    def __init__(self, csv_path):
        """Store the path; the file is not read until load() is called.

        Args:
            csv_path: path to the CSV file, taken from config.json ("raw_csv"), or a
                file object holding an uploaded CSV (M47).
        """
        self.csv_path = csv_path

    def load(self):
        """Read the CSV file and check that it is usable.

        The data is returned unchanged: converting dates and building baskets is the
        job of DataCleaner.

        Returns:
            pandas.DataFrame: one row per line of the file.

        Raises:
            FileNotFoundError: if the file does not exist.
            ValueError: if the file is empty, has no data rows, or lacks a required column.
        """
        data = self.read_csv()
        self.check_columns(data)
        if data.empty:
            logger.error("Dataset has a header but no rows: %s", self.csv_path)
            raise ValueError("The dataset file has no data rows.")

        logger.info("Loaded %d rows from %s", len(data), self.csv_path)
        return data

    def read_csv(self):
        """Read the file with pandas, logging the errors a user can cause.

        Returns:
            pandas.DataFrame: the file contents.

        Raises:
            FileNotFoundError: if the file does not exist.
            ValueError: if the file is completely empty, or is not text in CSV form
                (an uploaded spreadsheet or image, for example).
        """
        try:
            return pd.read_csv(self.csv_path, dtype=TEXT_COLUMNS)
        except FileNotFoundError:
            logger.error("Dataset file not found: %s", self.csv_path)
            raise
        except pd.errors.EmptyDataError as error:
            logger.error("Dataset file is empty: %s", self.csv_path)
            raise ValueError("The dataset file is empty.") from error
        except (pd.errors.ParserError, UnicodeDecodeError) as error:
            logger.error("Dataset file is not a readable CSV: %s (%s)", self.csv_path, error)
            raise ValueError("The file is not a readable CSV file.") from error

    def check_columns(self, data):
        """Check that every required column is present.

        Extra columns are allowed and left in place.

        Args:
            data: the DataFrame read from the file.

        Raises:
            ValueError: naming the missing columns.
        """
        missing_columns = [name for name in REQUIRED_COLUMNS if name not in data.columns]
        if missing_columns:
            logger.error("Dataset is missing columns %s: %s", missing_columns, self.csv_path)
            raise ValueError(f"The dataset is missing required columns: {missing_columns}")

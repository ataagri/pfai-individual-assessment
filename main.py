"""Start the Supermarket Basket Data Management system: build the objects, open the menu."""

import json
import logging
import os
import sys

import psycopg

from src.account_service import AccountService
from src.activity_logger import ActivityLogger
from src.basket_analytics import BasketAnalytics
from src.basket_repository import BasketRepository
from src.config_loader import load_config
from src.data_cleaner import DataCleaner
from src.data_loader import DataLoader
from src.database_manager import DatabaseManager
from src.dataset_manager import SAMPLE_DATASET_NAME, DatasetManager
from src.interactive_charts import InteractiveCharts
from src.item_graph import ItemGraph
from src.report_exporter import ReportExporter
from src.user_interface import UserInterface
from src.visualisation_service import VisualisationService

# The one fixed path: every other path is read from this file. Run from the project root.
CONFIG_PATH = "config.json"

logger = logging.getLogger(__name__)


def find_local_dataset(database):
    """Return the local user's dataset, creating the user and an empty dataset on the first run.

    The command-line app has no login, so it always works on the local user's first
    dataset. The menu fills an empty dataset from the CSV when it starts.

    Args:
        database: a connected DatabaseManager with the tables already created.

    Returns:
        int: the dataset_id.
    """
    user_id = AccountService(database.connection).get_local_user()
    datasets = DatasetManager(database)
    existing = datasets.list_datasets(user_id)
    if existing:
        return existing[0][0]
    return datasets.create_dataset(user_id, SAMPLE_DATASET_NAME, "sample")


def build_services(config, database, dataset_id):
    """Create the objects the menu calls, passing each the objects it needs.

    Args:
        config: the settings from load_config().
        database: a DatabaseManager that is already connected.
        dataset_id: the dataset the repository reads and changes.

    Returns:
        dict of the objects, in the form UserInterface expects; WebInterface also
        uses "charts", the interactive charts.
    """
    repository = BasketRepository(database.connection, dataset_id)
    analytics = BasketAnalytics(repository, ItemGraph())
    return {
        "loader": DataLoader(config["raw_csv"]),
        "cleaner": DataCleaner(config["processed_csv"]),
        "database": database,
        "repository": repository,
        "analytics": analytics,
        "visualiser": VisualisationService(analytics, config["charts_dir"]),
        "charts": InteractiveCharts(analytics),
        "exporter": ReportExporter(config["exports_dir"]),
    }


def main():
    """Read the settings, start logging, open the local dataset and run the menu.

    Returns:
        int: 0 if the program ended normally, 1 if it could not start.
    """
    try:
        config = load_config(CONFIG_PATH)
    except FileNotFoundError:
        print(f"Cannot start: {CONFIG_PATH} was not found. Run from the project folder.")
        return 1
    except json.JSONDecodeError as error:
        print(f"Cannot start: {CONFIG_PATH} is not valid JSON ({error}).")
        return 1
    except ValueError as error:
        print(f"Cannot start: {error}")
        return 1

    # The URL holds the database password, so it comes from the environment, never a file.
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("Cannot start: the DATABASE_URL environment variable is not set. See README.md.")
        return 1

    activity_logger = ActivityLogger(config["log_file"], config["log_level"])
    try:
        activity_logger.setup()
    except ValueError:
        print(f"Cannot start: log_level '{config['log_level']}' in {CONFIG_PATH} is not valid.")
        return 1

    database = DatabaseManager(database_url)
    try:
        database.connect()
    except psycopg.OperationalError as error:
        logger.error("Could not connect to the database: %s", error)
        print("Cannot start: the database could not be reached. Is it running? See README.md.")
        activity_logger.shutdown()
        return 1

    # finally closes the database and log file however the menu ends.
    try:
        database.create_tables()
        dataset_id = find_local_dataset(database)
        services = build_services(config, database, dataset_id)
        UserInterface(services, config["top_n"]).run()
    finally:
        database.close()
        activity_logger.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Start the Supermarket Basket Data Management system: build the objects, open the menu."""

import json
import sys

from src.activity_logger import ActivityLogger
from src.basket_analytics import BasketAnalytics
from src.basket_repository import BasketRepository
from src.config_loader import load_config
from src.data_cleaner import DataCleaner
from src.data_loader import DataLoader
from src.database_manager import DatabaseManager
from src.item_graph import ItemGraph
from src.report_exporter import ReportExporter
from src.user_interface import UserInterface
from src.visualisation_service import VisualisationService

# The one fixed path: every other path is read from this file. Run from the project root.
CONFIG_PATH = "config.json"


def build_services(config, database):
    """Create the objects the menu calls, passing each the objects it needs.

    Args:
        config: the settings from load_config().
        database: a DatabaseManager that is already connected.

    Returns:
        dict of the objects, in the form UserInterface expects.
    """
    repository = BasketRepository(database.connection)
    analytics = BasketAnalytics(repository, ItemGraph())
    return {
        "loader": DataLoader(config["raw_csv"]),
        "cleaner": DataCleaner(config["processed_csv"]),
        "database": database,
        "repository": repository,
        "analytics": analytics,
        "visualiser": VisualisationService(analytics, config["charts_dir"]),
        "exporter": ReportExporter(config["exports_dir"]),
    }


def main():
    """Read the settings, start logging, open the database and run the menu.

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

    activity_logger = ActivityLogger(config["log_file"], config["log_level"])
    try:
        activity_logger.setup()
    except ValueError:
        print(f"Cannot start: log_level '{config['log_level']}' in {CONFIG_PATH} is not valid.")
        return 1

    database = DatabaseManager(config["database"])
    # finally closes the database and log file however the menu ends.
    try:
        database.connect()
        database.create_tables()
        services = build_services(config, database)
        UserInterface(services, config["top_n"]).run()
    finally:
        database.close()
        activity_logger.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())

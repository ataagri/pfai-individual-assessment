"""Start the Streamlit web app: build the objects for this browser session, draw the page.

Run with: streamlit run streamlit_app.py (Docker does this; see README.md).
Streamlit runs this whole file again after every click, so anything slow or that must
happen once (the database connection, the log file) is done only the first time.
"""

import json
import logging
import os

import psycopg
import streamlit as st

from main import CONFIG_PATH, build_services, find_local_dataset
from src.activity_logger import APP_LOGGER_NAME, ActivityLogger
from src.config_loader import load_config
from src.database_manager import DatabaseManager
from src.web_interface import WebInterface

# Where this browser session keeps its objects between clicks.
SERVICES_KEY = "services"

logger = logging.getLogger(__name__)


def stop(message):
    """Show an error and draw nothing else on this run."""
    st.error(message)
    st.stop()


def read_config():
    """Return the settings from config.json, or stop with a clear message."""
    try:
        return load_config(CONFIG_PATH)
    except FileNotFoundError:
        stop(f"Cannot start: {CONFIG_PATH} was not found. Run from the project folder.")
    except json.JSONDecodeError as error:
        stop(f"Cannot start: {CONFIG_PATH} is not valid JSON ({error}).")
    except ValueError as error:
        stop(f"Cannot start: {error}")


def start_logging(config):
    """Start writing the activity log, once per server process.

    The logging module keeps its loggers for the whole process, across reruns and
    browser sessions, so a handler already attached means the log is running. Adding
    another would write every message twice.
    """
    if logging.getLogger(APP_LOGGER_NAME).handlers:
        return
    try:
        ActivityLogger(config["log_file"], config["log_level"]).setup()
    except ValueError:
        stop(f"Cannot start: log_level '{config['log_level']}' in {CONFIG_PATH} is not valid.")


def get_services(config):
    """Return this browser session's objects, connecting to the database the first time.

    Each browser session gets its own connection, kept in st.session_state, because
    one psycopg connection must not be used by two users at the same moment.
    """
    if SERVICES_KEY in st.session_state:
        return st.session_state[SERVICES_KEY]

    # The URL holds the database password, so it comes from the environment, never a file.
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        stop("Cannot start: the DATABASE_URL environment variable is not set. See README.md.")
    database = DatabaseManager(database_url)
    try:
        database.connect()
    except psycopg.OperationalError as error:
        logger.error("Could not connect to the database: %s", error)
        stop("Cannot start: the database could not be reached. Is it running? See README.md.")
    database.create_tables()
    # No login yet: like the CLI, the web app works on the local user's dataset.
    dataset_id = find_local_dataset(database.connection)
    services = build_services(config, database, dataset_id)
    st.session_state[SERVICES_KEY] = services
    logger.info("Web session started on dataset %s", dataset_id)
    return services


def main():
    """Set up the page and run the web interface for this click."""
    # No page_title: each page's own title names the browser tab.
    st.set_page_config(layout="wide")
    config = read_config()
    start_logging(config)
    services = get_services(config)
    try:
        WebInterface(services, config["top_n"]).run()
    except psycopg.OperationalError as error:
        # The database restarted or the network dropped. Forget the dead connection,
        # so the next click opens a new one.
        logger.error("Lost the database connection: %s", error)
        services["database"].close()
        st.session_state.pop(SERVICES_KEY, None)
        st.error("The connection to the database was lost. Reload the page to reconnect.")


if __name__ == "__main__":
    main()

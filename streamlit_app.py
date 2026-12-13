"""Start the Streamlit web app: log the user in, build their objects, draw the page.

Run with: streamlit run streamlit_app.py (Docker does this; see README.md).
Streamlit runs this whole file again after every click, so anything slow or that must
happen once (the database connection, the log file) is done only the first time.
"""

import json
import logging
import os
from functools import partial

import psycopg
import streamlit as st

from main import CONFIG_PATH, build_services
from src.account_service import LOCAL_USER_EMAIL, LOCAL_USER_SUB, AccountService
from src.activity_logger import APP_LOGGER_NAME, ActivityLogger
from src.config_loader import load_config
from src.data_cleaner import DataCleaner
from src.data_loader import DataLoader
from src.database_manager import DatabaseManager
from src.dataset_manager import DatasetManager
from src.web_interface import SERVICES_KEY, WebInterface

# Where this browser session keeps the logged-in user's objects between clicks.
USER_KEY = "user"

# Set to 1 to run without a login, as the one local user (docker-compose.yml does).
# Without it and without a login configured, the app refuses to start, so a deployment
# that lost its Cognito settings never opens everyone's data to one shared user.
ALLOW_LOCAL_USER = "ALLOW_LOCAL_USER"

# What the app offers, shown on the login page: (icon, title, one line).
LOGIN_FEATURES = [
    (":material/search:", "Search records",
     "Filter every purchase by member, item, date or basket size."),
    (":material/hub:", "Bought together",
     "Item pairs, \"also bought\" and lift from the item graph."),
    (":material/group:", "Members and trends",
     "Segments, repeat buyers and baskets over time."),
]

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


def login_configured():
    """Return True if .streamlit/secrets.toml has an [auth] section for st.login()."""
    try:
        return "auth" in st.secrets
    except FileNotFoundError:
        # Raised when there is no secrets.toml at all.
        return False


def get_identity():
    """Return (sub, email, can_log_out) for the person using this browser session.

    With a login configured, someone not logged in sees the login page and nothing
    else (M45). Cognito's sub, not the email, identifies the user: it never changes.
    Without a login, the app runs as the local user only if ALLOW_LOCAL_USER is set.

    Returns:
        tuple: (sub, email, can_log_out).
    """
    if login_configured():
        if not st.user.is_logged_in:
            login_page()
        return st.user.sub, st.user.email, True
    if os.environ.get(ALLOW_LOCAL_USER) == "1":
        return LOCAL_USER_SUB, LOCAL_USER_EMAIL, False
    logger.error("No login configured and %s is not set: refused to start", ALLOW_LOCAL_USER)
    stop("Cannot start: no login is configured. Add the [auth] settings to "
         f".streamlit/secrets.toml, or set {ALLOW_LOCAL_USER}=1 for a local run. "
         "See README.md.")


def login_page():
    """Show the login page and stop; Cognito's own pages do login and sign-up."""
    # Centred: a short card reads better than one line across a wide screen.
    st.set_page_config(page_title="Log in", layout="centered")
    st.space("large")
    with st.container(border=True, horizontal_alignment="center", gap="medium"):
        st.title("Supermarket basket analytics", icon=":material/shopping_basket:",
                 anchor=False, text_alignment="center")
        st.markdown("See what shoppers buy, what they buy together and how their baskets "
                    "change over time.", text_alignment="center")
        for column, (icon, title, text) in zip(st.columns(3), LOGIN_FEATURES):
            with column:
                st.markdown(f"{icon} **{title}**", text_alignment="center")
                st.caption(text, text_alignment="center")
        if st.button("Log in or sign up", type="primary", icon=":material/login:",
                     width="stretch"):
            st.login()
        st.caption("New here? Sign up on the same page with your email address; "
                   "Cognito sends a code to confirm it.", text_alignment="center")
    st.stop()


def connect(database_url):
    """Return a connected DatabaseManager with the tables created, or stop."""
    database = DatabaseManager(database_url)
    try:
        database.connect()
    except psycopg.OperationalError as error:
        logger.error("Could not connect to the database: %s", error)
        stop("Cannot start: the database could not be reached. Is it running? See README.md.")
    database.create_tables()
    return database


def build_user(config, database, identity):
    """Return the objects for one logged-in user, in the form WebInterface expects.

    Args:
        config: the settings from load_config().
        database: a connected DatabaseManager.
        identity: (sub, email, can_log_out) from get_identity().

    Returns:
        dict: "sub", "user_id", "email", "can_log_out", "database", "accounts",
        "datasets", "loader" and "cleaner".
    """
    sub, email, can_log_out = identity
    accounts = AccountService(database.connection)
    return {
        "sub": sub,
        "user_id": accounts.get_or_create_user(sub, email),
        "email": email,
        "can_log_out": can_log_out,
        "database": database,
        "accounts": accounts,
        "datasets": DatasetManager(database),
        "loader": DataLoader(config["raw_csv"]),
        "cleaner": DataCleaner(config["processed_csv"]),
    }


def get_user(config, identity):
    """Return this browser session's user objects, connecting the first time.

    Each browser session gets its own connection, kept in st.session_state, because
    one psycopg connection must not be used by two users at the same moment.
    """
    user = session_user(identity)
    if user is not None:
        return user
    # The URL holds the database password, so it comes from the environment, never a file.
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        stop("Cannot start: the DATABASE_URL environment variable is not set. See README.md.")
    user = build_user(config, connect(database_url), identity)
    st.session_state[USER_KEY] = user
    logger.info("Web session started for user %s", user["user_id"])
    return user


def session_user(identity):
    """Return the user objects this browser session keeps, or None if it keeps none.

    If someone else is now logged in (another sub), the last person's connection is
    closed and everything the session kept is dropped, so none of it reaches them.

    Args:
        identity: (sub, email, can_log_out) from get_identity().
    """
    user = st.session_state.get(USER_KEY)
    if user is None or user["sub"] == identity[0]:
        return user
    logger.info("A different user logged in: dropped user %s's session", user["user_id"])
    user["database"].close()
    st.session_state.clear()
    return None


def main():
    """Set up the page, log the user in and run the web interface for this click."""
    # No page_title: each page's own title names the browser tab.
    st.set_page_config(layout="wide")
    config = read_config()
    start_logging(config)
    user = get_user(config, get_identity())
    make_services = partial(build_services, config, user["database"])
    try:
        WebInterface(user, make_services, config["top_n"]).run()
    except psycopg.OperationalError as error:
        # The database restarted or the network dropped. Forget the dead connection,
        # so the next click opens a new one.
        logger.error("Lost the database connection: %s", error)
        user["database"].close()
        st.session_state.pop(USER_KEY, None)
        st.session_state.pop(SERVICES_KEY, None)
        st.error("The connection to the database was lost. Reload the page to reconnect.")


if __name__ == "__main__":
    main()

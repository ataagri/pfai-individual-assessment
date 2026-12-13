"""Tests for streamlit_app.py: who is logged in, and what the browser session keeps."""

import os
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.account_service import LOCAL_USER_EMAIL, LOCAL_USER_SUB
from streamlit_app import ALLOW_LOCAL_USER, USER_KEY, build_user
from tests.postgres_test_case import PostgresTestCase

# Placeholder [auth] settings: only their presence matters, nothing is contacted.
AUTH_SECRETS = {
    "redirect_uri": "http://localhost:8501/oauth2callback",
    "cookie_secret": "test-cookie-secret",
    "client_id": "test-client",
    "client_secret": "test-secret",
    "server_metadata_url": "https://example.com/.well-known/openid-configuration",
}

CONFIG = {"raw_csv": "raw.csv", "processed_csv": "processed.csv"}


def identity_app():
    """The script AppTest runs: show the identity get_identity() returns."""
    import streamlit as st

    from streamlit_app import get_identity

    sub, email, can_log_out = get_identity()
    st.text(sub)
    st.text(email)
    st.text(can_log_out)


def session_app(identity):
    """The script AppTest runs: show whether the session's user objects were kept."""
    import streamlit as st

    from streamlit_app import session_user

    st.text(session_user(identity) is not None)


class FakeDatabase:
    """Stands in for DatabaseManager: records that close() was called."""

    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class TestGetIdentity(unittest.TestCase):
    """M45: a login when [auth] is set; the local user only when allowed."""

    def run_app(self, allow_local=None, auth=False, user=None):
        """Run identity_app with ALLOW_LOCAL_USER, [auth] and st.user as given."""
        app = AppTest.from_function(identity_app, default_timeout=30)
        # AppTest reads the real .streamlit/secrets.toml when app.secrets is empty, and
        # the server's has [auth]. Any key makes it use these secrets and nothing else.
        app.secrets["test"] = "no file secrets"
        if auth:
            app.secrets["auth"] = AUTH_SECRETS
        if user is not None:
            app.user = user
        # Docker sets ALLOW_LOCAL_USER for the whole container; patch.dict restores it.
        with patch.dict(os.environ):
            os.environ.pop(ALLOW_LOCAL_USER, None)
            if allow_local is not None:
                os.environ[ALLOW_LOCAL_USER] = allow_local
            app.run()
        self.assertEqual(len(app.exception), 0)
        return app

    def shown(self, app):
        return [element.value for element in app.text]

    def test_local_user_when_allowed(self):
        app = self.run_app(allow_local="1")
        self.assertEqual(self.shown(app), [LOCAL_USER_SUB, LOCAL_USER_EMAIL, "False"])

    def test_refused_without_login_or_permission(self):
        # A deployment that lost its Cognito settings must not open as one shared user.
        for allow_local in (None, "0", "yes"):
            with self.subTest(allow_local=allow_local), \
                    self.assertLogs("streamlit_app", level="ERROR"):
                app = self.run_app(allow_local=allow_local)
            self.assertIn("no login is configured", app.error[0].value)
            self.assertEqual(self.shown(app), [])

    def test_login_page_when_not_logged_in(self):
        app = self.run_app(auth=True, user={"is_logged_in": False})
        self.assertEqual(app.title[0].value, "Supermarket basket analytics")
        self.assertEqual([button.label for button in app.button], ["Log in or sign up"])
        self.assertEqual(self.shown(app), [])

    def test_login_wins_over_local_user(self):
        app = self.run_app(allow_local="1", auth=True, user={"is_logged_in": False})
        self.assertEqual(self.shown(app), [])

    def test_logged_in_user_identified_by_sub(self):
        user = {"is_logged_in": True, "sub": "1a2b-3c4d", "email": "u1@warwick.ac.uk"}
        app = self.run_app(auth=True, user=user)
        self.assertEqual(self.shown(app), ["1a2b-3c4d", "u1@warwick.ac.uk", "True"])


class TestSessionUser(unittest.TestCase):
    """M48: one browser session never keeps another person's objects."""

    def run_app(self, kept_sub, identity):
        """Run session_app with a user kept for kept_sub; return the app and database."""
        database = FakeDatabase()
        app = AppTest.from_function(session_app, args=(identity,), default_timeout=30)
        app.session_state[USER_KEY] = {"sub": kept_sub, "user_id": 1, "database": database}
        app.session_state["dataset_id"] = 7
        app.run()
        self.assertEqual(len(app.exception), 0)
        return app, database

    def test_same_person_keeps_the_session(self):
        app, database = self.run_app("sub-a", ("sub-a", "a@warwick.ac.uk", True))
        self.assertEqual(app.text[0].value, "True")
        self.assertFalse(database.closed)

    def test_different_person_gets_nothing_from_the_last(self):
        app, database = self.run_app("sub-a", ("sub-b", "b@warwick.ac.uk", True))
        self.assertEqual(app.text[0].value, "False")
        self.assertTrue(database.closed)
        self.assertNotIn(USER_KEY, app.session_state)
        self.assertNotIn("dataset_id", app.session_state)


class TestBuildUser(PostgresTestCase):
    """build_user() finds or creates the user row for the identity."""

    def test_same_sub_same_user(self):
        first = build_user(CONFIG, self.database, ("sub-a", "a@warwick.ac.uk", True))
        again = build_user(CONFIG, self.database, ("sub-a", "a@warwick.ac.uk", True))
        other = build_user(CONFIG, self.database, ("sub-b", "b@warwick.ac.uk", True))
        self.assertEqual(first["user_id"], again["user_id"])
        self.assertNotEqual(first["user_id"], other["user_id"])

    def test_objects_share_the_connection_and_paths(self):
        user = build_user(CONFIG, self.database, (LOCAL_USER_SUB, LOCAL_USER_EMAIL, False))
        self.assertIs(user["datasets"].connection, self.database.connection)
        self.assertEqual(user["loader"].csv_path, "raw.csv")
        self.assertEqual(user["cleaner"].processed_csv, "processed.csv")
        self.assertFalse(user["can_log_out"])


if __name__ == "__main__":
    unittest.main()

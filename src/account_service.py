"""Find or create the row in the users table for a person who logs in."""

import logging

logger = logging.getLogger(__name__)

# The one user of the command-line app and of local runs, which have no Cognito login.
# A real Cognito sub is a UUID, so it can never be "local".
LOCAL_USER_SUB = "local"
LOCAL_USER_EMAIL = "local@localhost"


class AccountService:
    """Link a login identity (Cognito's sub) to a user_id in the database.

    The app never stores passwords: Cognito checks them, and this class only keeps the
    sub and the email Cognito reports.
    """

    def __init__(self, connection):
        """Keep the open connection made by DatabaseManager.connect().

        Args:
            connection: an open psycopg connection with the tables already created.
        """
        self.connection = connection

    def get_or_create_user(self, cognito_sub, email):
        """Return the user_id for this sub, creating the user on their first login.

        The email is updated if it changed in Cognito since the last login.

        Args:
            cognito_sub: the user's permanent id from Cognito (or LOCAL_USER_SUB).
            email: the user's email address, as Cognito reports it.

        Returns:
            int: the user_id.
        """
        # DO UPDATE rather than DO NOTHING, because DO NOTHING returns no row for a
        # user who already exists.
        user_id = self.connection.execute(
            """INSERT INTO users (cognito_sub, email) VALUES (%s, %s)
               ON CONFLICT (cognito_sub) DO UPDATE SET email = EXCLUDED.email
               RETURNING user_id""",
            (cognito_sub, email),
        ).fetchone()[0]
        logger.info("User %s logged in", user_id)
        return user_id

    def get_local_user(self):
        """Return the user_id of the local user, creating it on the first run."""
        return self.get_or_create_user(LOCAL_USER_SUB, LOCAL_USER_EMAIL)

    def needs_onboarding(self, user_id):
        """Return True until the user has made the one-time sample-or-upload choice (M46).

        DatasetManager.create_dataset() records the choice when it creates the user's
        first dataset, so deleting every dataset later does not bring the choice back.

        Args:
            user_id: the user, from get_or_create_user().

        Returns:
            bool: True if users.onboarded_at is still empty.
        """
        onboarded_at = self.connection.execute(
            "SELECT onboarded_at FROM users WHERE user_id = %s", (user_id,)
        ).fetchone()[0]
        return onboarded_at is None

"""Create, list and delete the datasets that belong to a user."""

import logging

logger = logging.getLogger(__name__)

# The values the datasets.source CHECK constraint allows.
SOURCES = ("sample", "upload")

# The name a copy of the coursework CSV gets unless the user types another.
SAMPLE_DATASET_NAME = "Sample dataset"

# Each user may keep at most this many datasets (M53); the sample copy counts too.
MAX_DATASETS = 5


class DatasetManager:
    """Keep track of each user's datasets. The rows inside a dataset are loaded by
    DatabaseManager.insert_cleaned_data() and read by BasketRepository.

    Every method takes the user_id and checks it in the SQL, so a dataset_id from
    another user's account matches nothing (M48).
    """

    def __init__(self, database):
        """Keep the DatabaseManager, whose connection is already open.

        Args:
            database: a connected DatabaseManager; its insert_cleaned_data() fills a
                new dataset.
        """
        self.database = database
        self.connection = database.connection

    def create_dataset(self, user_id, name, source):
        """Create an empty dataset for a user, if they have fewer than MAX_DATASETS.

        Creating any dataset also completes the user's onboarding (M46), in the same
        transaction, so the two cannot disagree.

        The user's row is locked (FOR UPDATE) before counting, so two requests at the
        same moment cannot both see 4 datasets and make 6 between them.

        Args:
            user_id: the owner, from AccountService.
            name: a name the user will recognise, for example "Sample dataset".
            source: "sample" (a copy of the coursework CSV) or "upload".

        Returns:
            int: the new dataset_id.

        Raises:
            ValueError: if source is not one of SOURCES, the user does not exist, or
                the user already has MAX_DATASETS datasets.
        """
        if source not in SOURCES:
            raise ValueError(f"Unknown dataset source: {source}")
        with self.connection.transaction():
            user = self.connection.execute(
                "SELECT user_id FROM users WHERE user_id = %s FOR UPDATE", (user_id,)
            ).fetchone()
            if user is None:
                raise ValueError(f"Unknown user: {user_id}")
            if self.count_datasets(user_id) >= MAX_DATASETS:
                logger.warning("User %s refused a dataset: already has %d",
                               user_id, MAX_DATASETS)
                raise ValueError(f"You already have {MAX_DATASETS} datasets, the most "
                                 "allowed. Delete one before adding another.")
            dataset_id = self.connection.execute(
                """INSERT INTO datasets (user_id, name, source) VALUES (%s, %s, %s)
                   RETURNING dataset_id""",
                (user_id, name, source),
            ).fetchone()[0]
            self.connection.execute(
                "UPDATE users SET onboarded_at = now() WHERE user_id = %s AND onboarded_at IS NULL",
                (user_id,),
            )
        logger.info("Created dataset %s (%s) for user %s", dataset_id, source, user_id)
        return dataset_id

    def add_dataset(self, user_id, name, source, cleaned):
        """Create a dataset and fill it with cleaned data, all or nothing.

        If the data cannot be stored, the new dataset is rolled back too, so the user
        is never left with an empty dataset they did not ask for.

        Args:
            user_id: the owner.
            name: the dataset's name.
            source: "sample" or "upload".
            cleaned: the DataFrame returned by DataCleaner.clean().

        Returns:
            tuple: (dataset_id, counts), counts being the rows inserted into each table.

        Raises:
            ValueError: as create_dataset(), or if cleaned has no rows.
            psycopg.IntegrityError: if the data breaks a key or constraint.
        """
        with self.connection.transaction():
            dataset_id = self.create_dataset(user_id, name, source)
            counts = self.database.insert_cleaned_data(cleaned, dataset_id)
        return dataset_id, counts

    def count_datasets(self, user_id):
        """Return how many datasets the user has."""
        return self.connection.execute(
            "SELECT COUNT(*) FROM datasets WHERE user_id = %s", (user_id,)
        ).fetchone()[0]

    def list_datasets(self, user_id):
        """Return a user's datasets, oldest first.

        Args:
            user_id: the owner.

        Returns:
            list of (dataset_id, name, source, created_at) tuples; empty if the user
            has none.
        """
        return self.connection.execute(
            """SELECT dataset_id, name, source, created_at FROM datasets
               WHERE user_id = %s
               ORDER BY created_at, dataset_id""",
            (user_id,),
        ).fetchall()

    def delete_dataset(self, user_id, dataset_id):
        """Delete one of the user's datasets with all its members, items and baskets.

        Args:
            user_id: the user asking; only their own dataset can be deleted.
            dataset_id: the dataset to delete.

        Returns:
            bool: True if it was deleted, False if the user has no such dataset.
        """
        deleted = self.connection.execute(
            "DELETE FROM datasets WHERE dataset_id = %s AND user_id = %s",
            (dataset_id, user_id),
        ).rowcount
        if deleted:
            logger.info("User %s deleted dataset %s", user_id, dataset_id)
        else:
            logger.warning("User %s tried to delete dataset %s, which is not theirs",
                           user_id, dataset_id)
        return deleted == 1

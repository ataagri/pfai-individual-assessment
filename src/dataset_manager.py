"""Create and list the datasets that belong to a user."""

import logging

logger = logging.getLogger(__name__)

# The values the datasets.source CHECK constraint allows.
SOURCES = ("sample", "upload")


class DatasetManager:
    """Keep track of each user's datasets. The rows inside a dataset are loaded by
    DatabaseManager.insert_cleaned_data() and read by BasketRepository."""

    def __init__(self, connection):
        """Keep the open connection made by DatabaseManager.connect().

        Args:
            connection: an open psycopg connection with the tables already created.
        """
        self.connection = connection

    def create_dataset(self, user_id, name, source):
        """Create an empty dataset for a user.

        Args:
            user_id: the owner, from AccountService.
            name: a name the user will recognise, for example "Sample dataset".
            source: "sample" (a copy of the coursework CSV) or "upload".

        Returns:
            int: the new dataset_id.

        Raises:
            ValueError: if source is not one of SOURCES.
        """
        if source not in SOURCES:
            raise ValueError(f"Unknown dataset source: {source}")
        dataset_id = self.connection.execute(
            "INSERT INTO datasets (user_id, name, source) VALUES (%s, %s, %s) RETURNING dataset_id",
            (user_id, name, source),
        ).fetchone()[0]
        logger.info("Created dataset %s (%s) for user %s", dataset_id, source, user_id)
        return dataset_id

    def list_datasets(self, user_id):
        """Return a user's datasets, oldest first.

        Args:
            user_id: the owner.

        Returns:
            list of (dataset_id, name, source) tuples; empty if the user has none.
        """
        return self.connection.execute(
            """SELECT dataset_id, name, source FROM datasets
               WHERE user_id = %s
               ORDER BY created_at, dataset_id""",
            (user_id,),
        ).fetchall()

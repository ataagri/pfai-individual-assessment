"""Set up the activity and error log for the whole application."""

import logging
import os

# Every class gets its logger with logging.getLogger(__name__), which gives names such as
# "src.data_loader". Those loggers are children of "src", so one handler attached here
# receives the messages from every module without passing a logger object around.
APP_LOGGER_NAME = "src"

LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"


class ActivityLogger:
    """Write user activity and errors from every module to one log file."""

    def __init__(self, log_file, level="INFO"):
        """Store the log settings; nothing is opened until setup() is called.

        Args:
            log_file: path of the log file, for example "outputs/logs/activity.log".
            level: lowest level to record, such as "INFO" or "DEBUG".
        """
        self.log_file = log_file
        self.level = level
        self.logger = logging.getLogger(APP_LOGGER_NAME)
        self.handler = None

    def setup(self):
        """Create the log folder if needed and start writing to the log file.

        Calling it a second time does nothing, so messages are never written twice.

        Returns:
            logging.Logger: the application logger.

        Raises:
            ValueError: if the level is not a known logging level name.
        """
        if self.handler is not None:
            return self.logger

        # setLevel checks the level name, so a bad value in config.json fails here
        # before any file is created.
        self.logger.setLevel(self.level)

        log_folder = os.path.dirname(self.log_file)
        if log_folder:
            os.makedirs(log_folder, exist_ok=True)

        self.handler = logging.FileHandler(self.log_file, mode="a", encoding="utf-8")
        self.handler.setFormatter(logging.Formatter(LOG_FORMAT))
        self.logger.addHandler(self.handler)
        return self.logger

    def shutdown(self):
        """Flush and close the log file. Safe to call even if setup() was not run."""
        if self.handler is None:
            return
        self.logger.removeHandler(self.handler)
        self.handler.close()
        self.handler = None

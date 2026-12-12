"""Read the application settings from config.json."""

import json

# Every setting the program relies on. Checking them once at start-up means a typo in
# config.json fails immediately with a clear message, not later deep inside a class.
REQUIRED_KEYS = (
    "raw_csv",
    "processed_csv",
    "database",
    "charts_dir",
    "exports_dir",
    "log_file",
    "log_level",
    "top_n",
)


def load_config(config_path):
    """Load the settings from a JSON file and check that none are missing.

    Args:
        config_path: path to the JSON configuration file.

    Returns:
        dict: the settings, keyed by name.

    Raises:
        FileNotFoundError: if the file does not exist.
        json.JSONDecodeError: if the file is not valid JSON (a subclass of ValueError).
        ValueError: if the file is not a JSON object or a required key is missing.
    """
    with open(config_path, encoding="utf-8") as config_file:
        config = json.load(config_file)

    if not isinstance(config, dict):
        raise ValueError("The configuration file must contain a JSON object.")

    missing_keys = [key for key in REQUIRED_KEYS if key not in config]
    if missing_keys:
        raise ValueError(f"The configuration file is missing: {missing_keys}")

    return config

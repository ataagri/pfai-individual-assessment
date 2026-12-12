# Supermarket Basket Data Management and AI-Ready Analytics System

WM9QF-15 Programming for Artificial Intelligence, individual assignment.

A command-line Python application that loads the supermarket basket dataset, cleans it,
stores it in SQLite, and provides search, CRUD, analytics, an item co-occurrence graph,
charts and CSV exports.

## Requirements

- Python 3.9 or newer (developed and tested on 3.9.6)
- Packages in `requirements.txt`: pandas and matplotlib. Everything else is the Python
  standard library (`sqlite3`, `csv`, `logging`, `unittest`, `heapq`, `collections`, `json`).

## Installation

Run these from the project folder (the one that holds `main.py`):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

On Windows, activate with `.venv\Scripts\activate` instead.

## Running

```bash
python3 main.py
```

Start the program from the project folder: it reads `config.json` from the current folder.

On the first run the database is empty, so the program loads the dataset straight away: it
reads `data/raw/Supermarket_dataset_PAI.csv`, prints a data quality report, saves the cleaned
data and fills the SQLite database. This takes about a second. Later runs open the existing
database.

## Using the menu

Type the number of an option and press Enter. A wrong choice, a word where a number is
expected, or an impossible date is asked for again; it never stops the program. Ctrl+C or
Ctrl+D leaves the program cleanly.

| Option | What it does |
|---|---|
| 1 Load or refresh the data | Reloads the CSV, cleans it and replaces the database. Asks first, because it discards baskets changed in the menu |
| 2 View records | Shows the first records in date order, up to 100 |
| 3 Search and filter records | By member number, item name, one date, or a date range |
| 4 Add, change or delete baskets | View, add or delete a basket; add or remove an item; change a date or a quantity |
| 5 Statistics | Totals, most and least purchased items, most active members, baskets per month, basket sizes |
| 6 Item combinations and "also bought" | The most common item pairs, and the items most often bought with a chosen item |
| 7 Export filtered records to CSV | Runs a search (as in option 3) and saves the result |
| 8 Save charts | Saves the three charts as PNG files |
| 0 Exit | Closes the database and the log file |

Input formats:

- **Dates** are typed as `DD-MM-YYYY`, for example `21-07-2015`. The data covers
  1 January 2014 to 30 December 2015.
- **Item names** must match a name in the dataset; capitals do not matter. For example
  `whole milk`, `brown bread`, `other vegetables`. There is no item called `bread`.
- **Member numbers** are whole numbers, for example `1808`.

## Output files

| File | Written by |
|---|---|
| `data/processed/cleaned_baskets.csv` | Option 1: the cleaned dataset |
| `data/processed/supermarket.db` | Option 1: the SQLite database |
| `outputs/charts/top_items.png`, `monthly_baskets.png`, `basket_sizes.png` | Option 8 |
| `outputs/exports/member_records.csv`, `item_records.csv`, `date_range_records.csv` | Option 7, one file per filter (a single date counts as a date range). A new export replaces the previous one |
| `outputs/logs/activity.log` | Every run: menu choices, refused input and errors |

Missing folders are created when first needed.

## Configuration

`config.json` holds every file path and two settings:

| Key | Meaning |
|---|---|
| `raw_csv`, `processed_csv`, `database` | Input dataset, cleaned dataset, SQLite file |
| `charts_dir`, `exports_dir`, `log_file` | Where charts, exports and the log are written |
| `log_level` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `top_n` | How many rows the "top" lists and the top items chart show |

The program checks every key at start-up and names any that is missing.

## Running the tests

```bash
python3 -m unittest discover -s tests -v
```

The tests use small hand-made data and in-memory databases. They never read the real
dataset or change the real database.

## Project structure

| Folder | Contents |
|---|---|
| `main.py` | Entry point: creates the objects and starts the menu |
| `src/` | Application classes, one per module |
| `tests/` | Unit tests, one file per module |
| `data/raw/` | Original dataset (never modified) |
| `data/processed/` | Cleaned dataset and SQLite database |
| `outputs/` | Charts, CSV exports and activity log |
| `docs/` | Requirements (MoSCoW) and diagrams |

## Troubleshooting

| Message | Fix |
|---|---|
| `Cannot start: config.json was not found` | Run the program from the project folder |
| `ModuleNotFoundError: No module named 'pandas'` | Activate the virtual environment and run `pip install -r requirements.txt` |
| `There is no item called '...'` | Check the spelling against the `itemDescription` column of the dataset; the program cannot list all 167 names yet |

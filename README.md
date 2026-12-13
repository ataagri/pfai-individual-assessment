# Supermarket Basket Data Management and AI-Ready Analytics System

WM9QF-15 Programming for Artificial Intelligence, individual assignment.

A command-line Python application that loads the supermarket basket dataset, cleans it,
stores it in PostgreSQL, and provides search, CRUD, analytics, an item co-occurrence graph,
charts and CSV exports. The application and its database run in Docker.

## Requirements

- Docker Desktop (or Docker Engine with the Compose plugin). Nothing else needs installing:
  the image contains Python 3.12 and the packages in `requirements.txt` (pandas,
  matplotlib and psycopg, the PostgreSQL driver). Everything else is the Python standard
  library (`csv`, `logging`, `unittest`, `heapq`, `collections`, `json`).

## Installation

Run this from the project folder (the one that holds `docker-compose.yml`):

```bash
docker compose build
```

## Running

```bash
docker compose run --rm app python main.py
```

This starts the PostgreSQL database (service `db`) if it is not running, waits until it
accepts connections, then opens the menu.

On the first run the database is empty, so the program loads the dataset straight away: it
reads `data/raw/Supermarket_dataset_PAI.csv`, prints a data quality report, saves the cleaned
data and fills the database. This takes about two seconds. Later runs open the existing data,
including any baskets changed in the menu.

The program works on one local user's dataset; there is no login in the command-line app.

To stop the database, run `docker compose down`. The data is kept in the Docker volume
`db_data`; `docker compose down -v` deletes it, and the next run loads the CSV again.

## Using the menu

Type the number of an option and press Enter. A wrong choice, a word where a number is
expected, or an impossible date is asked for again; it never stops the program. Ctrl+C or
Ctrl+D leaves the program cleanly.

| Option | What it does |
|---|---|
| 1 Load or refresh the data | Reloads the CSV, cleans it and replaces the database. Asks first, because it discards baskets changed in the menu |
| 2 View records | Shows the first records in date order, up to 100 |
| 3 Search and filter records | By member number, item name, one date, or a date range; or combined filters: any mix of member, item, start and end date, month, year, basket size (smallest, largest) and how often the item was bought (smallest, largest). Press Enter to skip a filter |
| 4 Add, change or delete baskets | View, add or delete a basket; add or remove an item; change a date or a quantity |
| 5 Statistics | Totals, most and least purchased items, most active members, baskets per month, basket sizes, average baskets per day by weekday and month, items whose share of baskets rose or fell most between two years, member segments (recency, frequency, basket size) and the members in each, items bought again by the same member |
| 6 Item graph | The most common item pairs; the items most often bought with a chosen item; the items linked to an item within a number of steps, following only links shared by at least a chosen number of baskets (breadth-first search); the most connected items, by number of linked items and by shared baskets; the pairs with the highest lift, and the items bought with a chosen item most above chance (lift), counting only pairs shared by at least a chosen number of baskets |
| 7 Export filtered records to CSV | Runs a search (as in option 3) and saves the result |
| 8 Save charts | Saves the four charts as PNG files |
| 0 Exit | Closes the database and the log file |

Input formats:

- **Dates** are typed as `DD-MM-YYYY`, for example `21-07-2015`. The data covers
  1 January 2014 to 30 December 2015.
- **Item names** must match a name in the dataset; capitals do not matter. For example
  `whole milk`, `brown bread`, `other vegetables`. There is no item called `bread`.
- **Member numbers** are whole numbers, for example `1808`.
- **Lift** says how many times more often two items are bought together than if they
  were unrelated: 1 means no link. Pairs from only a few baskets can have a very high lift
  by chance, so the lift options ask for a minimum number of shared baskets; 30 works well
  on the sample data.

## Output files

| File | Written by |
|---|---|
| `data/processed/cleaned_baskets.csv` | Option 1: the cleaned dataset |
| `outputs/charts/top_items.png`, `monthly_baskets.png`, `basket_sizes.png`, `weekday_month_heatmap.png` | Option 8 |
| `outputs/exports/member_records.csv`, `item_records.csv`, `date_range_records.csv`, `combined_filter_records.csv` | Option 7, one file per filter (a single date counts as a date range). A new export replaces the previous one |
| `outputs/logs/activity.log` | Every run: menu choices, refused input and errors |

Missing folders are created when first needed. The project folder is mounted into the
container, so these files appear in the project folder on your computer. The database itself
is in the Docker volume `db_data`, not in a file.

## Configuration

`config.json` holds every file path and two settings:

| Key | Meaning |
|---|---|
| `raw_csv`, `processed_csv` | Input dataset, cleaned dataset |
| `charts_dir`, `exports_dir`, `log_file` | Where charts, exports and the log are written |
| `log_level` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `top_n` | How many rows the "top" lists and the top items chart show |

The program checks every key at start-up and names any that is missing.

The database address is not in `config.json`, because it contains the password. It comes
from the environment variable `DATABASE_URL`, which `docker-compose.yml` sets for the local
database. The tests use a separate database, `supermarket_test`, from `TEST_DATABASE_URL`.
The password in `docker-compose.yml` protects only a database on your own computer, which
accepts connections from this computer only.

## Running the tests

```bash
docker compose run --rm app python -m unittest discover -s tests -v
```

The tests use small hand-made data. Database tests run in the separate `supermarket_test`
database: each test creates the tables inside a transaction and rolls it back, so the tests
start empty and never change the application's data. Run outside Docker, without
`TEST_DATABASE_URL`, the database tests are skipped and say so.

## Project structure

| Folder | Contents |
|---|---|
| `main.py` | Entry point: creates the objects and starts the menu |
| `Dockerfile`, `docker-compose.yml` | The application image, and the `app` and `db` services |
| `db/init/` | SQL run once when the database volume is created (makes the test database) |
| `src/` | Application classes, one per module |
| `tests/` | Unit tests, one file per module |
| `data/raw/` | Original dataset (never modified) |
| `data/processed/` | Cleaned dataset |
| `outputs/` | Charts, CSV exports and activity log |
| `docs/` | Requirements (MoSCoW) and diagrams |

## Troubleshooting

| Message | Fix |
|---|---|
| `Cannot start: config.json was not found` | Run the program from the project folder |
| `Cannot connect to the Docker daemon` | Start Docker Desktop and try again |
| `Bind for 127.0.0.1:5432 failed: port is already allocated` | Another PostgreSQL uses port 5432. Stop it, or change the first `5432` under `ports` in `docker-compose.yml` |
| `Cannot start: the DATABASE_URL environment variable is not set` | Start the program with `docker compose run`, which sets it |
| `Cannot start: the database could not be reached` | Run `docker compose up -d db`, wait a few seconds, then try again |
| `ModuleNotFoundError` after `requirements.txt` changed | Rebuild the image with `docker compose build` |
| `There is no item called '...'` | Check the spelling against the `itemDescription` column of the dataset; the program cannot list all 167 names yet |

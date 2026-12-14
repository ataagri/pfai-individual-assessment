# Supermarket Basket Data Management and AI-Ready Analytics System

WM9QF-15 Programming for Artificial Intelligence, individual assignment.

A Python application that loads the supermarket basket dataset, cleans it, stores it in
PostgreSQL, and provides search, CRUD, analytics, an item co-occurrence graph, charts and
CSV exports. It has two front ends on the same classes: a Streamlit web app and a
command-line menu. The application and its database run in Docker.

**Live app: <https://13.41.39.158.sslip.io>.** Choose *Log in or sign up*, register with any
email address and enter the code Cognito sends, then choose *Start with the sample
dataset*. Each account works on its own copy of the data.

## Requirements

- Docker Desktop (or Docker Engine with the Compose plugin). Nothing else needs installing:
  the image contains Python 3.12 and the packages in `requirements.txt` (pandas,
  matplotlib, psycopg, the PostgreSQL driver, and Streamlit for the web app). Everything else is the Python standard
  library (`csv`, `logging`, `unittest`, `heapq`, `collections`, `json`).

## Installation

Run this from the project folder (the one that holds `docker-compose.yml`):

```bash
docker compose build
```

## Running

Web app:

```bash
docker compose up
```

Then open http://localhost:8501 in a browser. `Ctrl+C` in the terminal stops it.

Command-line menu:

```bash
docker compose run --rm app python main.py
```

Both start the PostgreSQL database (service `db`) if it is not running and wait until it
accepts connections. They can run at the same time.

On the first run the database is empty. The menu loads the dataset straight away; the web
app shows a **Welcome** page that asks, once, whether to start with the sample dataset or
your own CSV file. Either way the program reads the file, checks its quality, cleans it and
fills the database, which takes about two seconds for the coursework CSV
(`data/raw/Supermarket_dataset_PAI.csv`). Later runs open the existing data, including any
baskets changed in either front end.

Run locally, there is no login: both front ends work as one local user, because
`docker-compose.yml` sets `ALLOW_LOCAL_USER=1`. The menu always uses that user's oldest
dataset; the web app can switch between all of them.

### Logging in with Cognito

With a `.streamlit/secrets.toml` that has an `[auth]` section, the web app asks everyone to
log in first. Copy `.streamlit/secrets.toml.example` and fill in the user pool's values
(`deploy/README.md` lists the user pool settings). Cognito's own pages handle sign-up, the
email code, login and password reset; anyone with an email address can sign up. `secrets.toml` holds secrets and is never committed. Without it,
and without `ALLOW_LOCAL_USER=1`, the web app refuses to start.

The deployed app runs on one Amazon Lightsail instance with HTTPS; `deploy/README.md`
explains how it is set up and how to deploy a new version.

To stop the database, run `docker compose down`. The data is kept in the Docker volume
`db_data`; `docker compose down -v` deletes it, and the next run loads the CSV again.

## Using the web app

The app opens on the **Overview**. Choose another page in the sidebar; pages with several
views show them as tabs. The **Dataset** box in the sidebar switches between your datasets.
While the open dataset is empty, only the **Datasets** page is offered.

| Section | Page | What it does |
|---|---|---|
| | Overview | Totals, baskets per month, the most purchased items, member segments and the pairs bought together most above chance |
| Explore | Records | Every filter of the menu's combined search in one form: member, item, start and end date, month, year, basket size (smallest, largest), purchases of the item (smallest, largest). Leave a filter empty to switch it off; with none, every record is shown |
| Explore | Charts | The four charts, one per tab: hover for exact values, zoom with the slider, download as PNG |
| Analyse | Items | Most and least purchased items, items rising or falling between two years, items bought again |
| Analyse | Members | Most active members, member segments and their rules, the members in one segment |
| Analyse | Activity | Baskets per month, average baskets by weekday and month, basket sizes |
| Analyse | Item graph | Item pairs and "also bought", ranked by shared baskets or by lift; items within N steps; the most connected items |
| Manage | Baskets | Find a basket by its id and add or remove an item, change its date or a quantity, or delete it; add a new basket |
| Manage | Datasets | The open dataset's totals, and reloading a sample copy (asks for a tick first, because it discards changed baskets); the list of your datasets and deleting one (asks for a tick); adding a dataset from the sample or a CSV upload |

Every result is a table without a row limit. **Sort by** sorts the whole result by any
column, ascending or descending; **Rows per page** and the page buttons step through it;
**Download CSV** saves the whole sorted result. (The download icon on the table itself
saves only the rows on screen.) Tables show dates as DD-MM-YYYY, counts with thousands
separators and percentages with a % sign; the CSV keeps the plain values. Items are chosen
from a list of the dataset's items, and dates with a date picker, so nothing has to be
typed exactly.

Each user keeps at most 5 datasets, counting the sample copy. An uploaded CSV needs the
columns `Member_number` (whole numbers), `Date` (DD-MM-YYYY) and `itemDescription`, like the
coursework file; other columns are ignored, and files over 5 MB are refused. It is checked
and cleaned like the coursework file, and a file that cannot be used is refused with the
reason. The uploaded file itself is not kept.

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
| `outputs/logs/activity.log` | Every run of either front end: actions, refused input and errors |

The web app writes no chart or export files: its charts and tables are downloaded through
the browser instead. Missing folders are created when first needed. The project folder is mounted into the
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
| `main.py` | Entry point of the menu: creates the objects and starts it |
| `streamlit_app.py` | Entry point of the web app: one database connection per browser session |
| `.streamlit/config.toml` | Streamlit settings (no secrets) |
| `.streamlit/secrets.toml.example` | The Cognito login settings to copy into `secrets.toml` (placeholders only) |
| `deploy/` | Deployment to one Lightsail instance: production Compose file, Caddy (HTTPS), scripts, notes |
| `Dockerfile`, `docker-compose.yml` | The application image, and the `app` and `db` services |
| `db/init/` | SQL run once when the database volume is created (makes the test database) |
| `src/` | Application classes, one per module |
| `tests/` | Unit tests, one file per module |
| `data/raw/` | Original dataset (never modified) |
| `data/processed/` | Cleaned dataset |
| `outputs/` | Charts, CSV exports and activity log |
| `docs/` | Requirements (MoSCoW); `docs/diagrams/` holds the architecture, ER, flow and AWS diagrams (Graphviz sources and PNGs; `sh docs/diagrams/build.sh` redraws them) |

## Troubleshooting

| Message | Fix |
|---|---|
| `Cannot start: config.json was not found` | Run the program from the project folder |
| `Cannot connect to the Docker daemon` | Start Docker Desktop and try again |
| `Cannot start: no login is configured` | Run with `docker compose up --build` (sets `ALLOW_LOCAL_USER=1`), or add `.streamlit/secrets.toml` |
| `Bind for 127.0.0.1:5432 failed: port is already allocated` | Another PostgreSQL uses port 5432. Stop it, or change the first `5432` under `ports` in `docker-compose.yml` |
| `Bind for 127.0.0.1:8501 failed: port is already allocated` | Another Streamlit app uses port 8501. Stop it, or change the first `8501` under `ports` in `docker-compose.yml` and open that port instead |
| Web app: `The connection to the database was lost` | The database restarted. Reload the browser page |
| `Cannot start: the DATABASE_URL environment variable is not set` | Start the program with `docker compose run`, which sets it |
| `Cannot start: the database could not be reached` | Run `docker compose up -d db`, wait a few seconds, then try again |
| `ModuleNotFoundError` after `requirements.txt` changed | Rebuild the image with `docker compose build` |
| `There is no item called '...'` (menu) | Check the spelling against the `itemDescription` column of the dataset, or pick the item from the list in the web app |

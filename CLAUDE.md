# Supermarket Basket Data Management and AI-Ready Analytics System

Individual coursework for WM9QF-15 Programming for Artificial Intelligence (70% of the module).
A Python application that loads, cleans, stores, queries, analyses, visualises and exports
the supermarket basket dataset. The full brief is in `course_materials/`.

**Phase 1 (done):** command-line app on SQLite. **Phase 2 (agreed 2026-12-13, in progress):**
PostgreSQL, Docker, a Streamlit app alongside the CLI, Cognito sign-up and login, per-user
datasets, deployment to Amazon Lightsail. Sections below marked *phase 2 target* describe
where the code is going, not where it is; until session 11 is done the code is still SQLite.

## The three rules that matter most

1. **Keep it simple.** Write code a student can explain line by line. If a simpler way
   satisfies the brief, use it. (KISS and YAGNI from the Week 2 design lecture.)
2. **Follow MoSCoW.** Work from `docs/requirements_moscow.md`. Finish and test every
   **Must** before starting a **Should**; every Should before a **Could**. Never build a
   **Won't**. If a new idea comes up, add it to that file with a priority first.
3. **No string manipulation.** Never build SQL, identifiers or program logic by joining,
   slicing, formatting or replacing strings. Details below.

## No string manipulation

- **SQL**: every value goes in through a placeholder: `?` with sqlite3 (phase 1), `%s` or
  `%(name)s` with psycopg (phase 2). Never use f-strings, `+`, `%` or `.format()` to build
  a query, not even for a table or column name. (Week 3 SQL lecture: "Dynamic queries must
  NEVER be created by manipulating strings." The marker checks for SQL injection.)
  ```python
  cursor.execute("SELECT * FROM baskets WHERE dataset_id = %s AND member_id = %s",
                 (dataset_id, member_id))
  ```
  psycopg's `%s` is **not** Python's `%` operator: the values go in the separate tuple and
  the driver sends them apart from the SQL. Never write `"... %s" % value`.
  Write each query as one fixed string.
- **Optional and combined filters**: one fixed query in which each filter switches itself
  off when its value is `None`. The `CAST` is needed because PostgreSQL cannot guess the type
  of a `NULL` parameter.
  ```sql
  WHERE b.dataset_id = %(dataset_id)s
    AND (CAST(%(member_id)s AS INTEGER) IS NULL OR b.member_id = %(member_id)s)
    AND (CAST(%(start_date)s AS DATE) IS NULL OR b.basket_date >= %(start_date)s)
  ```
- **Sorting and paging**: a column name cannot be a parameter, so SQL filters, pandas
  `sort_values` sorts the result, and a page is a row slice of that DataFrame (`iloc`).
  Never put a user's choice into `ORDER BY`.
- **Basket identifier**: do not glue member and date into a text key like `"1808_2015-07-21"`.
  Use an integer `basket_id` (SQLite `INTEGER PRIMARY KEY`) with `UNIQUE(member_id,
  basket_date)`, or pandas `groupby(["Member_number", "Date"]).ngroup()`.
- **Dates**: convert once with `pd.to_datetime(..., format="%d-%m-%Y")`. Filter by comparing
  date values, never by slicing date text.
- **Item names**: the only allowed text cleaning is in `DataCleaner`, one call:
  `.str.strip().str.lower()`, to detect inconsistent item names. Nowhere else.
- **Sign-up email domain**: the one other exception. The Cognito pre sign-up Lambda checks
  that the address ends in an allowed Warwick domain, listed in a fixed tuple. Cognito then
  verifies the address with a code, which proves the user owns it. The app itself never
  checks emails; it identifies a user by Cognito's `sub`.
- f-strings are fine **only** for messages printed to the user and for log messages.

## Dataset facts (checked 2026-12-11)

`data/raw/Supermarket_dataset_PAI.csv`, read-only, never modify it.

- Columns: `Member_number`, `Date` (format `DD-MM-YYYY`), `itemDescription`
- 38,765 rows; 3,898 members; 167 items; 14,963 baskets (member + date)
- Dates from 2014-01-01 to 2015-12-30; no missing values; no invalid dates
- 759 exact duplicate rows (same member, date, item)
- Item names: 167 before and after strip/lower, so no two spellings merge. But 4 names
  (823 rows) do change: `'cream cheese '`, `'roll products '` (trailing space),
  `'UHT-milk'`, `'Instant food products'` (capitals). Checked 2026-12-12.
- No price, revenue, branch or customer data: analyse behaviour, not sales

**Duplicate decision:** a repeated member-date-item row is treated as the member buying that
item more than once. Keep it as a `quantity` count in `basket_items`, do not delete it. The
report explains this choice.

## Tech stack (do not add more)

- Python 3, standard library first: `csv`, `logging`, `unittest`, `heapq`, `collections`,
  `datetime`, `json`, `os`, `statistics` (`sqlite3` until session 11)
- Third party, listed in `requirements.txt`: `pandas` (loading and cleaning), `matplotlib`
  (charts), and from phase 2 `psycopg[binary]` (PostgreSQL driver, version 3), `streamlit`
  (web app) and `Authlib` (needed by Streamlit's `st.login()`)
- Services: PostgreSQL in Docker locally, Amazon Cognito for sign-up and login, Amazon
  Lightsail container service and managed PostgreSQL in production
- No SQLAlchemy, NetworkX, other web or GUI frameworks, or ML libraries.

## Folder structure

```
CLAUDE.md                  these instructions
README.md                  install and run instructions (deliverable)
requirements.txt           third-party packages (see Tech stack)
main.py                    entry point: builds the objects, starts the command-line menu
streamlit_app.py           entry point for the Streamlit app (phase 2)
config.json                file paths and settings, never secrets (extension feature)
Dockerfile                 one image for the app, the CLI and the tests (phase 2)
docker-compose.yml         services app and db for local runs and tests (phase 2)
.streamlit/secrets.toml    Cognito client settings; gitignored, never committed (phase 2)
deploy/                    pre sign-up Lambda and Lightsail deployment notes (phase 2)
src/                       one class per module (see table below)
tests/                     unittest tests, test_<module>.py
data/raw/                  original CSV, never edited
data/processed/            cleaned CSV and supermarket.db
outputs/charts/            PNG charts
outputs/exports/           CSV exports of filtered data and reports
outputs/logs/              activity log
report/                    reflective report drafts, ai_usage_log.md
report/notes/              per-section report notes, bug log, appendix (filled while building)
report/screenshots/        screenshots of the system running
docs/                      requirements_moscow.md, diagrams
course_materials/          brief, rubric, lecture slides, read-only
```

## Planned classes (one per file in `src/`)

| Module | Class | Responsibility |
|---|---|---|
| `data_loader.py` | `DataLoader` | Read the CSV, check the required columns exist |
| `data_cleaner.py` | `DataCleaner` | Missing values, duplicates, dates, item names, basket id |
| `database_manager.py` | `DatabaseManager` | Connect, create tables and indexes, insert cleaned data |
| `basket_repository.py` | `BasketRepository` | All SQL queries: search, filters, CRUD, summaries |
| `basket_analytics.py` | `BasketAnalytics` | Statistics and insights built on the repository |
| `item_graph.py` | `ItemGraph` | The advanced data structure and its algorithms |
| `visualisation_service.py` | `VisualisationService` | matplotlib charts saved to `outputs/charts/` |
| `report_exporter.py` | `ReportExporter` | Write CSV files to `outputs/exports/` |
| `config_loader.py` | `load_config()` (function) | Read `config.json`, check required keys exist |
| `activity_logger.py` | `ActivityLogger` | Set up `logging` to `outputs/logs/activity.log` |
| `user_interface.py` | `UserInterface` | Command-line menu, input validation |
| `dataset_manager.py` | `DatasetManager` | *Phase 2:* create a dataset from the sample or an upload, list a user's datasets |
| `account_service.py` | `AccountService` | *Phase 2:* find or create the user row from Cognito's `sub`, record onboarding |
| `web_interface.py` | `WebInterface` | *Phase 2:* Streamlit pages, filters, paging, sorting, forms |

`main.py` and `streamlit_app.py` create these objects and pass them into each other
(composition). Both front ends call the same repository and analytics classes; neither
contains SQL or analysis code. Change this table if the design changes, so it always matches
the code.

## Database schema, phase 2 target (PostgreSQL)

Every data table belongs to a dataset, and a dataset belongs to a user. Member numbers and
item names are only unique inside one dataset.

```
users(user_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      cognito_sub TEXT UNIQUE NOT NULL, email TEXT NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(), onboarded_at TIMESTAMPTZ)
datasets(dataset_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
         user_id BIGINT NOT NULL REFERENCES users ON DELETE CASCADE,
         name TEXT NOT NULL, source TEXT NOT NULL CHECK (source IN ('sample', 'upload')),
         created_at TIMESTAMPTZ NOT NULL DEFAULT now())
members(dataset_id BIGINT NOT NULL REFERENCES datasets ON DELETE CASCADE,
        member_id INTEGER NOT NULL, PRIMARY KEY (dataset_id, member_id))
items(item_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      dataset_id BIGINT NOT NULL REFERENCES datasets ON DELETE CASCADE,
      item_name TEXT NOT NULL, UNIQUE (dataset_id, item_name))
baskets(basket_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        dataset_id BIGINT NOT NULL, member_id INTEGER NOT NULL, basket_date DATE NOT NULL,
        FOREIGN KEY (dataset_id, member_id) REFERENCES members ON DELETE CASCADE,
        UNIQUE (dataset_id, member_id, basket_date))
basket_items(basket_item_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
             basket_id BIGINT NOT NULL REFERENCES baskets ON DELETE CASCADE,
             item_id BIGINT NOT NULL REFERENCES items,
             quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
             UNIQUE (basket_id, item_id))
```
Index `idx_baskets_dataset_date` on `baskets(dataset_id, basket_date)` and
`idx_basket_items_item` on `basket_items(item_id)`; `UNIQUE(dataset_id, member_id,
basket_date)` serves member searches. Re-check all three with `EXPLAIN` in session 11.

- **Every query filters by `dataset_id`**, and every query that takes a `basket_id` from the
  user also checks the basket's `dataset_id`, so a guessed id from another user's dataset
  matches nothing. `basket_items` has no `dataset_id` of its own; reach it through `baskets`.
- `onboarded_at` is `NULL` until the user makes the one-time sample-or-upload choice
  (M46). The choice is shown only while it is `NULL`.
- Dates are real `DATE` values; psycopg converts to and from `datetime.date`.
- Foreign keys are always enforced in PostgreSQL; no `PRAGMA` is needed.

## Database schema, phase 1 (SQLite, `data/processed/supermarket.db`)

```
members(member_id INTEGER PRIMARY KEY)
items(item_id INTEGER PRIMARY KEY, item_name TEXT UNIQUE NOT NULL)
baskets(basket_id INTEGER PRIMARY KEY, member_id INTEGER NOT NULL REFERENCES members,
        basket_date TEXT NOT NULL, UNIQUE(member_id, basket_date))
basket_items(basket_item_id INTEGER PRIMARY KEY, basket_id INTEGER NOT NULL REFERENCES baskets,
             item_id INTEGER NOT NULL REFERENCES items, quantity INTEGER NOT NULL DEFAULT 1,
             UNIQUE(basket_id, item_id))
```
Indexes `idx_baskets_date` on `baskets(basket_date)` and `idx_basket_items_item` on
`basket_items(item_id)`. No separate `baskets(member_id)` index: the automatic index from
`UNIQUE(member_id, basket_date)` already serves member searches (checked with
`EXPLAIN QUERY PLAN`, 2026-12-12). `UNIQUE(basket_id, item_id)` keeps one row per item per
basket, so a repeat purchase is always a `quantity`, and indexes basket lookups.
Run `PRAGMA foreign_keys = ON` on every connection. Store dates as ISO `YYYY-MM-DD` text,
produced by pandas or `date.isoformat()`, so they sort and compare correctly.

## Data structure and algorithm

Chosen: **item co-occurrence graph** (brief Option A), because it also answers two required
insights, "common item combinations" and "customers who bought this also bought".

- Nodes are items. An edge joins two items bought in the same basket. The edge weight is the
  number of baskets containing both.
- Stored as an adjacency list: a dict mapping each item to a dict of neighbour to weight,
  inside the `ItemGraph` class with methods (not a bare dict passed around).
- Algorithms: `top_related(item, k)` ranks neighbours with `heapq.nlargest` (done);
  `breadth_first_search(start_item, max_depth)` uses a queue (`collections.deque`), as in
  the Week 2 and Week 3 traversal lectures (M39); `most_connected(k)` ranks items by degree
  and by weighted degree with `heapq.nlargest` (M40).
- Support, confidence and lift (M41) are computed from edge weights and item basket counts,
  so "also bought" can rank by lift instead of raw count.
- Every algorithm method states its Big-O in the docstring, for example
  `O(d log k)` where d is the item's number of neighbours.

## How to write the code

- **OOP, simply**: one class, one job (SRP). Prefer composition (pass objects into
  `__init__`) over inheritance. No abstract base classes, metaclasses, decorators (apart from
  `@staticmethod` when needed), design-pattern frameworks, async or threading.
- **Names**: `snake_case` for functions and variables, `PascalCase` for classes, short and
  descriptive (`member_id`, not `m`).
- **Docstrings** on every class and public method: what it does, its parameters, what it
  returns.
- **Short methods**: if a method does two things, split it.
- **Files**: always `with open(...)`. Database connections: open once in `DatabaseManager`,
  close on exit. In Streamlit, one connection per browser session (kept in
  `st.session_state`), because one connection must not be shared by concurrent users.
- **Secrets**: the database URL comes from the `DATABASE_URL` environment variable and the
  Cognito settings from `.streamlit/secrets.toml`. Never in `config.json`, code, logs or git.
- **Errors**: catch the specific exception you can handle (`FileNotFoundError`,
  `ValueError`, `sqlite3.IntegrityError`), keep `try` blocks small, log it, show the user a
  clear message. Never `except: pass`. Invalid menu input must never crash the program.
- **Paths**: read them from `config.json`; no hard-coded paths scattered in classes.
- **Comments** explain *why*, not *what*.
- Simple list comprehensions are fine; avoid nested comprehensions and long one-liners.

## Testing

- `unittest` only (the Week 3 testing lecture). One file per module: `tests/test_<module>.py`.
- Test with small hand-made DataFrames, never the real CSV or the real database.
- Database tests: phase 1 uses an in-memory SQLite database (`sqlite3.connect(":memory:")`).
  From session 11 they use the test PostgreSQL database from `TEST_DATABASE_URL`; each test
  creates its tables inside a transaction and `tearDown` rolls it back, so every test starts
  empty. `DataCleaner`, `ItemGraph` and other non-database tests need no database.
- Cover the normal case, edge cases (empty input, one row, unknown member or item, invalid
  date) and the failure case (the right exception is raised).
- **Isolation (M48)**: every repository query has a test that puts data in two users'
  datasets and checks that one user's call never returns or changes the other's rows.
- Run all tests from the project root:
  ```bash
  python3 -m unittest discover -s tests -v
  ```
  From session 11, inside Docker:
  ```bash
  docker compose run --rm app python -m unittest discover -s tests -v
  ```
- A Must feature is done only when its tests pass and its report notes are written.

## Running the app

Phase 1:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 main.py
```

Phase 2 target (Streamlit on http://localhost:8501, CLI in the same image):
```bash
docker compose up --build
docker compose run --rm app python main.py
```

## Users, datasets and deployment (phase 2 target)

- **Login**: Streamlit `st.login()` against an Amazon Cognito user pool (OIDC). Cognito's
  hosted pages do sign-up, email verification, login and password reset; the app never
  handles passwords. A pre sign-up Lambda allows only `@warwick.ac.uk` and
  `@live.warwick.ac.uk`. Warwick's own SSO is out of scope (W7).
- **Onboarding (M46)**: right after the first login, and only then, the user picks "Start
  with the sample dataset" (their own copy of the coursework CSV, so CRUD never touches
  anyone else's data) or "Start with your own dataset" (upload). The choice is shown while
  `users.onboarded_at` is `NULL`, and set once a dataset is created.
- **Uploads**: the CSV must have the three coursework columns; `DataLoader` checks it,
  `DataCleaner` cleans it, then it is inserted as a new dataset. The file itself is not kept.
- **Local mode**: the CLI, the tests and a marker running Docker locally use one local user
  and need no Cognito settings.
- **Deployment**: Lightsail container service, Micro power, **one node** (Streamlit keeps
  each session in one process), plus a Lightsail managed PostgreSQL database. HTTPS comes
  from the container service. Use the student's own AWS account only; print the account and
  profile before any AWS command.

## Git and commits

- **Never run git commands that change the repository**: no `git add`, `git commit`,
  `git push`, `git branch`, `git checkout`, `git merge`, `git reset` or `git stash`. The
  student commits everything manually. Reading with `git status`, `git diff` and `git log`
  is fine.
- At the end of a piece of work, suggest **one short commit message**, a single line under
  60 characters in the imperative, for example `Add DataLoader with column validation`.
  No body, no extra lines.

## Report and academic integrity

- Reflective report: maximum 2,800 words (+10% tolerance). Ten sections set by the brief;
  drafts live in `report/`. Write the prose at the end, from the notes below; keep each
  section within its budget in `report/notes/README.md`.
- **Fill the report notes while developing, not afterwards.** `report/notes/` has one file
  per report section. When a feature is finished and its tests pass, add short bullets to
  the matching section (decision, why, alternative rejected) and list its evidence, and
  tick any point it covers. A feature is not done until its notes are written.
  - Log every bug in `report/notes/07_testing_and_debugging.md` when it is found: what
    happened, the cause, the fix, the test added.
  - Long material (full schema, SQL listings, test case table) goes in
    `report/notes/appendix.md`; appendices are outside the word count, tables in the main
    text are not.
- The brief allows AI collaboration, but the student must critically evaluate, modify and
  disclose it. After writing or substantially changing code or text, add one line to
  `report/ai_usage_log.md`: date, what was done, which files. The student reviews every
  change before keeping it.
- When you write code, explain the key decisions briefly so the student can defend them.
- Collect evidence as you go: screenshots in `report/screenshots/`, example SQL queries with
  output, charts, test runs.

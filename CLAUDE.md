# Supermarket Basket Data Management and AI-Ready Analytics System

Individual coursework for WM9QF-15 Programming for Artificial Intelligence (70% of the module).
A Python application that loads, cleans, stores, queries, analyses, visualises and exports
the supermarket basket dataset. The full brief is in `course_materials/`.

**Phase 1 (done):** command-line app on SQLite. **Phase 2 (agreed 2026-12-13, in progress):**
PostgreSQL, Docker, a Streamlit app alongside the CLI, Cognito sign-up and login, per-user
datasets, deployment to Amazon Lightsail. Sections below marked *phase 2 target* describe
where the code is going, not where it is. Since session 11 (2026-12-13) the database is
PostgreSQL, run with Docker; since session 14 the Streamlit app runs alongside the CLI; since
session 15 it has the Cognito login, onboarding, uploads and up to 5 datasets per user;
since session 16 it is deployed on one Lightsail instance.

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
  Use an integer `basket_id` (an identity column) with `UNIQUE(dataset_id, member_id,
  basket_date)`, or pandas `groupby(["Member_number", "Date"]).ngroup()`. To match rows to
  database ids, key a dict by the `(member_id, basket_date)` tuple.
- **Dates**: convert once with `pd.to_datetime(..., format="%d-%m-%Y")`. Filter by comparing
  date values, never by slicing date text.
- **Item names**: the only allowed text cleaning is in `DataCleaner`, one call:
  `.str.strip().str.lower()`, to detect inconsistent item names. Nowhere else. In SQL a
  typed name is compared as `item_name = lower(%s)` (stored names are already lower case);
  this replaces SQLite's `COLLATE NOCASE`, changes how the value is compared, not the SQL
  text, and still uses the `UNIQUE (dataset_id, item_name)` index.
- **Emails**: the app never checks or changes an email; it identifies a user by
  Cognito's `sub`. Anyone may sign up; Cognito verifies the address with a code.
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
  `datetime`, `json`, `os`, `statistics`
- Third party, listed in `requirements.txt`: `pandas` (loading and cleaning), `matplotlib`
  (charts), and from phase 2 `psycopg[binary]` (PostgreSQL driver, version 3) and
  `streamlit[auth]` (web app; the `auth` extra installs Authlib and httpx, which
  `st.login()` needs; our code imports neither)
- Services: PostgreSQL in Docker locally, Amazon Cognito for sign-up and login, one Amazon
  Lightsail instance running the same containers plus Caddy (HTTPS) in production
- Interactive web charts (S6, session 16b): Apache ECharts through `st.echarts_chart`,
  which ships inside Streamlit, so no extra package. Plotly was approved first and
  dropped for this reason. matplotlib stays for PNG files, the CLI and the report.
- No SQLAlchemy, NetworkX, other web or GUI frameworks, or ML libraries.

## Folder structure

```
CLAUDE.md                  these instructions
README.md                  install and run instructions (deliverable)
requirements.txt           third-party packages (see Tech stack)
main.py                    entry point: builds the objects, starts the command-line menu
streamlit_app.py           entry point for the Streamlit app (phase 2)
config.json                file paths and settings, never secrets (extension feature)
Dockerfile                 one image for the app, the CLI and the tests
docker-compose.yml         services app and db for local runs and tests
db/init/                   SQL run once when the db volume is new: creates the test database
.streamlit/config.toml     Streamlit settings, no secrets (headless, no usage statistics)
.streamlit/secrets.toml    Cognito client settings; gitignored, never committed
.streamlit/secrets.toml.example  the same keys with placeholders, committed
deploy/                    production compose.yml, Caddyfile, deploy.sh, create_server_secrets.sh, README.md
src/                       one class per module (see table below)
tests/                     unittest tests, test_<module>.py; postgres_test_case.py base class
data/raw/                  original CSV, never edited
data/processed/            cleaned CSV
outputs/charts/            PNG charts
outputs/exports/           CSV exports of filtered data and reports
outputs/logs/              activity log
report/                    reflective report drafts, ai_usage_log.md
report/latex/              the report in LaTeX (report.tex, figures/), the version to edit since session 17
report/notes/              per-section report notes, bug log, appendix (filled while building)
report/screenshots/        screenshots of the system running
docs/                      requirements_moscow.md
docs/diagrams/             Graphviz .dot sources and PNGs; build.sh also writes report/latex/figures/diagram_*.pdf
course_materials/          brief, rubric, lecture slides, read-only
```

## Planned classes (one per file in `src/`)

| Module | Class | Responsibility |
|---|---|---|
| `data_loader.py` | `DataLoader` | Read the CSV, check the required columns exist |
| `data_cleaner.py` | `DataCleaner` | Missing values, duplicates, dates, item names, basket id |
| `database_manager.py` | `DatabaseManager` | Connect, create tables and indexes, load cleaned data into a dataset |
| `basket_repository.py` | `BasketRepository` | All SQL queries on one dataset: search, filters, CRUD, summaries |
| `basket_analytics.py` | `BasketAnalytics` | Statistics and insights built on the repository |
| `item_graph.py` | `ItemGraph` | The advanced data structure and its algorithms |
| `visualisation_service.py` | `VisualisationService` | matplotlib charts saved to `outputs/charts/` |
| `interactive_charts.py` | `InteractiveCharts` | ECharts option dicts for the web app's interactive charts (S6) |
| `report_exporter.py` | `ReportExporter` | Write CSV files to `outputs/exports/` |
| `config_loader.py` | `load_config()` (function) | Read `config.json`, check required keys exist |
| `activity_logger.py` | `ActivityLogger` | Set up `logging` to `outputs/logs/activity.log` |
| `user_interface.py` | `UserInterface` | Command-line menu, input validation |
| `dataset_manager.py` | `DatasetManager` | Create (at most 5 per user; the first completes onboarding), fill, list and delete a user's datasets |
| `account_service.py` | `AccountService` | Find or create the user row from Cognito's `sub` (or the local user); say whether onboarding is still needed |
| `web_interface.py` | `WebInterface` | Streamlit pages, welcome page, dataset switcher, filters, paging, sorting, forms, uploads, CSV and PNG downloads |

`main.py` and `streamlit_app.py` create these objects and pass them into each other
(composition). `streamlit_app.py` builds one set per logged-in user (`build_user`) and
gives `WebInterface` a function that builds one set per dataset (`main.build_services`). Both front ends call the same repository and analytics classes; neither
contains SQL or analysis code. Change this table if the design changes, so it always matches
the code.

## Database schema (PostgreSQL, since session 11)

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
             item_id BIGINT NOT NULL REFERENCES items ON DELETE CASCADE,
             quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
             UNIQUE (basket_id, item_id))
```
Index `idx_baskets_dataset_date` on `baskets(dataset_id, basket_date)` and
`idx_basket_items_item` on `basket_items(item_id)`; `UNIQUE(dataset_id, member_id,
basket_date)` serves member searches. Checked with `EXPLAIN ANALYZE` on the real data
(2026-12-13): all three are used. The 167-row `items` table is read with a sequential scan
by the planner's choice (one 16 kB page); its UNIQUE index is usable.
`basket_items.item_id` cascades because deleting a dataset reaches `basket_items` through
`items` as well as `baskets`; without it the delete is refused (found by a test).

- **Every query filters by `dataset_id`**, and every query that takes a `basket_id` from the
  user also checks the basket's `dataset_id`, so a guessed id from another user's dataset
  matches nothing. `basket_items` has no `dataset_id` of its own; reach it through `baskets`.
- `onboarded_at` is `NULL` until the user makes the one-time sample-or-upload choice
  (M46). The choice is shown only while it is `NULL`. `DatasetManager.create_dataset`
  sets it in the transaction that creates the user's first dataset.
- At most 5 datasets per user (M53), checked in `create_dataset` after locking the
  user's row with `SELECT ... FOR UPDATE`, so two requests cannot both pass the count.
  `add_dataset` creates and fills a dataset in one transaction.
- Dates are real `DATE` values; psycopg converts to and from `datetime.date`. Format a
  date with `.isoformat()` before a format spec: `f"{day:<11}"` is read as `strftime`.
- Foreign keys are always enforced in PostgreSQL; no `PRAGMA` is needed.
- The connection runs in **autocommit** mode and changes are grouped with
  `with connection.transaction():`. Without autocommit the first SELECT opens a
  transaction that is never committed, and later changes are lost.
- Identity ids have gaps (a refused insert uses up a number); never assume the next id.
- The CLI uses the local user (`AccountService.get_local_user()`) and its first dataset,
  created empty on the first run and filled from the CSV (`main.find_local_dataset`).
- `member_id` and `quantity` are `INTEGER`: the menu caps typed numbers
  (`LARGEST_ID`, `LARGEST_QUANTITY`), because an out-of-range value raises
  `NumericValueOutOfRange`, which is not a `ValueError`.

## Database schema, phase 1 (SQLite, replaced in session 11)

Four tables without users or datasets, dates as ISO text. The full DDL and its `EXPLAIN
QUERY PLAN` results are kept in `report/notes/appendix.md` (Appendix A and B) for the report.

## Data structure and algorithm

Chosen: **item co-occurrence graph** (brief Option A), because it also answers two required
insights, "common item combinations" and "customers who bought this also bought".

- Nodes are items. An edge joins two items bought in the same basket. The edge weight is the
  number of baskets containing both.
- Stored as an adjacency list: a dict mapping each item to a dict of neighbour to weight,
  inside the `ItemGraph` class with methods (not a bare dict passed around).
- Algorithms (all done): `top_related(item, k)` and `top_pairs(k)` rank with
  `heapq.nlargest`; `breadth_first_search(start_item, max_depth, min_shared=1)` uses a
  queue (`collections.deque`), as in the Week 2 and Week 3 traversal lectures (M39), and
  follows only edges shared by at least `min_shared` baskets, because without it every
  item reaches all others within 3 steps; `most_connected(k, weighted=False)` ranks items
  by degree or weighted degree with `heapq.nlargest` (M40).
- Support, confidence and lift (M41, done): the graph also keeps `basket_count` and
  `item_baskets` (baskets containing each item), so each measure is O(1).
  `top_related_by_lift(item, k, min_shared)` and `top_pairs_by_lift(k, min_shared)` rank
  with `heapq.nlargest`; `min_shared` is needed because one shared basket between two rare
  items gives a lift of 100+.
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
- **Streamlit**: before writing or changing Streamlit code, load the project skill
  `developing-with-streamlit` (`.claude/skills/`) and read the reference it routes to. Its
  docs match Streamlit 1.68, the version in the Docker image. Its advice still gives way to
  this file: no decorators (so no `@st.fragment` or `@st.dialog`), no string-built SQL.
- **Short methods**: if a method does two things, split it.
- **Files**: always `with open(...)`. Database connections: open once in `DatabaseManager`,
  close on exit. In Streamlit, one connection per browser session (kept in
  `st.session_state`), because one connection must not be shared by concurrent users.
- **Secrets**: the database URL comes from the `DATABASE_URL` environment variable and the
  Cognito settings from `.streamlit/secrets.toml`. Never in `config.json`, code, logs or git.
- **Errors**: catch the specific exception you can handle (`FileNotFoundError`,
  `ValueError`, `psycopg.errors.UniqueViolation`), keep `try` blocks small, log it, show the user a
  clear message. Never `except: pass`. Invalid menu input must never crash the program.
- **Paths**: read them from `config.json`; no hard-coded paths scattered in classes.
- **Comments** explain *why*, not *what*.
- Simple list comprehensions are fine; avoid nested comprehensions and long one-liners.

## Testing

- `unittest` only (the Week 3 testing lecture). One file per module: `tests/test_<module>.py`.
- Test with small hand-made DataFrames, never the real CSV or the real database.
- Database tests subclass `tests/postgres_test_case.PostgresTestCase`: it connects to the
  test database from `TEST_DATABASE_URL`, runs `BEGIN`, creates the tables, and rolls back
  after the test, so every test starts empty with ids from 1. Code under test that uses
  `connection.transaction()` gets a savepoint inside that transaction. Without
  `TEST_DATABASE_URL` these tests are skipped. `DataCleaner`, `ItemGraph` and other
  non-database tests need no database.
- Cover the normal case, edge cases (empty input, one row, unknown member or item, invalid
  date) and the failure case (the right exception is raised).
- **Isolation (M48)**: every repository query has a test that puts data in two users'
  datasets and checks that one user's call never returns or changes the other's rows.
- **Web pages** are tested with Streamlit's own `streamlit.testing.v1.AppTest` (part of
  Streamlit, no extra package): `AppTest.from_function(web_app, args=(user,
  make_services, page))` runs `WebInterface` for a user built on the test connection, so pages are driven with
  real queries inside the rolled-back transaction. AppTest cannot click a navigation link
  to a function page, so a test opens a page by passing its URL path as `start_page`, and
  opens a tab by setting the tab group's key (`ITEMS_TABS` and so on) in
  `app.session_state`. The table helpers (`sort_table`, `page_rows`, `csv_bytes`,
  `column_config`) are static and tested without Streamlit. The login gate is tested by
  seeding `app.secrets["auth"]` and `app.user`; no Cognito is contacted. A forged widget
  value (another user's `dataset_id`) must be put in `app.session_state` before the
  first run, because AppTest itself refuses a value the widget does not offer. `AppTest` itself logs one
  "missing ScriptRunContext" warning per test from its constructor; it is harmless.
- Run all tests inside Docker (this sets `TEST_DATABASE_URL`):
  ```bash
  docker compose run --rm app python -m unittest discover -s tests -v
  ```
- A Must feature is done only when its tests pass and its report notes are written.

## Running the app

Since session 14: Streamlit on http://localhost:8501 (the image's default command), the CLI
from the same image:
```bash
docker compose up --build
docker compose run --rm app python main.py
```
`streamlit_app.py` keeps one connection per browser session in `st.session_state` and starts
the log once per process (the script reruns on every click). In the web app a column name
chosen for sorting goes only to pandas, never to SQL; items are chosen from
`BasketRepository.get_item_names()`, so they cannot be misspelt.

Since session 14b (M52): the pages are `WebInterface` methods passed to `st.navigation`,
grouped Overview / Explore / Analyse / Manage; no dataset, or an empty one, is offered only
the Datasets page. A page's views are tabs created with `on_change="rerun"`, and only the open tab runs
(`tab.open`). Each run shows at most one `show_table`, because its widgets have no keys and
two identical toolbars would clash. Colours live in `.streamlit/config.toml`, never in CSS;
`primaryColor` and `chartCategoricalColors` equal `BAR_COLOUR` in
`visualisation_service.py`, so change them together; `chartSequentialColors` colours the
heatmap. Charts are drawn with `st.echarts_chart` from `InteractiveCharts` options, with
no `alt`: Streamlit then describes an ECharts chart from its title and data.

Since session 15: a new user sees only the welcome page until their first dataset exists.
The sidebar's **Dataset** box (key `DATASET_KEY`) offers only the user's own datasets; a
dataset's objects are rebuilt, and the stored search dropped, when it changes. To open a
dataset from code, set `NEXT_DATASET_KEY` and rerun: a widget's own key cannot be changed
after the widget is drawn.

## Users, datasets and deployment (phase 2 target)

- **Login** (code done in session 15): Streamlit `st.login()` against an Amazon Cognito
  user pool (OIDC), turned on by an `[auth]` section in `.streamlit/secrets.toml`.
  Cognito's hosted pages do sign-up, email verification, login and password reset; the
  app never handles passwords. Anyone with an email address can sign up (decided
  2026-12-13; the Warwick-only rule was dropped). Warwick's own SSO is out of scope (W7).
- **Onboarding (M46)**: right after the first login, and only then, the user picks "Start
  with the sample dataset" (their own copy of the coursework CSV, so CRUD never touches
  anyone else's data) or "Start with your own dataset" (upload). The choice is shown while
  `users.onboarded_at` is `NULL`, and set once a dataset is created.
- **Uploads**: the CSV must have the three coursework columns; `DataLoader` checks it,
  `DataCleaner` cleans it, then it is inserted as a new dataset. The file itself is not kept.
- **Local mode**: the CLI, the tests and a marker running Docker locally use one local user
  and need no Cognito settings. The web app runs as the local user only when
  `ALLOW_LOCAL_USER=1` (set in `docker-compose.yml`); with neither that nor `[auth]` it
  refuses to start, so a deployment that lost its login never shares one user.
- **Deployment** (done in session 16): **one Lightsail instance** (`small_3_0`, Ubuntu
  24.04) running `deploy/compose.yml`: `caddy` (HTTPS, Let's Encrypt for
  `<static IP>.sslip.io`), `app` and `db`, the same image and database as locally.
  Secrets exist only on the server (`deploy/.env`, `.streamlit/secrets.toml`, mode 600),
  written once by `deploy/create_server_secrets.sh`; `deploy/deploy.sh` copies the code
  with rsync (`.dockerignore` as the exclude list) and rebuilds. Chosen by the student
  over the first plan (container service + managed database) after the container service
  could not pull the image from ECR; see `deploy/README.md`. Deploy only to the student's
  separate AWS account for this coursework (see below).

### AWS account for deployment

- **Never use the AWS accounts already set up on this machine.** The profiles in `~/.aws`
  and the `AWS_PROFILE` variable set in the shell belong to the student's work, not to this
  coursework. A plain `aws` command goes to that work account.
- The app is deployed to a **separate AWS account** that the student provides: profile
  **`pfai-deploy`** (an IAM user in a member account of the student's own AWS
  organization), region `eu-west-2`. The account ID is not written here because the
  repository is public; the student confirmed it in session 16.
- Every AWS command names that profile explicitly with `--profile pfai-deploy`; never
  rely on `AWS_PROFILE` or the default profile.
- Before the first AWS command of a session, run `aws sts get-caller-identity --profile
  <deploy profile>`, show the account ID, and stop unless the student confirms it is the
  deployment account.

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

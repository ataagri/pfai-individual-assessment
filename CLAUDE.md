# Supermarket Basket Data Management and AI-Ready Analytics System

Individual coursework for WM9QF-15 Programming for Artificial Intelligence (70% of the module).
A Python application that loads, cleans, stores (SQLite), queries, analyses, visualises and
exports the supermarket basket dataset. The full brief is in `course_materials/`.

## The three rules that matter most

1. **Keep it simple.** Write code a student can explain line by line. If a simpler way
   satisfies the brief, use it. (KISS and YAGNI from the Week 2 design lecture.)
2. **Follow MoSCoW.** Work from `docs/requirements_moscow.md`. Finish and test every
   **Must** before starting a **Should**; every Should before a **Could**. Never build a
   **Won't**. If a new idea comes up, add it to that file with a priority first.
3. **No string manipulation.** Never build SQL, identifiers or program logic by joining,
   slicing, formatting or replacing strings. Details below.

## No string manipulation

- **SQL**: every value goes in through a `?` placeholder. Never use f-strings, `+`, `%` or
  `.format()` to build a query, not even for a table or column name. (Week 3 SQL lecture:
  "Dynamic queries must NEVER be created by manipulating strings." The marker checks for SQL
  injection.)
  ```python
  cursor.execute("SELECT * FROM baskets WHERE member_id = ?", (member_id,))
  ```
  Write each query as one fixed string. If a filter is optional, write a separate method
  with its own fixed query rather than assembling one.
- **Basket identifier**: do not glue member and date into a text key like `"1808_2015-07-21"`.
  Use an integer `basket_id` (SQLite `INTEGER PRIMARY KEY`) with `UNIQUE(member_id,
  basket_date)`, or pandas `groupby(["Member_number", "Date"]).ngroup()`.
- **Dates**: convert once with `pd.to_datetime(..., format="%d-%m-%Y")`. Filter by comparing
  date values, never by slicing date text.
- **Item names**: the only allowed text cleaning is in `DataCleaner`, one call:
  `.str.strip().str.lower()`, to detect inconsistent item names. Nowhere else.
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

- Python 3, standard library first: `sqlite3`, `csv`, `logging`, `unittest`, `heapq`,
  `collections`, `datetime`, `json`, `os`, `statistics`
- Third party: `pandas` (loading and cleaning), `matplotlib` (charts). Listed in
  `requirements.txt`.
- No SQLAlchemy, NetworkX, Streamlit, GUI frameworks or ML libraries.

## Folder structure

```
CLAUDE.md                  these instructions
README.md                  install and run instructions (deliverable)
requirements.txt           pandas, matplotlib
main.py                    entry point: starts the command-line menu (to be written)
config.json                file paths and settings (to be written, extension feature)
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

`main.py` creates these objects and passes them into each other (composition). Change this
table if the design changes, so it always matches the code.

## Database schema (SQLite, `data/processed/supermarket.db`)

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
- Algorithms: `top_related(item, k)` ranks neighbours with `heapq.nlargest`;
  `breadth_first_search(start_item, max_depth)` uses a queue (`collections.deque`), as in
  the Week 2 and Week 3 traversal lectures.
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
  close on exit.
- **Errors**: catch the specific exception you can handle (`FileNotFoundError`,
  `ValueError`, `sqlite3.IntegrityError`), keep `try` blocks small, log it, show the user a
  clear message. Never `except: pass`. Invalid menu input must never crash the program.
- **Paths**: read them from `config.json`; no hard-coded paths scattered in classes.
- **Comments** explain *why*, not *what*.
- Simple list comprehensions are fine; avoid nested comprehensions and long one-liners.

## Testing

- `unittest` only (the Week 3 testing lecture). One file per module: `tests/test_<module>.py`.
- Test with small hand-made DataFrames and an in-memory database (`sqlite3.connect(":memory:")`),
  never the real CSV or the real `.db`.
- Cover the normal case, edge cases (empty input, one row, unknown member or item, invalid
  date) and the failure case (the right exception is raised).
- Run all tests from the project root:
  ```bash
  python3 -m unittest discover -s tests -v
  ```
- A Must feature is done only when its tests pass and its report notes are written.

## Running the app

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 main.py
```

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

# Requirements (MoSCoW)

Taken from the coursework brief, plus the phase 2 scope agreed on 2026-12-13. Finish and test
every **Must** before any **Should**, every **Should** before any **Could**. Within the Musts,
follow the work order below, not the item numbers. Tick items as they are done. New ideas are
added here with a priority before anyone codes them.

## Work order

One session per class or feature group. A session is done when its tests pass and its report
notes are written.

### Phase 1: command-line application (done)

| Session | Items | Class or output |
|--|---|----------|
| 0 | M32, M33 | `config.json`, `ActivityLogger` |
| 1 | M1 | `DataLoader` |
| 2 | M2–M6 | `DataCleaner` |
| 3 | M7, M8, M34 | `DatabaseManager` |
| 4 | M9–M11 (collect M30 here) | `BasketRepository` |
| 5 | M21, M22 | `ItemGraph` |
| 6 | M13–M20 | `BasketAnalytics` |
| 7 | M24 | `VisualisationService` |
| 8 | M26 | `ReportExporter` |
| 9 | M23, M25 | `UserInterface`, `main.py` |
| 10 | M28, M30 | README, example SQL |

### Phase 2: PostgreSQL, Docker, Streamlit, users, AWS (agreed 2026-12-13)

| Session | Items | Class or output |
|--|---|----------|
| 11 | M35–M38 | Docker, PostgreSQL schema with users and datasets, `DatabaseManager`, `BasketRepository`, tests ported |
| 12 | M39, M40 | `ItemGraph`: breadth-first search, highly connected items |
| 13 | M41–M43 | `BasketRepository` combined filter, `BasketAnalytics`: lift, time patterns |
| 13b | M50, M51 | `BasketAnalytics`: member segments, repeat purchases (added after session 13) |
| 14 | M44 | Streamlit app, `WebInterface` |
| 14b | M52 | Professional UI and UX for the Streamlit app (added after session 14) |
| 15 | M45–M48, M53 | Cognito login, onboarding, uploads, multiple datasets per user, isolation tests |
| 16 | M49 | Lightsail deployment |
| 16b | S6 | Interactive ECharts charts in the web app, `InteractiveCharts` (added after session 16) |
| 17 | M29, M31 | Screenshots of the final system, report |

Why this order:

- **PostgreSQL and the `datasets` table come first** because every query must filter by
  dataset. Writing queries for SQLite first, or without the dataset filter, would mean
  writing every query twice.
- **Graph and analytics come before Streamlit** so the UI is built once, on finished methods.
- **Login comes after the UI works** with a single local user, so UI bugs and login bugs are
  not mixed up.
- **The UI is polished before login** (14b), so the login and onboarding pages are built in
  the final style, and the screenshots in session 17 show it.
- **Screenshots and the report come last** because they must show the final system.
- **S6 comes before session 17 although Musts M29 and M31 are open**: the student's
  decision on 2026-12-13, so the screenshots show the interactive charts. Every other
  Should still waits for the Musts.

Not sessions of their own: **M12** (parameterised queries), **M25** (invalid input) and
**M27** (unit tests) apply in every session.

## Must have

The brief requires M1–M34. M35–M49 are the phase 2 scope the student committed to on
2026-12-13. M50 and M51 were promoted from C8 and C9 after session 13. M52 was added after
the session 14 review, because the working app did not look professional. M53 was added
after the session 14b review, so a user can keep the sample and their own uploads side by
side.

### Foundations
- [x] M32 Configuration file `config.json` for paths and settings (was S3)
- [x] M33 Log user activity and errors to `outputs/logs/activity.log` (was S2)

### Data loading and cleaning
- [x] M1 Load the CSV and check `Member_number`, `Date`, `itemDescription` are present
- [x] M2 Report missing values, duplicate rows, inconsistent item names and invalid dates
- [x] M3 Convert `Date` to a real date (`DD-MM-YYYY` in the file)
- [x] M4 Create an integer basket id from member + date; group items into baskets
- [x] M5 Handle duplicate member-date-item rows as `quantity` (decision recorded in CLAUDE.md)
- [x] M6 Save the cleaned dataset to `data/processed/`

### Database
- [x] M7 Create tables `members`, `items`, `baskets`, `basket_items` with primary and foreign keys
- [x] M34 Indexes on member, date and item columns, and a note on why (was S1)
- [x] M8 Insert the cleaned records
- [x] M9 Retrieve and search by member, item, date and date range
- [x] M10 Add, update and delete a basket record
- [x] M11 Summary queries (counts, top items, top members)
- [x] M12 All queries use placeholders (no string-built SQL)
- [x] M35 Docker: `Dockerfile` and `docker-compose.yml` (services `app` and `db`); the
      Streamlit app, the CLI and the tests all run from the same image
- [x] M36 Move from SQLite to PostgreSQL (psycopg 3): identity keys, real `DATE` column,
      indexes re-checked with `EXPLAIN`
- [x] M37 Tables `users` and `datasets`; every data table belongs to a dataset and every
      query filters by `dataset_id`, CRUD included. The CLI uses one local user.
- [x] M38 Port all database tests to a test PostgreSQL database; each test runs in a
      transaction that is rolled back

### Data structure and algorithm
- [x] M21 `ItemGraph` co-occurrence graph (adjacency list)
- [x] M22 At least one algorithm on it (top-k related items with `heapq`), with Big-O
- [x] M39 Breadth-first search: items within N steps of an item, with `collections.deque`,
      with Big-O (was S2)
- [x] M40 Highly connected items: rank items by degree and by weighted degree with `heapq`,
      with Big-O

### Analytics
- [x] M13 Totals: records, unique members, unique items, baskets
- [x] M14 Most and least frequently purchased items
- [x] M15 Most active members and purchases per member
- [x] M16 Daily or monthly basket activity
- [x] M17 Basket size analysis
- [x] M18 Common item combinations (uses `ItemGraph`)
- [x] M19 "Customers who bought this also bought..." (uses `ItemGraph`)
- [x] M20 Filter by at least three criteria: member, item, date range
- [x] M41 Support, confidence and lift for item pairs and "also bought", so popular items
      such as whole milk do not top every list (was C6; sausage to whole milk has lift 0.94)
- [x] M42 Combined filters: member, item, date range, month, year, basket size and item
      frequency, any combination at once, in one fixed parameterised query (was S3)
- [x] M43 Time patterns: weekday by month basket heatmap; items rising or falling from 2014
      to 2015
- [x] M50 Rule-based member segments from recency (days since the member's last basket,
      counted back from the last date in the dataset), frequency (number of baskets) and
      average basket size. Fixed thresholds, chosen from the real distributions and stated
      in the report; no machine learning, no monetary part (no prices). Segment sizes and
      the members in a chosen segment (was C8)
- [x] M51 Repeat purchase: for each item, how many members bought it on more than one day
      and the median number of days between those purchases; the items bought again most
      often (was C9)

### Presentation
- [x] M24 Three charts: top items bar chart, monthly baskets line chart, basket size histogram
- [x] M23 Command-line menu: load/refresh, view records, run queries, filter, CRUD,
      statistics, run algorithm, export, charts (kept alongside Streamlit)
- [x] M44 Streamlit app: every CLI feature, plus tables with no row cap, paging and sorting
      by any column (text A to Z, numbers and dates up or down), combined filters (M42),
      CSV download of any result, charts, CRUD forms, graph explorer (M39, M40, M41)
- [x] M52 Professional UI and UX for the Streamlit app: an overview dashboard as the home
      page, grouped navigation with icons, a theme matching the chart colours, views laid
      out on the page (tabs) instead of hidden behind drop-downs, formatted table columns
      (thousands, percentages, DD-MM-YYYY dates), compact table controls, tidy forms.
      Streamlit features only, no new packages, within CLAUDE.md's rules; built with the
      project skill `.claude/skills/developing-with-streamlit`

### Users and datasets
- [x] M45 Sign up and log in with Amazon Cognito through Streamlit `st.login()` (OIDC);
      anyone with an email address can sign up, and Cognito verifies the address with a
      code. Login gate and its tests done in session 15; ticked on 2026-12-13 (session
      16) after the student signed up, confirmed the email code and logged in on the
      deployed app. (Until 2026-12-13 sign-up was limited to Warwick
      addresses by a pre sign-up Lambda; the student dropped that limit, see W9.)
- [x] M46 One-time choice straight after sign-up, never shown at later logins:
      "Start with the sample dataset" (the user gets their own copy) or "Start with your
      own dataset" (upload a CSV)
- [x] M47 Upload a CSV as a new dataset, checked by `DataLoader` and cleaned by
      `DataCleaner`; clear message when it is rejected
- [x] M48 Isolation: a user only ever sees their own datasets; a test for every query
      proves user A cannot read or change user B's data (repository part in session 11:
      `TestDatasetIsolation`; datasets, switching, deleting, uploads and the browser
      session in session 15)
- [x] M53 Multiple datasets per user, at most 5: the user switches between their own
      datasets in the app and can delete one (with a confirmation). The sample copy (M46)
      and every upload (M47) count towards the 5. Trying to add a sixth shows a warning to
      delete one first instead of the upload form; the limit is also checked when the
      dataset is created, so it cannot be bypassed. A user can only switch to or delete
      their own datasets (part of M48's isolation tests)

### Deployment
- [x] M49 Deploy to Amazon Lightsail: one instance running the app and PostgreSQL with
      Docker Compose, HTTPS (Caddy, Let's Encrypt), secrets kept outside the repository,
      in the student's separate deployment account, never the work accounts set up on
      this machine (CLAUDE.md, "AWS account for deployment"). Until session 16 the plan
      was a container service and a managed database; the student switched to one
      instance after the container service could not run the image (deploy/README.md)

### Extension features (brief asks for at least three)
- [x] M25 Handle invalid inputs without crashing
- [x] M26 Export filtered data to CSV
- [x] M27 Unit tests (`unittest`)
- [x] M28 README with installation and run instructions (Docker done in session 11;
      Streamlit added in session 14)

### Deliverables
- [ ] M29 Screenshots of the system running (Streamlit app and CLI)
- [x] M30 Example SQL queries with their output (redone on PostgreSQL in session 11)
- [ ] M31 Reflective report, 10 sections, max 2,800 words

## Should have

Clear value and easy to add once the Musts work.

- [ ] S1 Export analytics reports (top items, top members) to CSV
- [x] S4 Diagrams for the report (`docs/diagrams/`): architecture (classes and how they
      are composed), entity-relationship (the six tables), flow (a user from login to
      results) and AWS deployment. Widened from "class or architecture diagram" at the
      student's request in session 18. Graphviz sources (`.dot`), rendered to PDF for the
      report and PNG for the repository; Graphviz is a documentation tool, not part of the
      app, so the tech stack does not change
- [ ] S5 PostgreSQL row-level security as a second isolation layer behind M48
- [x] S6 Interactive charts in the Streamlit app (session 16b). Every chart the web app
      shows (the four tabs of the Charts page and the overview's two charts) is drawn with
      `st.echarts_chart`: hover values on all four, a zoom slider on the two along an axis
      of time or size (baskets per month, basket sizes), in the theme's colours
      (`chartCategoricalColors` and `chartSequentialColors` in `.streamlit/config.toml`).
      The option dicts are built by `InteractiveCharts` from the same `BasketAnalytics`
      data, outside `WebInterface`, and tested without Streamlit. The "Download PNG"
      buttons, the CLI charts and `outputs/charts/` stay matplotlib
      (`VisualisationService`), so the report's figures and M24 do not change.
      First filed as Plotly (chosen over Streamlit's built-in charts because one library
      also draws the heatmap); switched to Apache ECharts by the student at the start of
      session 16b, because ECharts ships inside Streamlit 1.68 (no new package), draws the
      heatmap too, and is what Streamlit's documentation recommends for new charts

S2 became M39 and S3 became M42.

## Could have

Only if all Musts and Shoulds are finished and tested.

- [ ] C1 Fourth chart: most active members bar chart
- [ ] C2 Co-occurrence graph drawn with matplotlib
- [ ] C3 Export reports to Excel (needs `openpyxl`)
- [ ] C4 Code coverage report with the `coverage` module
- [ ] C5 Timing comparison: graph lookup vs SQL query for related items
- [ ] C7 List item names, or suggest close matches for an unknown item, so users need
      not know exact names (found in session 9: "bread" is not an item, "brown bread" is).
      The web app already picks items from a list (part of M44's forms); the CLI does not

C6 became M41, C8 became M50 and C9 became M51.

## Won't have (this time)

Out of scope. Mention in the report's future improvements where relevant.

- W1 Financial analysis (no price or revenue data exists)
- W3 Machine learning models (association rule mining is future work)
- W4 ORM (SQLAlchemy), Dask or Spark
- W5 Second advanced data structure (heap-only or tree option); the date index in
  PostgreSQL already answers date-range queries
- W7 Warwick's own single sign-on: it needs Warwick IT to register the app. Cognito is
  used instead.
- W9 Limiting sign-up to Warwick email addresses: dropped on 2026-12-13 so that anyone can
  sign up and try the app
- W8 More than one app node: Streamlit keeps each session in one process
- W10 CI/CD (tests in GitHub Actions on every push, automatic deployment to Lightsail):
      considered on 2026-12-13 and declined by the student. Deploying stays manual with
      `deploy/deploy.sh`, which shows the AWS account and waits for a `y`; named in the
      report's future improvements

W2 (web UI) became M44 and W6 (user accounts) became M45–M48 on 2026-12-13.

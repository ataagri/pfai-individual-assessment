# Requirements (MoSCoW)

Taken from the coursework brief. Finish and test every **Must** before any **Should**, every
**Should** before any **Could**. Within the Musts, follow the work order below, not the item
numbers. Tick items as they are done. New ideas are added here with a priority before anyone
codes them.

## Work order

One session per class. A session is done when its tests pass and its report notes are written.

| Session | Items | Class or output |
|---|---|---|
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
| 10 | M28, M29, M31 | README, screenshots, report |

Why this order differs from the numbers:

- **Session 0 comes first** because CLAUDE.md requires paths from `config.json` and logged
  errors in every class. Without them, early classes would hard-code paths and be rewritten.
- **`ItemGraph` (M21, M22) comes before analytics** because the graph is what answers common
  item combinations (M18) and "also bought" (M19).
- **M34 indexes go with the schema** because CLAUDE.md defines them as part of it.
- **The menu (M23) is last** because it calls every other class. Unit tests cover each class
  before then.

Not sessions of their own: **M12** (`?` placeholders), **M25** (invalid input) and **M27**
(unit tests) apply in every session. M27 is done when every class has its test file.

## Must have

The brief requires these. Without them the submission does not meet the learning outcomes.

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

### Database (SQLite)
- [x] M7 Create tables `members`, `items`, `baskets`, `basket_items` with primary and foreign keys
- [x] M34 Indexes on member, date and item columns, and a note on why (was S1)
- [x] M8 Insert the cleaned records
- [x] M9 Retrieve and search by member, item, date and date range
- [x] M10 Add, update and delete a basket record
- [x] M11 Summary queries (counts, top items, top members)
- [x] M12 All queries use `?` placeholders (no string-built SQL)

### Data structure and algorithm
- [x] M21 `ItemGraph` co-occurrence graph (adjacency list)
- [x] M22 At least one algorithm on it (top-k related items with `heapq`), with Big-O

### Analytics
- [x] M13 Totals: records, unique members, unique items, baskets
- [x] M14 Most and least frequently purchased items
- [x] M15 Most active members and purchases per member
- [x] M16 Daily or monthly basket activity
- [x] M17 Basket size analysis
- [x] M18 Common item combinations (uses `ItemGraph`)
- [x] M19 "Customers who bought this also bought..." (uses `ItemGraph`)
- [x] M20 Filter by at least three criteria: member, item, date range

### Presentation
- [x] M24 Three charts: top items bar chart, monthly baskets line chart, basket size histogram
- [x] M23 Command-line menu: load/refresh, view records, run queries, filter, CRUD,
      statistics, run algorithm, export, charts

### Extension features (brief asks for at least three)
- [x] M25 Handle invalid inputs without crashing
- [x] M26 Export filtered data to CSV
- [x] M27 Unit tests (`unittest`)
- [x] M28 README with installation and run instructions

### Deliverables
- [ ] M29 Screenshots of the system running
- [x] M30 Example SQL queries with their output
- [ ] M31 Reflective report, 10 sections, max 2,800 words

## Should have

Clear value and easy to add once the Musts work.

- [ ] S1 Export analytics reports (top items, top members) to CSV
- [ ] S2 Breadth-first search on `ItemGraph` to find items within N steps
- [ ] S3 Extra filters: month, year, basket size
- [ ] S4 Class or architecture diagram for the report (`docs/`)

## Could have

Only if all Musts and Shoulds are finished and tested.

- [ ] C1 Fourth chart: most active members bar chart
- [ ] C2 Co-occurrence graph drawn with matplotlib
- [ ] C3 Export reports to Excel (needs `openpyxl`)
- [ ] C4 Code coverage report with the `coverage` module
- [ ] C5 Timing comparison: graph lookup vs SQL query for related items
- [ ] C6 Lift for "also bought" and pairs, so popular items such as whole milk do not
      top every list (found in session 6: sausage to whole milk has lift 0.94)
- [ ] C7 List item names, or suggest close matches for an unknown item, so users need
      not know exact names (found in session 9: "bread" is not an item, "brown bread" is)

## Won't have (this time)

Out of scope. Mention in the report's future improvements where relevant.

- W1 Financial analysis (no price or revenue data exists)
- W2 GUI, Streamlit or web dashboard (command line is enough)
- W3 Machine learning models (association rule mining is future work)
- W4 ORM (SQLAlchemy), cloud databases, Dask or Spark
- W5 Second advanced data structure (heap-only or tree option)
- W6 User accounts or authentication

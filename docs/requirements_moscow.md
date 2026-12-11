# Requirements (MoSCoW)

Taken from the coursework brief. Work top to bottom: finish and test every **Must** before
any **Should**, every **Should** before any **Could**. Tick items as they are done.
New ideas are added here with a priority before anyone codes them.

## Must have

The brief requires these. Without them the submission does not meet the learning outcomes.

### Data loading and cleaning
- [ ] M1 Load the CSV and check `Member_number`, `Date`, `itemDescription` are present
- [ ] M2 Report missing values, duplicate rows, inconsistent item names and invalid dates
- [ ] M3 Convert `Date` to a real date (`DD-MM-YYYY` in the file)
- [ ] M4 Create an integer basket id from member + date; group items into baskets
- [ ] M5 Handle duplicate member-date-item rows as `quantity` (decision recorded in CLAUDE.md)
- [ ] M6 Save the cleaned dataset to `data/processed/`

### Database (SQLite)
- [ ] M7 Create tables `members`, `items`, `baskets`, `basket_items` with primary and foreign keys
- [ ] M8 Insert the cleaned records
- [ ] M9 Retrieve and search by member, item, date and date range
- [ ] M10 Add, update and delete a basket record
- [ ] M11 Summary queries (counts, top items, top members)
- [ ] M12 All queries use `?` placeholders (no string-built SQL)

### Analytics
- [ ] M13 Totals: records, unique members, unique items, baskets
- [ ] M14 Most and least frequently purchased items
- [ ] M15 Most active members and purchases per member
- [ ] M16 Daily or monthly basket activity
- [ ] M17 Basket size analysis
- [ ] M18 Common item combinations
- [ ] M19 "Customers who bought this also bought..."
- [ ] M20 Filter by at least three criteria: member, item, date range

### Data structure and algorithm
- [ ] M21 `ItemGraph` co-occurrence graph (adjacency list)
- [ ] M22 At least one algorithm on it (top-k related items with `heapq`), with Big-O

### Presentation
- [ ] M23 Command-line menu: load/refresh, view records, run queries, filter, CRUD,
      statistics, run algorithm, export, charts
- [ ] M24 Three charts: top items bar chart, monthly baskets line chart, basket size histogram

### Extension features (brief asks for at least three)
- [ ] M25 Handle invalid inputs without crashing
- [ ] M26 Export filtered data to CSV
- [ ] M27 Unit tests (`unittest`)
- [ ] M28 README with installation and run instructions

### Deliverables
- [ ] M29 Screenshots of the system running
- [ ] M30 Example SQL queries with their output
- [ ] M31 Reflective report, 10 sections, max 2,800 words

## Should have

Clear value and easy to add once the Musts work.

- [ ] S1 Indexes on member, date and item columns (and a note on why)
- [ ] S2 Log user activity to `outputs/logs/activity.log`
- [ ] S3 Configuration file `config.json` for paths and settings
- [ ] S4 Export analytics reports (top items, top members) to CSV
- [ ] S5 Breadth-first search on `ItemGraph` to find items within N steps
- [ ] S6 Extra filters: month, year, basket size
- [ ] S7 Class or architecture diagram for the report (`docs/`)

## Could have

Only if all Musts and Shoulds are finished and tested.

- [ ] C1 Fourth chart: most active members bar chart
- [ ] C2 Co-occurrence graph drawn with matplotlib
- [ ] C3 Export reports to Excel (needs `openpyxl`)
- [ ] C4 Code coverage report with the `coverage` module
- [ ] C5 Timing comparison: graph lookup vs SQL query for related items

## Won't have (this time)

Out of scope. Mention in the report's future improvements where relevant.

- W1 Financial analysis (no price or revenue data exists)
- W2 GUI, Streamlit or web dashboard (command line is enough)
- W3 Machine learning models (association rule mining is future work)
- W4 ORM (SQLAlchemy), cloud databases, Dask or Spark
- W5 Second advanced data structure (heap-only or tree option)
- W6 User accounts or authentication

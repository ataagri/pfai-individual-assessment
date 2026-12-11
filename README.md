# Supermarket Basket Data Management and AI-Ready Analytics System

WM9QF-15 Programming for Artificial Intelligence, individual assignment.

A command-line Python application that loads the supermarket basket dataset, cleans it,
stores it in SQLite, and provides search, CRUD, analytics, an item co-occurrence graph,
charts and CSV exports.

## Requirements

- Python 3.10 or newer
- Packages in `requirements.txt` (pandas, matplotlib)

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Running

```bash
python3 main.py
```

## Running the tests

```bash
python3 -m unittest discover -s tests -v
```

## Project structure

| Folder | Contents |
|---|---|
| `src/` | Application classes, one per module |
| `tests/` | Unit tests |
| `data/raw/` | Original dataset (not modified) |
| `data/processed/` | Cleaned dataset and SQLite database |
| `outputs/` | Charts, CSV exports and activity log |
| `report/` | Reflective report and screenshots |
| `docs/` | Requirements (MoSCoW) and diagrams |

## Usage

_To be completed when the menu is built._

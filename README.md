# Portfolio risk monitoring pipeline

[![Daily ingestion](https://github.com/Tim-syr/equity-risk-pipeline/actions/workflows/daily_pipeline_call.yml/badge.svg)](https://github.com/Tim-syr/equity-risk-pipeline/actions/workflows/daily_pipeline_call.yml)
[![Tests](https://github.com/Tim-syr/equity-risk-pipeline/actions/workflows/tests.yml/badge.svg)](https://github.com/Tim-syr/equity-risk-pipeline/actions/workflows/tests.yml)

A data pipeline that ingests daily equity prices for ten CAC 40 companies, controls their
quality, reconciles them with a deliberately imperfect reference file, and loads everything
into a hosted PostgreSQL database. It then computes daily risk indicators, models
everything as a star schema, and reports on it in a two-page Power BI report. It runs on
its own every weekday morning with GitHub Actions.

This is a portfolio project built over a few months while preparing applications for a data
apprenticeship. Every design choice is recorded in [docs/Decisions.md](docs/Decisions.md),
and the problems met along the way in [docs/Difficulties.md](docs/Difficulties.md).

## Stack

- Python 3.13
- PostgreSQL hosted on [Neon](https://neon.tech)
- psycopg 3.3
- pandas 3.0
- Pydantic 2.13
- yfinance 1.7
- pytest 9.2
- Power BI Desktop (`.pbip` project format, DAX measures)
- GitHub Actions (scheduled pipeline run, tests on every push)

## How it works

There are three flows. The first two share one `rejected_rows` table.

**Prices**, run by `src/main.py` (`call_pipeline`):

```mermaid
flowchart LR
    yf(["yfinance"]) --> extract["extract.py<br/>fetch 5 years per ticker"]
    extract --> validate["validate.py<br/>Pydantic checks per row"]
    validate --> load["load.py<br/>upsert"]
    load --> raw[("raw_prices")]
    extract -- "no data or request error" --> rej[("rejected_rows")]
    validate -- "invalid" --> rej
```

**Reference data**, run on demand (`upsert_reference_assets` in `src/main.py`):

```mermaid
flowchart LR
    csv["data/reference_assets.csv"] --> rec["reconcile.py<br/>normalise with pandas,<br/>validate with Pydantic"]
    rec --> load["load.py<br/>upsert"]
    load --> ci[("company_information")]
    ci -- "upsert (SQL)" --> da[("dim_asset")]
    rec -- "invalid" --> rej[("rejected_rows")]
```

**Indicators, star schema and reporting**, run by `src/main.py` after the prices:

```mermaid
flowchart LR
    raw[("raw_prices")] --> tr["transform.py<br/>log change, 21-day volatility,<br/>drawdown (pandas)"]
    tr --> dm[("daily_metrics")]
    raw --> fact[("fact_daily_prices<br/>upsert (SQL)")]
    dm --> fact
    dd[("dim_date")] --> fact
    da[("dim_asset")] --> fact
    fact --> view["v_portfolio_overview<br/>view"]
    view --> pbi(["Power BI report"])
```

### Design principles

- **Idempotent loads.** Running the pipeline twice inserts nothing new. Every load uses
  `INSERT ... ON CONFLICT DO UPDATE`, and a row is only rewritten (and its `updated_at`
  moved) when a value really changed: prices and indicators are compared with a small
  tolerance, so floating-point noise (from yfinance, or between machines) is not a change.
- **Rejected data is traced, never dropped.** Invalid rows are stored as JSON with their
  rejection reason. A recurring problem increments `times_seen` instead of creating a
  duplicate.
- **Raw input is not cleaned by hand.** The reference file stays messy on purpose: the
  pipeline is responsible for normalising it.

## Status

| Steps | Topic | State |
|---|---|---|
| 1 | Database foundation, idempotent ingestion | done |
| 2 | Data quality, rejects, reference file reconciliation | done |
| 3 | Financial indicators and tests | done |
| 4 | Star schema, coherence checks | done |
| 5–6 | Power BI reporting: overview and risk pages | done |
| 7 | Automation (GitHub Actions) | done |
| 8 | Documentation and finalisation | done |

## Reporting

A Power BI report in Import mode, connected to the `v_portfolio_overview` view only: the
joins live once, in versioned SQL, and the report sees readable columns. The report is
saved as a `.pbip` project in `powerbi/`, so its definition is plain text under version
control. A PDF export is in [docs/report.pdf](docs/report.pdf).

Every figure follows the period slicer: prices are rebased to 100 on the first selected day,
and performance, volatility and drawdown are computed over the selected period.

**Overview page**: prices rebased to 100, a summary per asset (last close, performance,
current 21-day volatility) and the volume traded by sector, in number of shares.

![Overview page](docs/screenshots/overview.png)

**Risk page**: annualised return against average volatility per asset, maximum drawdown
over the period, the drawdown curve of one selected asset (measured from its highest close
so far in the period), and a red alert on assets whose average volatility is 25 % or more.

![Risk page](docs/screenshots/risk.png)

## Data model

In the diagrams, `PK` is a primary key, `FK` a foreign key and `UK` a unique column. Solid
lines are foreign keys enforced by the database; dashed lines show where the data of one
table is loaded from, without a constraint.

**Ingestion tables**, filled by the Python pipeline:

```mermaid
erDiagram
    sources ||--o{ rejected_rows : "source"
    raw_prices ||..o| daily_metrics : "same (ticker, date)"
    raw_prices ||..o| fact_daily_prices : "loaded into"
    daily_metrics ||..o| fact_daily_prices : "loaded into"
    company_information ||..o| dim_asset : "loaded into"

    raw_prices {
        varchar(10) ticker PK
        date date PK
        numeric open
        numeric high
        numeric low
        numeric close
        bigint volume
        timestamp ingested_at
        timestamp updated_at
    }
    daily_metrics {
        varchar(10) ticker PK
        date date PK
        double_precision log_change
        double_precision volatility_21
        double_precision drawdown
        timestamp ingested_at
        timestamp updated_at
    }
    company_information {
        varchar(10) ticker PK
        text company_name
        text sector
        varchar(12) isin
        timestamp ingested_at
        timestamp updated_at
    }
    rejected_rows {
        bigint id PK "identity"
        text source FK
        jsonb raw_data "unique with source"
        text rejection_reason
        integer times_seen
        timestamptz rejected_at
    }
    sources {
        text source_name PK
    }
    fact_daily_prices {
        integer date_id PK, FK
        integer asset_id PK, FK
    }
    dim_asset {
        integer asset_id PK
        text ticker UK
    }
```

| Table | Content | Key |
|---|---|---|
| `raw_prices` | Daily open, high, low, close, volume (adjusted for splits and dividends) | `(ticker, date)` |
| `company_information` | Company name, sector, ISIN per ticker, from the reference file | `ticker` |
| `rejected_rows` | Any row that failed validation, and any ticker yfinance could not provide, as JSONB, with reason and `times_seen` | identity `id`, unique `(source, raw_data)` |
| `sources` | Allowed values for `rejected_rows.source` | `source_name` |
| `daily_metrics` | Log change, 21-day annualised volatility and drawdown per ticker and day | `(ticker, date)` |

Prices are stored as `NUMERIC` rather than floating point, so that decimal values are exact.
Calculated indicators are `DOUBLE PRECISION`.

### Star schema (step 4)

```mermaid
erDiagram
    dim_date ||--o{ fact_daily_prices : "date_id"
    dim_asset ||--o{ fact_daily_prices : "asset_id"
    euronext_holidays |o..o| dim_date : "sets is_trading_day"

    fact_daily_prices {
        integer date_id PK, FK
        integer asset_id PK, FK
        numeric close
        bigint volume
        double_precision log_change
        double_precision volatility_21
        double_precision drawdown
    }
    dim_date {
        integer date_id PK "YYYYMMDD"
        date full_date UK
        integer year
        integer quarter
        integer month
        integer day_of_week "1 = Monday"
        boolean is_trading_day
    }
    dim_asset {
        integer asset_id PK "identity, -1 = unknown"
        text ticker UK
        varchar(12) isin
        text company_name
        text sector
        varchar(2) country
        varchar(3) currency
    }
    euronext_holidays {
        date date PK
        text name
    }
```

Coherence checks for the model are in `sql/checks/step4_coherence.sql`: every fact date
exists in `dim_date`, every ticker on the unknown member is explained by a reference reject,
and the fact table holds one row per asset and trading day.

| Table | Role | Content | Key |
|---|---|---|---|
| `fact_daily_prices` | fact | Close, volume and the three indicators. Grain: one asset, one day | `(date_id, asset_id)`, foreign keys to both dimensions |
| `dim_date` | dimension | One row per calendar day, 2021 to 2035: year, quarter, month, weekday, `is_trading_day` | `date_id` as `YYYYMMDD` |
| `dim_asset` | dimension | Ticker, ISIN, company name, sector, country, currency. Name changes overwrite the old value (SCD type 1). Unknown member `asset_id = -1`, so a price is never lost for lack of a reference row | identity `asset_id`, unique `ticker` |
| `euronext_holidays` | reference | Euronext Paris closing days, used to compute `is_trading_day` | `date` |
| `v_portfolio_overview` | view | The fact table joined to both dimensions, with readable columns, for Power BI | |

## Data quality rules

**Prices** (`src/validate.py`):
- The ticker isn't empty.
- The date isn't in the future.
- Prices are strictly positive and not NaN.
- The volume isn't negative.
- `low ≤ open, close ≤ high`.
- A ticker for which yfinance returns no data, or whose request raises an error, is recorded
  as a reject, with the error message when there is one.

**Reference file** (`src/reconcile.py`): normalised with pandas, then validated with Pydantic.

| Column | Normalisation | Validation (reject if it fails) |
|---|---|---|
| `ticker` | uppercase, trim, remove the exchange suffix after `.` or a space (`MC.PA`, `AIR FP` → `MC`, `AIR`) | not empty, in the configured ticker list |
| `company_name` | trim only: kept as typed, since the ticker is the key | not empty |
| `sector` | trim, lowercase, remove accents, map to an in-house nomenclature (`Banque`, `banking`, `Services financiers` → `finance`) | label known to the mapping |
| `isin` | trim, uppercase | if present: 2 letters, 9 letters or digits, 1 digit. Missing is allowed (`NULL`) |

Empty cells become `NULL` before validation. A rejected row is stored with its original, un-normalised values.

## Automation

Two GitHub Actions workflows, in `.github/workflows/`:

- **`daily_pipeline_call.yml`** runs `src/main.py` at 04:17 UTC from Tuesday to Saturday,
  so each trading day's close is collected the next morning, once yfinance has settled it.
  It can also be started by hand. The connection string is a repository secret, passed to
  the run as an environment variable: no credential is ever in the repository.
- **`tests.yml`** runs the pytest suite on every push and pull request.

The pipeline decides the colour of the run through its exit code:

| Situation | Run | Email |
|---|---|---|
| A row fails validation | green, the row is in `rejected_rows` | no |
| yfinance raises an error for a ticker | green with a warning; the ticker and the error are in `rejected_rows` | no |
| yfinance returns no data for a ticker after retries | red, the ticker is named in the error | yes |
| No ticker could be fetched, or the database is unreachable | red | yes |

An empty answer is treated as the serious case because it can mean a delisted or renamed
ticker, but yfinance also answers empty during a network outage that outlasts the retries,
so a red run is not always a problem with the ticker itself. When only some tickers fail,
the others are still loaded before the run ends. A missed day is not lost: every run fetches five years of history and the upserts fill any gap.

## Repository layout

```
.github/ GitHub Actions workflows: the daily pipeline run and the tests
data/   reference_assets.csv, the hand-typed, deliberately messy reference file
docs/   decisions, difficulties, known issues, PDF export of the report, screenshots
powerbi/ Power BI report as a .pbip project (report pages and semantic model with the DAX measures)
scripts/ one-off utilities, not part of the pipeline (check_connection.py: database reachability check)
sql/    numbered migration scripts (tables, seed data, view), applied in order;
        sql/checks/ holds read-only coherence queries, run after the pipeline
src/    pipeline code (config, extract, validate, reconcile, transform, load, main)
tests/  pytest suite for the financial indicators (transform.py)
```

## Running it locally

1. Create the virtual environment and install the dependencies:
   ```
   python -m venv .venv
   .venv\Scripts\activate          # Windows; use source .venv/bin/activate elsewhere
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and set `DATABASE_URL` to your PostgreSQL connection
   string.
3. Run the scripts in `sql/` in numerical order on the database.
4. Load the reference data, from `src/`. Do it first: the fact load needs `dim_asset`
   filled, otherwise every price lands on the unknown member.
   ```
   python -c "import main; main.upsert_reference_assets()"
   ```
5. Load the prices, the indicators and the fact table:
   ```
   python src/main.py
   ```
6. Open `powerbi/portfolio_overview.pbip` in Power BI Desktop. The data source points to
   the author's database: change it to yours in *Transform data → Data source settings*,
   enter your credentials, then refresh.

The tickers, the sector mapping and the data sources are configured in `src/config.py`.

## How this project was built

I used Claude Code as a tutor rather than a code generator: it explains, reviews and asks
questions, under the rules set out in [CLAUDE.md](CLAUDE.md). It writes code only when I
explicitly ask, which is very rare (<1% in the codebase). The aim is to be able to explain and rewrite every part of
this project without assistance.\
 The decision and difficulty logs are written by hand; this README was drafted with Claude and reviewed by me.

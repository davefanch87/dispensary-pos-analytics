# Dispensary POS Analytics

An end-to-end data pipeline that takes sales data from three different dispensary point-of-sale (POS) systems, each with its own format and quirks, and turns it into one trustworthy set of customer, product, and market analytics.

## Tech stack

| Tool | Role in this project |
|---|---|
| **Python** | Simulates a year of dispensary sales as three vendors' raw data feeds, then lands those files in Snowflake |
| **Snowflake** | Cloud data warehouse: stores the raw vendor data and every transformed table |
| **dbt** | Transforms the raw data in Snowflake with SQL models: cleans each vendor's feed, merges them into one view, and builds the analytics tables, with tests at every step |
| **Prefect** | Orchestrates the pipeline: runs the loads and the dbt build in the right order, on demand or on a schedule |

## Architecture

```mermaid
flowchart LR
    subgraph py["Python"]
        sim["Simulator<br/>a year of sales"]
        feeds[("Vendor feed files<br/>LeafLedger · JSON API<br/>GreenTill · CSV<br/>Canopy · CDC")]
        loader["Adapters + loader"]
        sim --> feeds --> loader
    end

    subgraph sf["Snowflake"]
        raw[("RAW<br/>as received")]
        subgraph dbt["dbt models"]
            stg["Staging<br/>clean each vendor"]
            int["Intermediate<br/>match products & customers,<br/>unify sales"]
            marts["Marts<br/>star schema +<br/>analysis tables"]
            stg --> int --> marts
        end
        raw --> stg
    end

    loader -- "PUT / COPY" --> raw
    marts --> bi["Analysis / BI"]

    prefect{{"Prefect"}} -. orchestrates .-> loader
    prefect -. orchestrates .-> dbt
```

## What the project does

### The problem

Combining sales from dispensaries on different POS systems can mean reconciling feeds that differ in format, timing, and conventions. This project simulates that with three fictional vendors, each built around a different feed style:

| Vendor | Feed | Quirks the pipeline has to handle |
|---|---|---|
| **LeafLedger** | Nested JSON from a paged API | Orders are re-sent in full when voided or refunded; some products have no SKU |
| **GreenTill** | Nightly CSV per store | Each file repeats the last 7 days; local times with no timezone; money as `"$40.00"` / `"($4.00)"`; order tax repeated on every line; product names typed by staff (`BLUE DREAM - 1/8`) |
| **Canopy** | Change-data-capture (CDC) records | Insert/update/delete rows to apply in order; tax-inclusive prices; units in g, mg, or oz |

The simulated year covers 14 stores in Colorado, Michigan, and Illinois: about 1.7M sales, 130K customers, and 200 products. It includes patterns such as weekend and 4/20 spikes, weekday deals, customers who shop at stores on different POS systems, and customers who change their phone or email. The simulator also writes an **answer key**, so every stage of the pipeline can be checked against the truth. Full feed specs: [docs/vendor_feeds.md](docs/vendor_feeds.md).

### The pipeline

1. **Generate** (`src/.../generate`): simulate the year once, then write it out in each vendor's format.
2. **Load** (`src/.../load`): a small adapter reshapes LeafLedger's API pages into one order per line; then every file is uploaded to a Snowflake stage and copied into `RAW` tables exactly as received. Re-runs load only new files.
3. **Transform** (`dbt/`), in three layers:
   - **Staging:** one model per source table. Resolves each vendor's quirks: latest version wins, duplicate snapshots removed, CDC applied, money and timestamps parsed.
   - **Intermediate:** conforms each vendor to one shared shape (enforced by dbt model contracts), then:
     - **Product matching:** maps every vendor product to a master catalog by SKU, or by parsed name and size.
     - **Customer matching:** links records across vendors that share a phone, email, or name + birth date.
     - **Tax back-out:** converts Canopy's tax-inclusive prices to pre-tax.
   - **Marts:** a star schema (`fct_sales`, `fct_sale_lines`, `dim_customers`, `dim_products`, `dim_stores`, `dim_dates`) plus three analysis tables:
     - **`mart_product_pricing`:** the same product's price by market.
     - **`mart_store_daily_sales`:** daily store performance.
     - **`mart_customer_cohorts`:** customer retention.
4. **Orchestrate** (`src/.../flows`): a Prefect flow loads all three vendors in parallel, then runs `dbt build` only if every load succeeded.

### A full run

A complete rebuild in Prefect: simulate the year, load the three vendors in parallel (9.2M rows into `RAW`), then `dbt build` (35 models and seeds, 125 tests), in a little over 4 minutes.

<img src="docs/images/prefect_flow_run.png" alt="Prefect flow run graph: generate, then load_leafledger, load_canopy and load_greentill in parallel, then dbt_build. Completed in 4m 17s." width="760">

The dbt lineage graph, from the six `RAW` sources on the left, through staging and the per-vendor intermediate models, to the marts on the right:

<img src="docs/images/dbt_lineage.png" alt="dbt lineage graph showing raw sources, staging models, per-vendor intermediate models, unions, and marts." width="760">

### Results, checked against the answer key

| Check | Result |
|---|---|
| Revenue | Exact to the cent for two vendors; Canopy within $715 of $45M from tax-inclusive rounding |
| Product matching | 959 / 959 vendor products matched correctly, including 543 hand-typed GreenTill name variants |
| Customer matching | 115,795 resolved customers vs 115,788 real people (99.99%) |
| Cross-vendor shoppers found | 20,320 of 20,328 |
| dbt build | 160 models, seeds, and tests passing |

The analysis marts surface the patterns built into the data. For example, shelf prices run at 0.75× list in Michigan, 0.85× in Colorado, and 1.25× in Illinois, and 4/20 is the busiest day of the year.

### What the data shows: customers

All three views depend on recognizing the same person across POS systems. Without customer matching, the 115,795 people would appear as 137,525 separate "customers" (a 19% overcount), and each would look less loyal and less valuable than they are.

**Retention.** About half of new customers come back the month after their first purchase, and the curve flattens around 40%. Customers who later lapse were already visiting less often: a median of 13 days between visits, against 9 for customers who stay active.

<img src="docs/images/customer_retention.svg" alt="Retention curves for the Dec 2025, Mar 2026 and Jun 2026 cohorts: each drops to about 45-49% after one month, then flattens near 36-41%." width="760">

**Cross-vendor customers.** People who shop at stores on more than one POS system are 18% of customers but 27% of customer revenue, with $1,434 average lifetime revenue against $811 (1.8×). Only matching across vendors makes this group visible. Part of the gap is built into the simulation, since shoppers with a second store simply have more places to visit.

<img src="docs/images/cross_vendor_customers.svg" alt="Cross-vendor customers: 18% of customers, 27% of revenue, $1,434 average lifetime revenue versus $811 for single-vendor customers." width="760">

**Regulars.** Customers with 26 or more visits are 11% of customers but 41% of customer revenue. One-time buyers are also about 11% of customers but bring in only 1%.

<img src="docs/images/visit_frequency.svg" alt="Share of customers versus share of revenue by lifetime visits: 26+ visit customers are 11% of customers and 41% of revenue." width="760">

Charts are generated from the marts by `scripts/make_charts.py` as SVGs that follow your light or dark theme.

### Design choices

- **Raw data lands untouched.** Data is extracted and loaded first, then transformed in the warehouse, so any parsing rule can be fixed and rebuilt without re-pulling from a vendor.
- **Each vendor is its own lane.** Vendor logic lives in separate models joined by a plain union, so adding a fourth POS vendor means adding one staging folder and one model.
- **Revenue counts completed sales only.** Voided sales never happened, and refunds here are full refunds.
- **Audit columns on every model.** `audit_created_dt` and `audit_updated_dt` record when each table's build first and last wrote a row.
- **Incremental facts.** `fct_sales` and `fct_sale_lines` merge only rows whose upstream sale or lines changed since their latest `audit_updated_dt`. New rows are inserted; changed rows are updated and keep their original `audit_created_dt`. A line is also reprocessed when only its sale changed, since a refund must zero out the line's revenue.
- **No personal data in the marts.** Customer analytics use a resolved `customer_key`; names, phones, and emails stay in the internal layers.
- **Known limits are documented.** For example, exact matching can't link a customer whose only shared detail changed between vendors (8 people), and two different people with the same name and birth date were merged (1 pair).

### Beyond the simulation

Apart from the incremental facts, each run rebuilds the warehouse from a full year of files. If feeds arrived a little at a time, or volumes grew well past this simulation, these are the changes I'd consider:

- **Continuous file landing.** The loader already picks up only new files. If files arrived throughout the day, they could land in cloud storage and be ingested by Snowpipe as they arrive, with the pipeline running on each drop instead of once a day.
- **More incremental models.** The facts are incremental, but the models feeding them still rebuild in full (about a minute at 1.7M sales), so today every run reprocesses every fact row. As history grows, the large upstream tables (GreenTill deduplication, `int_sales`, `int_sale_lines`) could become incremental too, so only changed rows flow through. They'd need a lookback window, because the simulated vendors revise past records: LeafLedger re-sends voided and refunded orders, Canopy sends late updates and deletes, and GreenTill re-exports the last 7 days.
- **Late-feed detection.** dbt source freshness checks on each RAW table could flag a vendor whose feed stops arriving.
- **Customer history.** A dbt snapshot could keep every version of each customer's details, not just the current one.
- **Customer matching stays a full rebuild.** One new record can link two existing customers into one, so matching is recomputed rather than patched. At much larger scale it could run on its own, less frequent schedule.
- **Scaling to more vendors and stores.** A new POS vendor means an adapter, a staging folder, and one conform model added to the union. Large tables could be clustered by business date, and the warehouse sized up only for heavy rebuilds.

## Run it yourself

### Prerequisites

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- A Snowflake account (the free trial works; the pipeline uses an X-Small warehouse)

### 1. Set up Snowflake

Create a key pair for a service user:

```bash
mkdir -p ~/.snowflake
openssl genrsa 2048 | openssl pkcs8 -topk8 -inform PEM -out ~/.snowflake/rsa_key.p8 -nocrypt
openssl rsa -in ~/.snowflake/rsa_key.p8 -pubout -out ~/.snowflake/rsa_key.pub
```

Then, as an admin in Snowflake, run the following, pasting the public key's contents (without the header and footer lines) into the last statement:

```sql
create role if not exists transformer;
create warehouse if not exists transforming_wh
  warehouse_size = xsmall auto_suspend = 60 auto_resume = true initially_suspended = true;
grant usage, operate on warehouse transforming_wh to role transformer;

create database if not exists cannabis_analytics;
grant usage, create schema on database cannabis_analytics to role transformer;
create schema if not exists cannabis_analytics.raw;
grant ownership on schema cannabis_analytics.raw to role transformer;

create user if not exists pos_svc type = service
  default_role = transformer default_warehouse = transforming_wh;
grant role transformer to user pos_svc;
alter user pos_svc set rsa_public_key = '<public key contents>';
```

### 2. Configure and install

```bash
git clone https://github.com/davefanch87/dispensary-pos-analytics.git
cd dispensary-pos-analytics
cp .env.example .env        # fill in your account identifier and key path
uv sync
uv run python scripts/test_snowflake_connection.py

set -a && . ./.env && set +a   # dbt commands read these settings from your shell
uv run dbt deps --project-dir dbt
```

### 3. Run the pipeline

The Prefect flow runs everything: generate the data, load it, and build dbt.

```bash
uv run python -m dispensary_pos_analytics.flows --regenerate --full-refresh
```

The first run takes about 6 minutes (2 to generate, 3 to load, 1 for dbt). Later runs without `--regenerate` only load new files and rebuild dbt.

To watch runs in the Prefect UI, start a local server in another terminal and point the flow at it:

```bash
uv run prefect server start                                   # UI at http://127.0.0.1:4200
PREFECT_API_URL=http://127.0.0.1:4200/api uv run python -m dispensary_pos_analytics.flows
```

Or run each step on its own:

```bash
uv run python -m dispensary_pos_analytics.generate --clean    # write vendor feeds to data/raw/
uv run python -m dispensary_pos_analytics.load                # land them in Snowflake RAW
uv run dbt build --project-dir dbt                            # seeds, models, tests
```

### 4. Explore

```bash
uv run dbt docs generate --project-dir dbt && uv run dbt docs serve --project-dir dbt
```

Then query the marts in Snowflake, e.g. `select * from cannabis_analytics.dev_marts.mart_product_pricing`, or regenerate the README charts with `uv run python scripts/make_charts.py`.

## Repository layout

```
src/dispensary_pos_analytics/
  generate/   simulated world + one writer per vendor feed
  load/       vendor adapters and Snowflake loader
  flows/      Prefect orchestration
dbt/
  models/staging/       one folder per vendor
  models/intermediate/  product matching, customer matching, per-vendor conform + union
  models/marts/         star schema and analysis marts
  seeds/                stores, product catalog, tax rates
docs/vendor_feeds.md    vendor feed specifications
docs/images/            README charts (scripts/make_charts.py) and run screenshots
tests/                  Python tests for the generator and loader
```

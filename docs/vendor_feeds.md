# Vendor Feed Specs (fictional)

Three made-up POS vendors, each designed to stress a different part of the
pipeline. All data is synthetic (Faker). Status: **agreed 2026-11-28.**

## Store footprint

| Market | LeafLedger | GreenTill | Canopy |
|---|---|---|---|
| CO (America/Denver) | 4 stores | — | — |
| MI (America/Detroit) | 2 stores | 3 stores | — |
| IL (America/Chicago) | — | 2 stores | 3 stores |

Overlapping markets (MI, IL) are where cross-vendor customers live — target
~15% of customers shopping at stores on more than one POS.

---

## 1. LeafLedger — nested JSON API

| Aspect | Spec |
|---|---|
| Delivery | REST-style JSON pages, pulled incrementally by `updated_at` watermark |
| Grain | One document per **order**, line items + tax lines nested |
| Timestamps | ISO 8601 UTC (`2026-11-27T22:14:05Z`) |
| Money | Integer cents |
| Tax | Excluded from line price; `taxes[]` array (state excise, state sales, local) |
| Discounts | Per line item, `discounts[]` array with reason codes |
| Customer | `loyalty_id` + phone in E.164 (`+13035551234`); `null` customer = walk-in |
| Product | Vendor `product_id`; `sku` sometimes null; `category` enum; weight in grams |
| Corrections | Same order re-sent with new `updated_at` and `status: voided` / `refunded` |

```json
{
  "order_id": "LL-8f3a21",
  "store_id": "ll_den_01",
  "status": "completed",
  "created_at": "2026-11-27T22:14:05Z",
  "updated_at": "2026-11-27T22:14:05Z",
  "customer": {"loyalty_id": "LLC-004512", "phone": "+13035551234", "dob": "1991-04-02"},
  "line_items": [
    {"line_id": 1, "product_id": "p_77812", "sku": "BD-35-FLW", "name": "Blue Dream",
     "category": "flower", "weight_g": 3.5, "qty": 1, "unit_price_cents": 4000,
     "discounts": [{"code": "LOYALTY10", "amount_cents": 400}]}
  ],
  "taxes": [{"type": "state_excise", "amount_cents": 540}, {"type": "sales", "amount_cents": 104}],
  "payments": [{"method": "debit", "amount_cents": 4244}]
}
```

**Tests it forces:** JSON flattening (`LATERAL FLATTEN`), incremental merge on
`order_id` keeping latest `updated_at`, status-driven voids.

---

## 2. GreenTill — flat CSV export

| Aspect | Spec |
|---|---|
| Delivery | Nightly CSV file per store; each file is a **rolling 7-day snapshot** (rows repeat across files) |
| Grain | One row per **line item**; order-level fields repeated on every row |
| Timestamps | Store local time, no zone (`11/27/2026 3:14 PM`) |
| Money | Strings with symbols (`"$40.00"`, `"($4.00)"` for negatives) |
| Tax | One `order_tax` total, **repeated on each line** (double-count trap) |
| Discounts | `order_discount` repeated on each line + optional `line_discount` |
| Customer | Free-form phone (`(303) 555-1234`, `303.555.1234`), email, mixed case; blanks for walk-ins |
| Product | Free-text `item_name` with weight embedded (`Blue Dream 3.5g`, `BLUE DREAM - 1/8`); `category` text |
| Keys | `receipt_no` unique only within `store_code` (numbering restarts per store) |
| Corrections | Returns are new receipts with negative `qty` and `orig_receipt_no`; voided receipts silently drop out of later snapshots |

```csv
receipt_no,store_code,sold_at,customer_phone,customer_email,item_name,category,qty,unit_price,line_discount,order_discount,order_tax,order_total
GT-104233,GT-LAN-2,11/27/2026 3:14 PM,(517) 555-0199,Jane.Doe@Example.com,Blue Dream 3.5g,Flower,1,$40.00,$0.00,$5.00,$7.20,$62.20
GT-104233,GT-LAN-2,11/27/2026 3:14 PM,(517) 555-0199,Jane.Doe@Example.com,Mango Gummies 100mg,Edible,1,$20.00,$0.00,$5.00,$7.20,$62.20
```

**Tests it forces:** dedup across overlapping files, local→UTC conversion via
store timezone, money parsing, allocating order-level tax/discount to lines,
product-name parsing + matching to master catalog.

---

## 3. Canopy — normalized CDC extracts

| Aspect | Spec |
|---|---|
| Delivery | Daily JSON-lines files per table: `tickets`, `ticket_lines`, `customers`, `products` |
| Grain | Separate tables; join on IDs |
| Change model | Each row has `_op` (`I`/`U`/`D`) and `_seq`; deltas only |
| Timestamps | Epoch milliseconds |
| Money | Decimal; **prices are tax-inclusive** (tax backed out via store tax rate) |
| Discounts | Ticket-level `discount_amt` only |
| Customer | `customers` table: email (lowercase), phone (10 digits), `dob`, `first/last_name`; updates arrive as `U` rows |
| Product | `products` table with `sku`, `upc`, `strain`, `thc_pct`, `net_weight` + `uom` (`g`, `mg`, `oz`) |
| Corrections | Late `U` rows on tickets (days later); `D` rows for voids |

```json
{"_op":"I","_seq":10233,"ticket_id":558120,"location_id":"CNP-CHI-03","customer_id":90211,"opened_ms":1764281645000,"closed_ms":1764281702000,"subtotal":53.75,"discount_amt":0.00}
{"_op":"I","_seq":10234,"line_id":1120988,"ticket_id":558120,"product_id":3301,"qty":1,"price":53.75}
```

**Tests it forces:** CDC apply (latest `_seq` wins, honor deletes), customer
SCD2 via dbt snapshot, tax back-out, unit-of-measure normalization.

---

## Cross-vendor conformance (intermediate layer)

| Concept | Approach |
|---|---|
| Store | Seed `stores.csv`: vendor store code → `store_id`, market, timezone, license # |
| Customer identity | Normalize phone (E.164) + email (lower/trim) + DOB; deterministic match first, then fuzzy name+DOB; output `customer_key` crosswalk |
| Product | Seed master catalog; map LeafLedger/Canopy by SKU, GreenTill by parsed name+weight |
| Money | Everything to `numeric(12,2)` dollars, pre-tax, with tax and discount as separate columns |
| Time | Everything to UTC + local business date per store |
| Transaction status | Unified enum: `completed`, `voided`, `refunded` |

## Raw landing (Snowflake `RAW` schema)

Vendor adapters (`load/adapters.py`) first reshape deliveries to record grain without
parsing: LeafLedger API pages (`leafledger/api_pages/`) are unwrapped to one order per
JSON line (`leafledger/orders/…/orders.jsonl`). Files are then `PUT` to internal stage `RAW.VENDOR_LANDING` (same folder layout as
`data/raw/`, gzip-compressed) and `COPY`'d into tables kept exactly as received.
Load: `uv run python -m dispensary_pos_analytics.load [--vendor X] [--full-refresh]`.

| Table | Grain | Shape |
|---|---|---|
| `leafledger_orders` | one row per order version (re-sent on void/refund) | `raw VARIANT` (the order document) + `_api_page` |
| `greentill_sales_lines` | one row per CSV line, duplicates across snapshots kept | all `VARCHAR` (CSV header names), blanks/spaces preserved |
| `canopy_products`, `canopy_customers`, `canopy_tickets`, `canopy_ticket_lines` | one row per CDC record | `raw VARIANT` |

Every table also has `_file_name`, `_file_row_number`, `_file_last_modified`,
`_loaded_at`. Re-runs load only new files (PUT skips staged names, COPY skips
loaded files); use `--full-refresh` after regenerating with different settings.

## Decisions

1. Markets: CO / MI / IL as above.
2. Volume: ~12 stores × 1 year × ~400 tickets/day/store (~1.7M tickets).
3. Generator writes local files; a separate loader `PUT`/`COPY`s them into `RAW`.
4. LeafLedger: JSON pages written to disk, no API server.

## Simulated world (ground truth)

`generate/world.py` builds the single source of truth every vendor feed is
rendered from. Run: `uv run python -m dispensary_pos_analytics.generate --clean`.

| Piece | What it simulates |
|---|---|
| Stores | The 14 stores above; size factor drives traffic |
| Catalog | ~200 products: flower (1g–1oz), pre-rolls, carts, 100mg edibles, concentrates; Pareto popularity; market price multipliers (IL > CO > MI) |
| Customers | ~130k; segments weekly / biweekly / monthly / occasional; 40% first appear mid-year, 20% churn; ~45% have a second store, half of those on another vendor (MI/IL) |
| Identity drift | ~5% change email, phone, or last name (+email) mid-year; feeds show details as of the sale date |
| Demand | Day-of-week curve (Fri/Sat peak), hourly curve (5pm peak), 4/20 ×2.5, Green Wednesday ×1.8, mild summer lift |
| Discounts | Weekday category deals (WAXMONDAY … FLOWERFRI, 15%), LOYALTY10, first-purchase FTP20, VETERAN10, FIVEOFF |
| Exceptions | 1.5% voids (minutes later), 0.6% full refunds (1–7 days later) |

Outputs besides the feeds:
- `dbt/seeds/` — `stores.csv`, `product_catalog.csv`, `market_tax_rates.csv` (committed reference data)
- `data/truth/` — `customers`, `sales`, `sale_lines` (gzipped CSV, gitignored); validation only, never a model source

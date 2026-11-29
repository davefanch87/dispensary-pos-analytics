{{ config(materialized='table') }}

/*
    GreenTill nightly files each re-export the trailing 7 local days, so a line
    appears in up to 7 files. This model:
      1. numbers lines within a receipt (files keep a receipt's lines in order),
      2. keeps one copy of each (store, receipt, line) from the newest snapshot,
      3. flags receipts that silently vanished from later snapshots (= voided).
    Materialized as a table: ~7.3M raw rows collapse to ~1M lines, and both
    receipt- and line-level staging models read from it.
*/

with source as (
    select
        *,
        to_date(regexp_substr(_file_name, 'sales_([0-9]{8})', 1, 1, 'e', 1), 'YYYYMMDD') as snapshot_date
    from {{ source('raw', 'greentill_sales_lines') }}
),

numbered as (
    select
        *,
        row_number() over (
            partition by _file_name, store_code, receipt_no
            order by _file_row_number
        ) as line_no
    from source
),

deduped as (
    select
        *,
        max(snapshot_date) over (partition by store_code, receipt_no) as last_seen_snapshot_date
    from numbered
    qualify row_number() over (
        partition by store_code, receipt_no, line_no
        order by snapshot_date desc
    ) = 1
),

store_snapshots as (
    select store_code, max(snapshot_date) as latest_snapshot_date
    from source
    group by 1
),

stores as (
    select store_id, vendor_store_code, timezone
    from {{ ref('stores') }}
    where vendor = 'greentill'
),

parsed as (
    select
        deduped.*,
        stores.store_id,
        stores.timezone,
        to_timestamp_ntz(deduped.sold_at, 'MM/DD/YYYY HH12:MI AM') as sold_at_local,
        store_snapshots.latest_snapshot_date
    from deduped
    left join stores on stores.vendor_store_code = deduped.store_code
    left join store_snapshots on store_snapshots.store_code = deduped.store_code
)

select
    *,
    convert_timezone(timezone, 'UTC', sold_at_local) as sold_at_utc,
    -- Still inside the 7-day window of a later snapshot, yet missing from it.
    last_seen_snapshot_date < least(latest_snapshot_date, dateadd(day, 6, sold_at_local::date))
        as is_voided
from parsed

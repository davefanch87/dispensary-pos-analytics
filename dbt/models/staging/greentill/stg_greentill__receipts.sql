-- One row per GreenTill receipt. Order-level amounts (repeated on every CSV
-- line) are taken once here, so they can't be double-counted downstream.

with lines as (
    select * from {{ ref('base_greentill__sales_lines') }}
),

receipts as (
    select
        *,
        count(*) over (partition by store_code, receipt_no) as line_count
    from lines
    qualify line_no = 1
)

select
    store_code || ':' || receipt_no as receipt_id,
    receipt_no,
    nullif(orig_receipt_no, '') as orig_receipt_no,
    iff(nullif(orig_receipt_no, '') is null, null, store_code || ':' || orig_receipt_no)
        as orig_receipt_id,
    orig_receipt_no <> '' as is_return,
    is_voided,
    store_id,
    store_code as vendor_store_code,
    sold_at_local,
    sold_at_utc,
    sold_at_local::date as business_date,

    nullif(trim(split_part(customer_name, ' ', 1)), '') as customer_first_name,
    nullif(trim(substr(customer_name, len(split_part(customer_name, ' ', 1)) + 2)), '')
        as customer_last_name,
    {{ normalize_phone('customer_phone') }} as customer_phone,
    {{ normalize_email('customer_email') }} as customer_email,

    {{ parse_money('order_discount') }} as order_discount,
    {{ parse_money('order_tax') }} as total_tax,
    {{ parse_money('order_total') }} as order_total,
    lower(replace(payment_type, ' ', '_')) as payment_method,

    line_count,
    last_seen_snapshot_date,
    _file_name
from receipts

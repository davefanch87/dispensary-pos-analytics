/*
    GreenTill receipts conformed to the shared sales shape.
    - Times are store-local in the feed; converted to UTC with the store's zone.
    - Return receipts are not sales: they mark the original receipt refunded
      (refunded_at = time of the return).
    - Voids never reach the nightly export, so effectively none appear.
    - GreenTill has no customer id; the record key is the contact pair.
*/

with stores as (
    select vendor_store_code, timezone
    from {{ ref('int_stores') }}
    where vendor = 'greentill'
),

lines as (
    select
        receipt_id,
        sum(gross_amount) as gross_amount,
        sum(discount_amount) as line_discount_amount,
        count(*) as line_count
    from {{ ref('stg_greentill__receipt_lines') }}
    group by 1
),

returns as (
    select
        r.orig_receipt_id,
        min(convert_timezone(s.timezone, 'UTC', r.sold_at_local)) as refunded_at_utc
    from {{ ref('stg_greentill__receipts') }} as r
    inner join stores as s using (vendor_store_code)
    where r.is_return
    group by 1
),

prepared as (
    select
        'greentill' as vendor,
        r.receipt_id as vendor_sale_id,
        r.vendor_store_code,
        convert_timezone(s.timezone, 'UTC', r.sold_at_local) as sold_at_utc,
        case
            when r.is_voided then 'voided'
            when ret.orig_receipt_id is not null then 'refunded'
            else 'completed'
        end as sale_status,
        null as voided_at_utc,
        ret.refunded_at_utc,
        iff(
            r.customer_phone is null and r.customer_email is null,
            null,
            'greentill:' || coalesce(r.customer_phone, '-') || '|' || coalesce(r.customer_email, '-')
        ) as customer_record_key,
        l.gross_amount,
        l.line_discount_amount,
        r.order_discount as order_discount_amount,
        r.total_tax as tax_amount,
        r.payment_method,
        l.line_count
    from {{ ref('stg_greentill__receipts') }} as r
    inner join stores as s using (vendor_store_code)
    inner join lines as l using (receipt_id)
    left join returns as ret on ret.orig_receipt_id = r.receipt_id
    where not r.is_return
)

{{ select_conformed_sales('prepared') }}

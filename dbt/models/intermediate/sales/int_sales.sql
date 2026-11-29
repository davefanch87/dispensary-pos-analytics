{{ config(materialized='table') }}

/*
    One row per sale across all vendors, in one schema. All amounts pre-tax.

    Conformance decisions:
      - LeafLedger: discounts already sit on lines (order promos pre-allocated).
      - GreenTill:  return receipts become a refund on the original sale
                    (refunded_at = return time) and are not sales themselves.
                    Voids never reach the feed, so none show as voided.
      - Canopy:     prices include tax; pre-tax amounts are backed out with the
                    store's combined rate and rounded to cents (drifts a few
                    cents per ticket from the POS's own tax math).
    Gross - discount = net; net + tax = total.
*/

with stores as (
    select * from {{ ref('int_stores') }}
),

identity as (
    select record_key, customer_key from {{ ref('int_customers__identity_map') }}
),

-- LeafLedger ------------------------------------------------------------------
ll_lines as (
    select
        order_id,
        sum(gross_amount) as gross_amount,
        sum(discount_amount) as line_discount_amount,
        count(*) as line_count
    from {{ ref('stg_leafledger__order_lines') }}
    group by 1
),

leafledger as (
    select
        'leafledger' as vendor,
        o.order_id as vendor_sale_id,
        o.store_id,
        o.created_at_utc as sold_at_utc,
        o.order_status as sale_status,
        iff(o.order_status = 'voided', o.updated_at_utc, null) as voided_at_utc,
        iff(o.order_status = 'refunded', o.updated_at_utc, null) as refunded_at_utc,
        iff(o.loyalty_id is null, null, 'leafledger:' || o.loyalty_id) as customer_record_key,
        l.gross_amount,
        l.line_discount_amount,
        0::number(12, 2) as order_discount_amount,
        o.total_tax as tax_amount,
        o.payment_method,
        l.line_count
    from {{ ref('stg_leafledger__orders') }} as o
    inner join ll_lines as l using (order_id)
),

-- GreenTill -------------------------------------------------------------------
gt_lines as (
    select
        receipt_id,
        sum(gross_amount) as gross_amount,
        sum(discount_amount) as line_discount_amount,
        count(*) as line_count
    from {{ ref('stg_greentill__receipt_lines') }}
    group by 1
),

gt_returns as (
    select orig_receipt_id, min(sold_at_utc) as refunded_at_utc
    from {{ ref('stg_greentill__receipts') }}
    where is_return
    group by 1
),

greentill as (
    select
        'greentill' as vendor,
        r.receipt_id as vendor_sale_id,
        r.store_id,
        r.sold_at_utc,
        case
            when r.is_voided then 'voided'
            when ret.orig_receipt_id is not null then 'refunded'
            else 'completed'
        end as sale_status,
        null::timestamp_ntz as voided_at_utc,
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
    inner join gt_lines as l using (receipt_id)
    left join gt_returns as ret on ret.orig_receipt_id = r.receipt_id
    where not r.is_return
),

-- Canopy ----------------------------------------------------------------------
cnp_lines as (
    select ticket_id, count(*) as line_count
    from {{ ref('stg_canopy__ticket_lines') }}
    group by 1
),

cnp_pretax as (
    select
        t.*,
        round(t.subtotal_incl_tax / (1 + s.total_tax_rate), 2) as gross_pretax,
        round(t.total_incl_tax / (1 + s.total_tax_rate), 2) as net_pretax
    from {{ ref('stg_canopy__tickets') }} as t
    inner join stores as s using (store_id)
),

canopy as (
    select
        'canopy' as vendor,
        t.ticket_id::string as vendor_sale_id,
        t.store_id,
        t.closed_at_utc as sold_at_utc,
        t.ticket_status as sale_status,
        t.voided_at_utc,
        t.refunded_at_utc,
        iff(t.customer_id is null, null, 'canopy:' || t.customer_id) as customer_record_key,
        t.gross_pretax as gross_amount,
        0::number(12, 2) as line_discount_amount,
        t.gross_pretax - t.net_pretax as order_discount_amount,
        t.total_incl_tax - t.net_pretax as tax_amount,
        t.payment_method,
        l.line_count
    from cnp_pretax as t
    inner join cnp_lines as l using (ticket_id)
),

unioned as (
    select * from leafledger
    union all
    select * from greentill
    union all
    select * from canopy
)

select
    u.vendor || ':' || u.vendor_sale_id as sale_key,
    u.vendor,
    u.vendor_sale_id,
    u.store_id,
    s.market,
    u.sold_at_utc,
    convert_timezone('UTC', s.timezone, u.sold_at_utc)::date as business_date,
    u.sale_status,
    u.voided_at_utc,
    u.refunded_at_utc,
    u.customer_record_key,
    identity.customer_key,
    u.gross_amount,
    u.line_discount_amount,
    u.order_discount_amount,
    u.line_discount_amount + u.order_discount_amount as discount_amount,
    u.gross_amount - u.line_discount_amount - u.order_discount_amount as net_amount,
    u.tax_amount,
    u.gross_amount - u.line_discount_amount - u.order_discount_amount + u.tax_amount
        as total_amount,
    u.payment_method,
    u.line_count
from unioned as u
inner join stores as s using (store_id)
left join identity on identity.record_key = u.customer_record_key

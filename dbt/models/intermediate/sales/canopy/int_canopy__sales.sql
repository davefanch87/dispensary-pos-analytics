/*
    Canopy tickets conformed to the shared sales shape.
    Canopy prices include tax and discounts are ticket-level only, so pre-tax
    gross and net are backed out with the store's combined tax rate, rounded
    to cents. This drifts a few cents per ticket from the POS's own tax math.
*/

with tickets as (
    select
        t.*,
        round(t.subtotal_incl_tax / (1 + s.total_tax_rate), 2) as gross_pretax,
        round(t.total_incl_tax / (1 + s.total_tax_rate), 2) as net_pretax
    from {{ ref('stg_canopy__tickets') }} as t
    inner join {{ ref('int_stores') }} as s
        on s.vendor = 'canopy'
        and s.vendor_store_code = t.vendor_store_code
),

lines as (
    select ticket_id, count(*) as line_count
    from {{ ref('stg_canopy__ticket_lines') }}
    group by 1
),

prepared as (
    select
        'canopy' as vendor,
        t.ticket_id::string as vendor_sale_id,
        t.vendor_store_code,
        t.closed_at_utc as sold_at_utc,
        t.ticket_status as sale_status,
        t.voided_at_utc,
        t.refunded_at_utc,
        iff(t.customer_id is null, null, 'canopy:' || t.customer_id) as customer_record_key,
        t.gross_pretax as gross_amount,
        0 as line_discount_amount,
        t.gross_pretax - t.net_pretax as order_discount_amount,
        t.total_incl_tax - t.net_pretax as tax_amount,
        t.payment_method,
        l.line_count
    from tickets as t
    inner join lines as l using (ticket_id)
)

{{ select_conformed_sales('prepared') }}

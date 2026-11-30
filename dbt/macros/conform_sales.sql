{#-
    Final SELECTs shared by the per-vendor conform models (int_<vendor>__sales,
    int_<vendor>__sale_lines). Each vendor model prepares a CTE with its own
    logic; these macros map stores, derive the money columns, and cast to the
    exact types the model contracts enforce. Shared derivations live here once.
-#}

{#
    Input CTE columns: vendor, vendor_sale_id, vendor_store_code, sold_at_utc,
    sale_status, voided_at_utc, refunded_at_utc, customer_record_key,
    gross_amount, line_discount_amount, order_discount_amount, tax_amount,
    payment_method, line_count
#}
{% macro select_conformed_sales(cte) %}
    select
        (c.vendor || ':' || c.vendor_sale_id)::varchar as sale_key,
        c.vendor::varchar as vendor,
        c.vendor_sale_id::varchar as vendor_sale_id,
        s.store_id::varchar as store_id,
        s.market::varchar as market,
        c.sold_at_utc::timestamp_ntz as sold_at_utc,
        convert_timezone('UTC', s.timezone, c.sold_at_utc)::date as business_date,
        c.sale_status::varchar as sale_status,
        c.voided_at_utc::timestamp_ntz as voided_at_utc,
        c.refunded_at_utc::timestamp_ntz as refunded_at_utc,
        c.customer_record_key::varchar as customer_record_key,
        c.gross_amount::number(12, 2) as gross_amount,
        c.line_discount_amount::number(12, 2) as line_discount_amount,
        c.order_discount_amount::number(12, 2) as order_discount_amount,
        (c.line_discount_amount + c.order_discount_amount)::number(12, 2) as discount_amount,
        (c.gross_amount - c.line_discount_amount - c.order_discount_amount)::number(12, 2)
            as net_amount,
        c.tax_amount::number(12, 2) as tax_amount,
        (c.gross_amount - c.line_discount_amount - c.order_discount_amount + c.tax_amount)
            ::number(12, 2) as total_amount,
        c.payment_method::varchar as payment_method,
        c.line_count::number(38, 0) as line_count,
        {{ audit_columns() }}
    from {{ cte }} as c
    inner join {{ ref('int_stores') }} as s
        on s.vendor = c.vendor
        and s.vendor_store_code = c.vendor_store_code
{% endmacro %}


{#
    Input CTE columns: sale_key, sale_line_key, line_number, vendor,
    vendor_product_key, vendor_product_name, category, quantity, unit_price,
    gross_amount, line_discount_amount

    Spreads the sale's order-level discount across its lines in proportion to
    each line's post-line-discount amount. The inner join to the vendor's sales
    model also drops lines whose sale isn't a sale (e.g. GreenTill returns).
#}
{% macro select_conformed_sale_lines(cte, sales_model) %}
    select
        l.sale_line_key::varchar as sale_line_key,
        l.sale_key::varchar as sale_key,
        l.line_number::number(38, 0) as line_number,
        l.vendor::varchar as vendor,
        l.vendor_product_key::varchar as vendor_product_key,
        l.vendor_product_name::varchar as vendor_product_name,
        l.category::varchar as category,
        l.quantity::number(38, 0) as quantity,
        l.unit_price::number(12, 2) as unit_price,
        l.gross_amount::number(12, 2) as gross_amount,
        l.line_discount_amount::number(12, 2) as line_discount_amount,
        l.allocated_order_discount_amount,
        (l.pre_order_discount_amount - l.allocated_order_discount_amount)::number(12, 2)
            as net_amount,
        {{ audit_columns() }}
    from (
        select
            l.*,
            coalesce(round(
                l.order_discount_amount * l.pre_order_discount_amount
                / nullif(l.sale_pre_order_discount_amount, 0),
                2
            ), 0)::number(12, 2) as allocated_order_discount_amount
        from (
            select
                l.*,
                s.order_discount_amount,
                l.gross_amount - l.line_discount_amount as pre_order_discount_amount,
                sum(l.gross_amount - l.line_discount_amount) over (partition by l.sale_key)
                    as sale_pre_order_discount_amount
            from {{ cte }} as l
            inner join {{ sales_model }} as s using (sale_key)
        ) as l
    ) as l
{% endmacro %}
